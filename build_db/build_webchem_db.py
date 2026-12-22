"""Build the local webchem CAS -> SMILES table from the raw R/webchem output files.

Every raw file (webchem/raw/*.txt, tab separated) holds the SMILES that webchem returned for
a list of CAS numbers; the retrieval date is the 8-digit date in its filename (e.g.
All_C&L_20240527_... -> 2024-05-27). All files are merged into one csv:

    CAS, SMILES, data_source ("webchem"), date_of_retrieval

CAS numbers without a SMILES are dropped (the lookup never uses negative results: webchem is
not queried live). A CAS in several files must have the same SMILES in all of them; the most
recent retrieval date is kept.

Usage:
    uv run python -m chemical_identifier_lookup.build_db.build_webchem_db
"""

import argparse
import re
from datetime import datetime
from pathlib import Path

import polars as pl
from loguru import logger

from ..src.db_dir import default_db_dir
from .metadata import git_commit, update_meta, utc_now

def date_from_filename(path: Path) -> str:
    match = re.search(r"(?<!\d)(\d{8})(?!\d)", path.name)
    if not match:
        raise ValueError(f"No YYYYMMDD date in filename {path.name}")
    return datetime.strptime(match.group(1), "%Y%m%d").date().isoformat()


def read_raw(path: Path) -> pl.DataFrame:
    """Read one raw file; handles R's row-name column and differing column order."""
    header = path.read_text().splitlines()[0].strip().replace('"', "").split("\t")
    body = pl.read_csv(
        path,
        separator="\t",
        has_header=False,
        skip_rows=1,
        infer_schema_length=0,
        null_values=["NA"],
        quote_char='"',
    )
    if body.width == len(header) + 1:  # R wrote row names without a header cell
        body = body.drop(body.columns[0])
    body.columns = header
    smiles_col = "SMILES_WC" if "SMILES_WC" in header else "SMILES"
    return body.select(
        pl.col("CAS").str.strip_chars(),
        pl.col(smiles_col).str.strip_chars().alias("SMILES"),
        pl.lit("webchem").alias("data_source"),
        pl.lit(date_from_filename(path)).alias("date_of_retrieval"),
    )


def build(raw_files: list[Path]) -> pl.DataFrame:
    frames = [read_raw(p).filter(pl.col("SMILES").is_not_null()) for p in raw_files]
    both = pl.concat(frames)
    conflicts = both.group_by("CAS").agg(pl.col("SMILES").n_unique()).filter(pl.col("SMILES") > 1)
    if conflicts.height:
        raise ValueError(f"{conflicts.height} CAS numbers have conflicting SMILES between files")
    return both.sort("date_of_retrieval", descending=True).unique(subset=["CAS"], keep="first").sort("CAS")


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    webchem_dir = default_db_dir() / "webchem"
    p.add_argument("--raw-dir", type=Path, default=webchem_dir / "raw")
    p.add_argument("--out", type=Path, default=webchem_dir / "webchem_cas_smiles.csv")
    args = p.parse_args()

    raw_files = sorted(args.raw_dir.glob("*.txt"))
    if not raw_files:
        raise FileNotFoundError(f"No raw webchem *.txt files in {args.raw_dir}")
    df = build(raw_files)
    df.write_csv(args.out)
    logger.success(f"Wrote {df.height} CAS -> SMILES rows to {args.out}")
    update_meta(
        args.out,
        description="CAS -> SMILES from the R webchem package, precomputed because live webchem queries are too slow",
        data_source="webchem",
        input_files=[{"file": p.name, "date_of_retrieval": date_from_filename(p)} for p in raw_files],
        n_rows=df.height,
        built_at=utc_now(),
        build_script="build_db/build_webchem_db.py",
        git_commit=git_commit(),
    )


if __name__ == "__main__":
    main()
