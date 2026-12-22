"""Lookups in the local PubChem tables built by build_db/download_pubchem.py.

pubchem_cas_smiles.parquet   one row per CAS                    (--tables cas)
pubchem_compounds.parquet    every compound, sorted by CID      (--tables compounds)
pubchem_inchikey.parquet     inchikey -> cid, sorted by key     (--tables compounds)
pubchem_names.parquet        cid -> common and IUPAC name       (--tables names)
"""

from pathlib import Path

import polars as pl
from loguru import logger

from .api_cache import RESULT_COLUMNS

PARQUET = Path("pubchem") / "pubchem_cas_smiles.parquet"
COMPOUNDS = Path("pubchem") / "pubchem_compounds.parquet"
INCHIKEYS = Path("pubchem") / "pubchem_inchikey.parquet"
NAMES = Path("pubchem") / "pubchem_names.parquet"


def _require(db_dir: Path, rel: Path, tables: str) -> Path:
    path = db_dir / rel
    if not path.exists():
        raise FileNotFoundError(
            f"{path} not found. Point --db-dir, db_dir or CAS_SMILES_STORAGE at your databases, "
            f"or build it with: python -m chemical_identifier_lookup.build_db.download_pubchem --tables {tables}"
        )
    return path


def lookup(cas_list, db_dir: Path) -> pl.DataFrame:
    path = _require(db_dir, PARQUET, "cas")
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


def lookup_cid(cids, db_dir: Path) -> pl.DataFrame:
    """CID, SMILES, InChIKey of the CIDs that PubChem knows."""
    path = _require(db_dir, COMPOUNDS, "compounds")
    return (
        pl.scan_parquet(path)
        .filter(pl.col("cid").is_in(pl.Series(cids, dtype=pl.Int64).implode()))
        .select(pl.col("cid").alias("CID"), pl.col("smiles").alias("SMILES"), pl.col("inchikey").alias("InChIKey"))
        .collect()
    )


def lookup_inchikey(keys, db_dir: Path) -> pl.DataFrame:
    """CID, SMILES, InChIKey of the InChIKeys that PubChem knows (lowest CID if shared)."""
    path = _require(db_dir, INCHIKEYS, "compounds")
    cids = (
        pl.scan_parquet(path)
        .filter(pl.col("inchikey").is_in(pl.Series(keys, dtype=pl.Utf8).implode()))
        .group_by("inchikey")
        .agg(pl.col("cid").min())
        .collect()
    )
    return lookup_cid(cids["cid"], db_dir)


def cas_for_cids(cids, db_dir: Path) -> pl.DataFrame:
    """CID, cas for the CIDs the CAS table knows; the numerically lowest CAS if it has several.

    The CAS table only links each CAS to its lowest CID, so this does not find every CAS.
    """
    path = db_dir / PARQUET
    if not path.exists():
        logger.warning(f"{path} not found, leaving the cas column empty")
        return pl.DataFrame(schema={"CID": pl.Int64, "cas": pl.Utf8})
    return (
        pl.scan_parquet(path)
        .filter(pl.col("cid").is_in(pl.Series(cids, dtype=pl.Int64).implode()))
        .select(pl.col("cid").alias("CID"), "cas")
        .collect()
        .sort(pl.col("cas").str.replace_all("-", "").cast(pl.Int64, strict=False))
        .unique(subset="CID", keep="first")
    )


def names_for_cids(cids, db_dir: Path) -> pl.DataFrame:
    """CID, name, iupac_name for the CIDs the names table knows. The table is optional."""
    path = db_dir / NAMES
    if not path.exists():
        logger.warning(f"{path} not found, leaving the name columns empty (build it with download_pubchem --tables names)")
        return pl.DataFrame(schema={"CID": pl.Int64, "name": pl.Utf8, "iupac_name": pl.Utf8})
    return (
        pl.scan_parquet(path)
        .filter(pl.col("cid").is_in(pl.Series(cids, dtype=pl.Int64).implode()))
        .select(pl.col("cid").alias("CID"), "name", "iupac_name")
        .collect()
    )
