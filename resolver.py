"""Source cascade: every CAS is resolved by the first source that knows it.

Order: PubChem (local) -> webchem (local) -> CAS Registry API -> cirpy API -> PubChem REST.
The API sources are opt-in and only ever see the CAS numbers the earlier sources missed.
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
OUTPUT_COLUMNS = ["cas", "SMILES", "CID", "InChIKey", "source"]


def resolve(
    cas: pl.Series,
    db_dir: Path | str | None = None,
    apis: list[str] = (),
    refresh_failed_after_days: float | None = None,
) -> pl.DataFrame:
    """Return one row per unique CAS with columns cas, SMILES, CID, InChIKey, source.

    db_dir defaults to CAS_SMILES_STORAGE, see src/db_dir.py.
    """
    db_dir = Path(db_dir) if db_dir else default_db_dir()
    unique_cas = cas.drop_nulls().unique(maintain_order=True)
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

    resolved = pl.concat(found) if found else pl.DataFrame(schema={c: pl.Utf8 for c in OUTPUT_COLUMNS})
    out = unique_cas.to_frame("cas").join(resolved, on="cas", how="left")
    logger.warning(f"{out['SMILES'].null_count()}/{out.height} unique CAS numbers have no SMILES after all sources")
    return out.select(OUTPUT_COLUMNS)
