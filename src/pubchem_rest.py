"""PubChem PUG REST (live), for CAS numbers newer than the local PubChem tables.

GET https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/<CAS>/property/SMILES,InChIKey/JSON
(PubChem allows at most 5 requests/second.)
"""

from pathlib import Path

import polars as pl
import requests

from chem_utils.cas_to_smiles.src.api_cache import ApiCache, cached_lookup, request_with_retry

URL = "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/{cas}/property/SMILES,InChIKey/JSON"
CACHE_NAME = "pubchem_rest.jsonl"

session = requests.Session()


def open_cache(cache_dir: Path) -> ApiCache:
    return ApiCache(
        cache_dir / CACHE_NAME,
        endpoint=URL,
        notes="PubChem PUG REST property lookup by name (CAS); first compound returned; 404 = not found",
    )


def _fetch(cas: str):
    response = request_with_retry(session, URL.format(cas=cas), timeout=20, pause=(0.25, 0.4))
    if response is None:
        return None, None, {}
    if response.status_code != 200:
        return response.status_code, None, {}
    data = response.json()
    props = (data.get("PropertyTable", {}).get("Properties") or [{}])[0]
    return 200, data, {
        "smiles": props.get("SMILES"),
        "cid": props.get("CID"),
        "inchikey": props.get("InChIKey"),
    }


def lookup(cas_list, cache: ApiCache, refresh_failed_after_days=None) -> pl.DataFrame:
    return cached_lookup(
        cas_list, cache, _fetch, refresh_failed_after_days=refresh_failed_after_days, desc="PubChem REST"
    )
