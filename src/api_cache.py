"""Persistent cache + shared request loop for the CAS -> SMILES web APIs.

One append-only JSONL file per API, one line per CAS:
    {"cas", "status_code", "last_query_attempt", "smiles", "cid", "inchikey", "response"}
`response` is the raw payload of the API (full JSON for CAS Registry/PubChem, text for cirpy).
Later lines override earlier ones on load. Found and not-found results are cached; transient
failures (rate limits, 5xx, network errors) are not, so they are retried on the next run.
Negative entries older than `refresh_failed_after_days` are queried again.
"""

import json
import random
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path

import polars as pl
import requests
from tqdm import tqdm

from chem_utils.cas_to_smiles.build_db.metadata import update_meta, utc_now

RETRY_STATUS = {429, 500, 502, 503, 504}
RESULT_COLUMNS = ["cas", "SMILES", "CID", "InChIKey"]


class ApiCache:
    def __init__(self, path: Path | str, endpoint: str, notes: str = ""):
        self.path = Path(path)
        self.endpoint = endpoint
        self.notes = notes
        self._lock = threading.Lock()
        self._entries: dict[str, dict] = {}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            with open(self.path) as f:
                for line in f:
                    if line.strip():
                        entry = json.loads(line)
                        self._entries[entry["cas"]] = entry

    def __len__(self) -> int:
        return len(self._entries)

    def get(self, cas: str, refresh_failed_after_days: float | None = None) -> dict | None:
        """Cached entry for `cas`, or None if it must be (re-)queried."""
        entry = self._entries.get(cas)
        if entry is None:
            return None
        if entry["smiles"] is None and refresh_failed_after_days is not None:
            age = datetime.now(timezone.utc) - datetime.fromisoformat(entry["last_query_attempt"])
            if age > timedelta(days=refresh_failed_after_days):
                return None
        return entry

    def put(self, cas: str, status_code: int, response, smiles=None, cid=None, inchikey=None):
        entry = {
            "cas": cas,
            "status_code": status_code,
            "last_query_attempt": utc_now(),
            "smiles": smiles,
            "cid": cid,
            "inchikey": inchikey,
            "response": response,
        }
        with self._lock:
            self._entries[cas] = entry
            with open(self.path, "a") as f:
                f.write(json.dumps(entry) + "\n")

    def write_meta(self):
        dates = sorted(e["last_query_attempt"] for e in self._entries.values())
        update_meta(
            self.path,
            endpoint=self.endpoint,
            notes=self.notes,
            n_entries=len(self._entries),
            n_with_smiles=sum(e["smiles"] is not None for e in self._entries.values()),
            first_query_attempt=dates[0] if dates else None,
            last_query_attempt=dates[-1] if dates else None,
            meta_updated_at=utc_now(),
        )


def request_with_retry(
    session: requests.Session,
    url: str,
    *,
    params=None,
    headers=None,
    timeout: float = 10,
    max_retries: int = 3,
    pause: tuple[float, float] = (0.2, 0.5),
    is_not_found: Callable[[requests.Response], bool] = lambda r: False,
) -> requests.Response | None:
    """GET with a polite pause and retries on RETRY_STATUS/network errors.

    Returns the final response (also when it is still a retryable status) or None when no
    response was ever received. `is_not_found` lets an API flag a definitive "unknown CAS"
    that is delivered with a retryable status (Cactus answers 500 for unknown structures).
    """
    response = None
    for attempt in range(max_retries):
        time.sleep(random.uniform(*pause))
        try:
            response = session.get(url, params=params, headers=headers, timeout=timeout)
        except requests.exceptions.RequestException:
            response = None
            continue
        if response.status_code in RETRY_STATUS and not is_not_found(response):
            time.sleep(2**attempt)
            continue
        return response
    return response


def cached_lookup(
    cas_list,
    cache: ApiCache,
    fetch: Callable[[str], tuple[int | None, object, dict]],
    *,
    refresh_failed_after_days: float | None = None,
    max_workers: int = 1,
    desc: str = "API lookup",
) -> pl.DataFrame:
    """Resolve CAS numbers through `cache`, calling `fetch(cas)` for the misses.

    `fetch` returns (status_code, payload, parsed) where parsed has any of smiles/cid/inchikey.
    status_code None means no response (not cached). Statuses in RETRY_STATUS are not cached.
    """
    cas_list = list(dict.fromkeys(cas_list))
    rows: dict[str, dict] = {}
    todo = []
    for cas in cas_list:
        entry = cache.get(cas, refresh_failed_after_days)
        if entry is None:
            todo.append(cas)
        else:
            rows[cas] = entry

    def run(cas):
        status, payload, parsed = fetch(cas)
        if status is not None and status not in RETRY_STATUS:
            cache.put(cas, status, payload, **parsed)
            return cas, parsed
        return cas, {}

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = [executor.submit(run, cas) for cas in todo]
        for future in tqdm(as_completed(futures), total=len(futures), desc=desc):
            cas, parsed = future.result()
            rows[cas] = parsed
    if todo:
        cache.write_meta()
    return pl.DataFrame(
        [
            {
                "cas": cas,
                "SMILES": r.get("smiles"),
                "CID": r.get("cid"),
                "InChIKey": r.get("inchikey"),
            }
            for cas, r in rows.items()
        ],
        schema={"cas": pl.Utf8, "SMILES": pl.Utf8, "CID": pl.Int64, "InChIKey": pl.Utf8},
    )
