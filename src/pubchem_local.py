"""Lookup in the local PubChem table built by build_db/download_pubchem.py."""

from pathlib import Path

import polars as pl

from chem_utils.cas_to_smiles.src.api_cache import RESULT_COLUMNS

PARQUET = Path("pubchem") / "pubchem_cas_smiles.parquet"


def lookup(cas_list, db_dir: Path) -> pl.DataFrame:
    path = db_dir / PARQUET
    if not path.exists():
        raise FileNotFoundError(
            f"{path} not found. Build it with: python -m chem_utils.cas_to_smiles.build_db.download_pubchem"
        )
    return (
        pl.scan_parquet(path)
        .filter(pl.col("cas").is_in(list(cas_list)))
        .select(
            "cas",
            pl.col("smiles").alias("SMILES"),
            pl.col("cid").alias("CID"),
            pl.col("inchikey").alias("InChIKey"),
        )
        .collect()
        .select(RESULT_COLUMNS)
    )
