"""Source cascade: every CAS is resolved by the first source that knows it.

Order: PubChem (local) -> webchem (local) -> CAS Registry API -> cirpy API -> PubChem REST.
The API sources are opt-in and only ever see the CAS numbers the earlier sources missed.

PubChem CIDs and InChIKeys are looked up in the local PubChem tables only.

The common and IUPAC names are added last, by CID, from the local PubChem names table.
"""

from collections.abc import Callable
from pathlib import Path

import polars as pl
from loguru import logger

from .src.db_dir import default_db_dir
from .src import cas_registry, cirpy_api, pubchem_local, pubchem_rest, webchem_local

API_SOURCES = {
    "cas_registry": ("CAS Registry API", cas_registry),
    "cirpy": ("cirpy API", cirpy_api),
    "pubchem_rest": ("PubChem REST API", pubchem_rest),
}
SOURCE_COLUMNS = ["cas", "SMILES", "CID", "InChIKey", "source"]
SOURCE_SCHEMA = {c: pl.Int64 if c == "CID" else pl.Utf8 for c in SOURCE_COLUMNS}
OUTPUT_COLUMNS = ["cas", "SMILES", "CID", "InChIKey", "name", "iupac_name", "source"]
IDENTIFIERS = ("cas", "cid", "inchikey")


def resolve(
    identifiers: pl.Series,
    db_dir: Path | str | None = None,
    apis: list[str] = (),
    refresh_failed_after_days: float | None = None,
    *,
    identifier: str = "cas",
) -> pl.DataFrame:
    """Return one row per unique input with columns cas, SMILES, CID, InChIKey, name, iupac_name, source.

    identifier says what `identifiers` holds: "cas", "cid" (PubChem) or "inchikey". For "cid"
    and "inchikey" a first column `query` holds the input as given, only the local PubChem
    tables are used, and malformed values give an empty row. Nulls are dropped.
    name (the PubChem compound title) and iupac_name are empty for rows without a CID.
    db_dir defaults to CAS_SMILES_STORAGE, see src/db_dir.py.
    """
    if identifier not in IDENTIFIERS:
        raise ValueError(f"identifier must be one of {IDENTIFIERS}, not {identifier!r}")
    if identifier != "cas" and apis:
        raise ValueError(f"APIs can only be used with identifier='cas', not {identifier!r}")
    db_dir = Path(db_dir) if db_dir else default_db_dir()
    unique = identifiers.drop_nulls().unique(maintain_order=True)
    if identifier == "cas":
        out = _resolve_cas(unique, db_dir, apis, refresh_failed_after_days)
    else:
        out = _resolve_pubchem(unique, db_dir, identifier)
    return _add_names(out, db_dir)


def _add_names(out: pl.DataFrame, db_dir: Path) -> pl.DataFrame:
    names = pubchem_local.names_for_cids(out["CID"].drop_nulls().unique(), db_dir)
    query = ["query"] if "query" in out.columns else []
    return out.join(names, on="CID", how="left", maintain_order="left").select(*query, *OUTPUT_COLUMNS)


def _normalise_cid(query: pl.Series) -> pl.Series:
    """Positive integers as Int64; null for anything else."""
    if query.dtype.is_integer():
        cid = query.cast(pl.Int64, strict=False)
    elif query.dtype.is_float():
        cid = query.to_frame("q").select(
            pl.when(pl.col("q") == pl.col("q").floor()).then(pl.col("q").cast(pl.Int64, strict=False))
        ).to_series()
    else:
        text = query.cast(pl.Utf8, strict=False).str.strip_chars()
        cid = text.to_frame("q").select(
            pl.when(pl.col("q").str.contains(r"^[0-9]+$")).then(pl.col("q").cast(pl.Int64, strict=False))
        ).to_series()
    return cid.to_frame("k").select(pl.when(pl.col("k") > 0).then(pl.col("k"))).to_series()


def _normalise_inchikey(query: pl.Series) -> pl.Series:
    """Upper-cased full InChIKeys; null for anything else."""
    return (
        query.cast(pl.Utf8, strict=False)
        .str.strip_chars()
        .str.to_uppercase()
        .str.replace(r"^INCHIKEY=", "")
        .to_frame("q")
        .select(pl.when(pl.col("q").str.contains(r"^[A-Z]{14}-[A-Z]{10}-[A-Z]$")).then(pl.col("q")))
        .to_series()
    )


def _resolve_pubchem(query: pl.Series, db_dir: Path, identifier: str) -> pl.DataFrame:
    if identifier == "cid":
        column, key, lookup = "CID", _normalise_cid(query), pubchem_local.lookup_cid
    else:
        column, key, lookup = "InChIKey", _normalise_inchikey(query), pubchem_local.lookup_inchikey

    bad = query.filter(key.is_null())
    if bad.len():
        logger.warning(f"{bad.len()} malformed {column} values get an empty row, e.g. {bad.head(5).to_list()}")

    hits = lookup(key.drop_nulls().unique(), db_dir)
    hits = hits.join(pubchem_local.cas_for_cids(hits["CID"], db_dir), on="CID", how="left")
    hits = hits.with_columns(pl.lit("PubChem local").alias("source"), pl.col(column).alias("key"))
    out = pl.DataFrame([query.alias("query"), key.alias("key")]).join(hits, on="key", how="left", maintain_order="left")
    logger.info(f"PubChem local: resolved {out['SMILES'].count()}/{out.height} unique {column} values")
    return out.select("query", *SOURCE_COLUMNS)


def _resolve_cas(
    unique_cas: pl.Series,
    db_dir: Path,
    apis: list[str],
    refresh_failed_after_days: float | None,
) -> pl.DataFrame:
    steps: list[tuple[str, Callable[[list[str]], pl.DataFrame]]] = [
        ("PubChem local", lambda c: pubchem_local.lookup(c, db_dir)),
        ("Webchem local", lambda c: webchem_local.lookup(c, db_dir)),
    ]
    for api in apis:
        label, module = API_SOURCES[api]
        cache = module.open_cache(db_dir / "api_cache")
        logger.info(f"{label} cache: {len(cache)} entries")
        steps.append(
            (label, lambda c, m=module, k=cache: m.lookup(c, k, refresh_failed_after_days))
        )

    found = []
    remaining = unique_cas.to_list()
    for label, lookup in steps:
        if not remaining:
            break
        hits = lookup(remaining).filter(pl.col("SMILES").is_not_null()).unique(subset="cas")
        found.append(hits.with_columns(pl.lit(label).alias("source")))
        hit_cas = set(hits["cas"])
        remaining = [c for c in remaining if c not in hit_cas]
        logger.info(f"{label}: resolved {hits.height}, {len(remaining)} CAS still without SMILES")

    resolved = pl.concat(found) if found else pl.DataFrame(schema=SOURCE_SCHEMA)
    out = unique_cas.to_frame("cas").join(resolved, on="cas", how="left")
    logger.warning(f"{out['SMILES'].null_count()}/{out.height} unique CAS numbers have no SMILES after all sources")
    return out.select(SOURCE_COLUMNS)
