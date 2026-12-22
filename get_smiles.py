"""Resolve CAS numbers, PubChem CIDs or InChIKeys to SMILES.

Sources, in order of priority (a CAS is taken from the first source that knows it):
  1. PubChem   local copy of the PubChem FTP tables   (build_db/download_pubchem.py)
  2. Webchem   local precomputed webchem table        (build_db/build_webchem_db.py), optional
  3. CAS Registry (CAS Common Chemistry) API          --api cas_registry
  4. cirpy (NCI Cactus) and PubChem REST APIs          --api cirpy pubchem_rest
All APIs have persistent caches in <db-dir>/api_cache/ so a CAS is only ever queried once.

--identifier cid|inchikey looks the values up in the local PubChem tables only.

Usage:
    uv run python -m chemical_identifier_lookup.get_smiles --file cas.csv --out out.csv --api cas_registry cirpy
"""

import argparse
import sys
import time
from pathlib import Path

import duckdb
import polars as pl
from loguru import logger

from .build_db.build_duckdb import build as build_duckdb
from .resolver import API_SOURCES, IDENTIFIERS, resolve
from .src.db_dir import default_db_dir


def parse_args():
    db_dir = default_db_dir()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("-f", "--file", required=True, help="Input file (.csv, .csv.zip or .txt) without header, one identifier (or ';'-separated list) per row")
    parser.add_argument("--identifier", default="cas", choices=IDENTIFIERS, help="What the input file holds (default: %(default)s)")
    parser.add_argument("-o", "--out", default="tmp_out.csv", help="Output csv (cas, SMILES, CID, InChIKey, name, iupac_name, source; preceded by query for cid and inchikey)")
    parser.add_argument("--db-dir", type=Path, default=db_dir, help="Directory with the local databases and caches (default: %(default)s)")
    parser.add_argument("--api", nargs="*", default=[], choices=list(API_SOURCES), help="Web APIs to query for CAS numbers the local sources miss, in this order of priority")
    parser.add_argument("--refresh-failed-after-days", type=float, help="Re-query cached API misses older than this many days")
    parser.add_argument("--database_out", help="Also write the result to this duckdb file as table 'cas_to_smiles'")
    parser.add_argument("--no-update-db", action="store_true", help="Do not refresh <db-dir>/cas_to_smiles.duckdb after API queries")
    parser.add_argument("--debug", action="store_true", help="Only use the first 10 input rows")
    args = parser.parse_args()
    if args.api and args.identifier != "cas":
        parser.error("--api can only be used with --identifier cas")
    return args


def read_identifiers(path: str, debug: bool = False) -> pl.Series:
    """Read the single-column input file and split ';'-separated lists into separate rows."""
    if path.endswith(".zip"):
        con = duckdb.connect()
        df = con.execute(
            "SELECT * FROM read_csv(?, header=false, columns={'id': 'VARCHAR'}, nullstr=['', 'NA'], compression='zip')",
            [path],
        ).pl()
    elif path.endswith((".csv", ".txt")):
        df = pl.read_csv(
            path,
            has_header=False,
            new_columns=["id"],
            separator="\t" if path.endswith(".txt") else ",",
            schema_overrides={"id": pl.Utf8},
            null_values=["", "NA"],
        )
    else:
        raise ValueError("Unsupported file format. Please provide a .csv, .csv.zip, or .txt file.")
    if debug:
        df = df.head(10)
    return (
        df.select(pl.col("id").str.split(";"))
        .explode("id")
        .select(pl.col("id").str.strip_chars())
        .filter(pl.col("id").is_not_null() & (pl.col("id") != ""))
        .to_series()
    )


def main():
    args = parse_args()
    logger.remove()
    logger.add(sys.stderr, level="DEBUG" if args.debug else "INFO")
    start = time.time()

    ids = read_identifiers(args.file, args.debug)
    logger.info(f"Read {ids.len()} identifiers ({ids.n_unique()} unique) from {args.file}")

    result = resolve(ids, args.db_dir, args.api, args.refresh_failed_after_days, identifier=args.identifier)
    result.write_csv(args.out)
    logger.success(f"Wrote {result.height} rows to {args.out} in {time.time() - start:.1f}s")
    logger.info(f"Sources used:\n{result['source'].value_counts(sort=True)}")

    if args.api and not args.no_update_db:
        logger.info(f"Refreshed {build_duckdb(args.db_dir)} with the updated API caches")

    if args.database_out:
        con = duckdb.connect(args.database_out)
        con.register("result", result)
        con.execute("CREATE OR REPLACE TABLE cas_to_smiles AS SELECT * FROM result")
        con.close()
        logger.success(f"Saved to table 'cas_to_smiles' in {args.database_out}")


if __name__ == "__main__":
    main()
