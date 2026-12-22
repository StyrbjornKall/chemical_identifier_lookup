"""Lookup in the local PubChem table built by build_db/download_pubchem.py."""

from pathlib import Path

import polars as pl

from .api_cache import RESULT_COLUMNS

PARQUET = Path("pubchem") / "pubchem_cas_smiles.parquet"


def lookup(cas_list, db_dir: Path) -> pl.DataFrame:
    path = db_dir / PARQUET
    if not path.exists():
        raise FileNotFoundError(
            f"{path} not found. Point --db-dir, db_dir or CAS_SMILES_STORAGE at your databases, "
            "or build it with: python -m chemical_identifier_lookup.build_db.download_pubchem"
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
