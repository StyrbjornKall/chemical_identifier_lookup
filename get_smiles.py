"""Resolve CAS numbers to SMILES (plus CID and InChIKey where available).

Sources, in order of priority (a CAS is taken from the first source that knows it):
  1. PubChem   local copy of the PubChem FTP tables   (build_db/download_pubchem.py)
  2. Webchem   local precomputed webchem table        (build_db/build_webchem_db.py)
  3. CAS Registry (CAS Common Chemistry) API          --api cas_registry
  4. cirpy (NCI Cactus) and PubChem REST APIs          --api cirpy pubchem_rest
All APIs have persistent caches in <db-dir>/api_cache/ so a CAS is only ever queried once.

Usage (from the repo root):
    uv run python -m chem_utils.cas_to_smiles.get_smiles --file cas.csv --out out.csv --api cas_registry cirpy
"""

import argparse
import time
from pathlib import Path

import duckdb
import polars as pl
from loguru import logger

from chem_utils.cas_to_smiles.build_db.build_duckdb import build as build_duckdb
from chem_utils.cas_to_smiles.resolver import API_SOURCES, resolve
from utils.setup_logger import setup_logger

DEFAULT_DB_DIR = Path(__file__).resolve().parent / "databases_and_cache"


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("-f", "--file", required=True, help="Input file with CAS numbers (.csv, .csv.zip or .txt), one CAS (or ';'-separated CAS list) per row")
    parser.add_argument("-o", "--out", default="tmp_out.csv", help="Output csv (cas, SMILES, CID, InChIKey, source)")
    parser.add_argument("--db-dir", type=Path, default=DEFAULT_DB_DIR, help="Directory with the local databases and caches (default: %(default)s)")
    parser.add_argument("--api", nargs="*", default=[], choices=list(API_SOURCES), help="Web APIs to query for CAS numbers the local sources miss, in this order of priority")
    parser.add_argument("--refresh-failed-after-days", type=float, help="Re-query cached API misses older than this many days")
    parser.add_argument("--database_out", help="Also write the result to this duckdb file as table 'cas_to_smiles'")
    parser.add_argument("--no-update-db", action="store_true", help="Do not refresh <db-dir>/cas_to_smiles.duckdb after API queries")
    parser.add_argument("--debug", action="store_true", help="Only use the first 10 input rows")
    return parser.parse_args()


def read_cas(path: str, debug: bool = False) -> pl.Series:
    """Read the single-column CAS file and split ';'-separated CAS lists into separate rows."""
    if path.endswith(".zip"):
        con = duckdb.connect()
        df = con.execute(
            "SELECT * FROM read_csv(?, header=false, columns={'cas': 'VARCHAR'}, nullstr=['', 'NA'], compression='zip')",
            [path],
        ).pl()
    elif path.endswith((".csv", ".txt")):
        df = pl.read_csv(
            path,
            has_header=False,
            new_columns=["cas"],
            separator="\t" if path.endswith(".txt") else ",",
            schema_overrides={"cas": pl.Utf8},
            null_values=["", "NA"],
        )
    else:
        raise ValueError("Unsupported file format. Please provide a .csv, .csv.zip, or .txt file.")
    if debug:
        df = df.head(10)
    return (
        df.select(pl.col("cas").str.split(";"))
        .explode("cas")
        .select(pl.col("cas").str.strip_chars())
        .filter(pl.col("cas").is_not_null() & (pl.col("cas") != ""))
        .to_series()
    )


def main():
    args = parse_args()
    setup_logger(level="DEBUG" if args.debug else "INFO")
    start = time.time()

    cas = read_cas(args.file, args.debug)
    logger.info(f"Read {cas.len()} CAS numbers ({cas.n_unique()} unique) from {args.file}")

    result = resolve(cas, args.db_dir, args.api, args.refresh_failed_after_days)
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
