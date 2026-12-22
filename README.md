# Map CAS, PubChem CID and InChIKey to SMILES

## Install

```bash
uv add "git+https://github.com/StyrbjornKall/chemical_identifier_lookup.git"
```

```python
import polars as pl
from chemical_identifier_lookup.resolver import resolve

df = resolve(pl.Series(["50-00-0", "64-17-5"]))
# columns: cas, SMILES, CID, InChIKey, source

# also use web APIs for CAS numbers not found locally
df = resolve(pl.Series(["50-00-0"]), apis=["cirpy", "pubchem_rest"])

# new feature; output also has a `query` column
df = resolve(pl.Series(["2244"]), identifier="cid")
```

The databases are not part of the package. Point to them with the `db_dir` argument (`--db-dir` on the command line) or `CAS_SMILES_STORAGE` (environment or `.env`), in that order of priority. Without either, only a source checkout finds `databases_and_cache/`. The PubChem table is required; the webchem table is optional and skipped with a warning when missing.

## Look up by PubChem CID or InChIKey

```python
resolve(pl.Series(["2244"]), db_dir, identifier="cid")
resolve(pl.Series(["BSYNRYMUTXBXSQ-UHFFFAOYSA-N"]), db_dir, identifier="inchikey")
```

```bash
uv run python -m chemical_identifier_lookup.get_smiles --identifier cid --file cids.csv --out out.csv
```

`identifier` is `"cas"` (default), `"cid"` or `"inchikey"`. CID and InChIKey lookups use only the local PubChem tables (no webchem, no APIs) and cover every PubChem compound. Build those tables first:

```bash
uv run python -m chemical_identifier_lookup.build_db.download_pubchem --tables compounds
```

The output is `query, cas, SMILES, CID, InChIKey, name, iupac_name, source`, where `query` is your input. `cas` is filled when the CAS table knows one for that CID; with several, the numerically lowest is given. An InChIKey shared by several CIDs resolves to the lowest. Malformed or unknown values give an empty row and never stop a run.

## Names

`name` (the title of the PubChem compound page) and `iupac_name` are looked up by CID in a local table, whatever the identifier or source. Rows without a CID (e.g. webchem hits) have no names. Build the table once:

```bash
uv run python -m chemical_identifier_lookup.build_db.download_pubchem --tables names
```

It is optional: without it both columns are empty and a warning is logged.

## Command line

`get_smiles.py` resolves a file of CAS numbers to SMILES, PubChem CID, InChIKey and names. Each CAS is taken from the first source that knows it:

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

Output columns: `cas, SMILES, CID, InChIKey, name, iupac_name, source` (one row per unique CAS; `source` is empty when nothing was found). Use `--db-dir` to point at the databases, `--refresh-failed-after-days N` to re-query cached API misses older than N days, and `--database_out FILE` to also write a duckdb table `cas_to_smiles`. API queries write to the caches in the database folder, so it must be writable.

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
