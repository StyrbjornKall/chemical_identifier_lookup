"""NCI Chemical Identifier Resolver (CIR, the Cactus service) through the cirpy package.

cirpy returns None for an unknown CAS (cached as not-found, status 404) and raises on network
errors (not cached, retried on the next run).
"""

import random
import time
from pathlib import Path

import cirpy
import polars as pl

from chem_utils.cas_to_smiles.src.api_cache import ApiCache, cached_lookup

ENDPOINT = "https://cactus.nci.nih.gov/chemical/structure/<CAS>/smiles (via cirpy, resolver cas_number)"
CACHE_NAME = "cirpy.jsonl"


def open_cache(cache_dir: Path) -> ApiCache:
    return ApiCache(
        cache_dir / CACHE_NAME,
        endpoint=ENDPOINT,
        notes="cirpy.resolve(cas, 'smiles', resolvers=['cas_number']); status 404 = not found",
    )


def _fetch(cas: str):
    time.sleep(random.uniform(0.1, 0.3))
    try:
        smiles = cirpy.resolve(cas, "smiles", resolvers=["cas_number"])
    except Exception:
        return None, None, {}
    if isinstance(smiles, list):
        smiles = smiles[0] if smiles else None
    smiles = (smiles or "").strip() or None
    return (200 if smiles else 404), smiles, {"smiles": smiles}


def lookup(cas_list, cache: ApiCache, refresh_failed_after_days=None) -> pl.DataFrame:
    return cached_lookup(
        cas_list, cache, _fetch, refresh_failed_after_days=refresh_failed_after_days, desc="cirpy"
    )
