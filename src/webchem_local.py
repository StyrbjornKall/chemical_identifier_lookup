"""Lookup in the local precomputed webchem table built by build_db/build_webchem_db.py."""

from pathlib import Path

import polars as pl

from chem_utils.cas_to_smiles.src.api_cache import RESULT_COLUMNS

CSV = Path("webchem") / "webchem_cas_smiles.csv"


def lookup(cas_list, db_dir: Path) -> pl.DataFrame:
    path = db_dir / CSV
    if not path.exists():
        raise FileNotFoundError(
            f"{path} not found. Build it with: python -m chem_utils.cas_to_smiles.build_db.build_webchem_db"
        )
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
