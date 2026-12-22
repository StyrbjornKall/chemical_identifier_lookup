# Map CAS to SMILES

## Install

```bash
uv add "git+https://github.com/StyrbjornKall/chemical_identifier_lookup.git"
```

```python
import polars as pl
from chemical_identifier_lookup.resolver import resolve

df = resolve(pl.Series(["50-00-0"]), "/path/to/databases_and_cache")
```

The databases are not part of the package. Point to them with the `db_dir` argument (`--db-dir` on the command line) or `CAS_SMILES_STORAGE` (environment or `.env`), in that order of priority. Without either, only a source checkout finds `databases_and_cache/`. The PubChem table is required; the webchem table is optional and skipped with a warning when missing.

## Command line

`get_smiles.py` resolves a file of CAS numbers to SMILES, PubChem CID and InChIKey. Each CAS is taken from the first source that knows it:

| # | Source | Kind | Flag |
|---|---|---|---|
| 1 | PubChem | local copy of the PubChem FTP tables | always |
| 2 | Webchem | local precomputed R/webchem table (C&L + REACH CAS lists) | if present |
| 3 | CAS Registry (CAS Common Chemistry) | API + persistent cache | `--api cas_registry` |
| 4 | cirpy (NCI Cactus), then PubChem REST | API + persistent caches | `--api cirpy pubchem_rest` |

`--api` takes the APIs in priority order. The CAS Registry API needs `CAS_REGISTRY_SERVICE_API_KEY` in `.env`.

```bash
uv run python -m chemical_identifier_lookup.get_smiles --file cas.csv --out out.csv --api cas_registry cirpy
```

Output columns: `cas, SMILES, CID, InChIKey, source` (one row per unique CAS; `source` is empty when nothing was found). Use `--db-dir` to point at the databases, `--refresh-failed-after-days N` to re-query cached API misses older than N days, and `--database_out FILE` to also write a duckdb table `cas_to_smiles`. API queries write to the caches in the database folder, so it must be writable.

The repo can also be cloned into a subfolder of another project; internal imports are relative.

## Layout

```
get_smiles.py      CLI entrypoint (read CAS file, run cascade, write output)
resolver.py        the cascade
src/               one module per source (pubchem_local, webchem_local, cas_registry, cirpy, pubchem_rest) + api_cache
build_db/          scripts that (re)build the local databases and the convenience duckdb
databases_and_cache/   all data, git-ignored (see its README)
tests/             uv run --with pytest pytest --import-mode=importlib tests
```

## Building the databases

```bash
uv run python -m chemical_identifier_lookup.build_db.download_pubchem   # ~10 GB download, verifies md5, builds parquet (+ --keep-raw to keep the .gz files)
uv run python -m chemical_identifier_lookup.build_db.build_webchem_db   # raw webchem txt -> one csv
uv run python -m chemical_identifier_lookup.build_db.build_duckdb       # optional: all dbs + caches in one duckdb
```

Every database and cache has a `<name>.meta.json` next to it recording where and when the data was retrieved (exact URLs, FTP timestamps, md5s, retrieval dates, row counts, git commit). The API caches store `last_query_attempt` for every CAS.

PubChem has no CAS table: CAS numbers are the synonyms (from `CID-Synonym-filtered.gz`) that look like a CAS RN. A CAS linked to several CIDs resolves to the lowest CID (`n_cids_for_cas` in the parquet shows the ambiguity).
