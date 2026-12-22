"""Lookup in the local precomputed webchem table built by build_db/build_webchem_db.py.

The table is optional: its raw files cannot be regenerated, so it is skipped when missing.
"""

from pathlib import Path

import polars as pl
from loguru import logger

from .api_cache import RESULT_COLUMNS

CSV = Path("webchem") / "webchem_cas_smiles.csv"


def lookup(cas_list, db_dir: Path) -> pl.DataFrame:
    path = db_dir / CSV
    if not path.exists():
        logger.warning(f"{path} not found, skipping the webchem table")
        return pl.DataFrame(schema={"cas": pl.Utf8, "SMILES": pl.Utf8, "CID": pl.Int64, "InChIKey": pl.Utf8})
    return (
        pl.read_csv(path, schema_overrides={"CAS": pl.Utf8, "SMILES": pl.Utf8})
        .filter(pl.col("CAS").is_in(list(cas_list)))
        .select(
            pl.col("CAS").alias("cas"),
            "SMILES",
            pl.lit(None, dtype=pl.Int64).alias("CID"),
            pl.lit(None, dtype=pl.Utf8).alias("InChIKey"),
        )
        .select(RESULT_COLUMNS)
    )
