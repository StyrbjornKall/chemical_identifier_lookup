"""CAS Common Chemistry API (the official CAS Registry distribution).

GET https://commonchemistry.cas.org/direct-api/detail?cas_rn=<CAS> with an X-API-KEY header.
The key is read from CAS_REGISTRY_SERVICE_API_KEY (.env). API reference:
https://commonchemistry.cas.org/api-overview
"""

import os
from pathlib import Path

import polars as pl
import requests
from dotenv import find_dotenv, load_dotenv

from chem_utils.cas_to_smiles.src.api_cache import ApiCache, cached_lookup, request_with_retry

DETAIL_URL = "https://commonchemistry.cas.org/direct-api/detail"
X_ORIGIN = "https://commonchemistry.cas.org/api-overview"
CACHE_NAME = "cas_registry.jsonl"

session = requests.Session()


def open_cache(cache_dir: Path) -> ApiCache:
    return ApiCache(
        cache_dir / CACHE_NAME,
        endpoint=DETAIL_URL,
        notes="Full CAS Common Chemistry detail response per CAS (status 200, or 404 = unknown CAS)",
    )


def _parse(data: dict | None) -> dict:
    if not data:
        return {}
    smiles = (data.get("canonicalSmile") or data.get("smile") or "").strip() or None
    inchikey = (data.get("inchiKey") or "").removeprefix("InChIKey=").strip() or None
    return {"smiles": smiles, "inchikey": inchikey}


def _fetch(cas: str, api_key: str):
    response = request_with_retry(
        session,
        DETAIL_URL,
        params={"cas_rn": cas},
        headers={"accept": "application/json", "x-origin": X_ORIGIN, "X-API-KEY": api_key},
    )
    if response is None:
        return None, None, {}
    if response.status_code != 200:
        return response.status_code, None, {}
    data = response.json()
    return 200, data, _parse(data)


def lookup(cas_list, cache: ApiCache, refresh_failed_after_days=None) -> pl.DataFrame:
    load_dotenv(find_dotenv(usecwd=True))
    api_key = os.getenv("CAS_REGISTRY_SERVICE_API_KEY")
    if not api_key:
        raise ValueError("CAS_REGISTRY_SERVICE_API_KEY is not set. Add it to .env (see .env.example).")
    return cached_lookup(
        cas_list,
        cache,
        lambda cas: _fetch(cas, api_key),
        refresh_failed_after_days=refresh_failed_after_days,
        desc="CAS Registry",
    )
