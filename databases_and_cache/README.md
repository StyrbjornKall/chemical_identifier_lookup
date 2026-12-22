# databases_and_cache

Local CAS → SMILES databases and persistent API caches used by `../get_smiles.py`.
Everything here except this README is git-ignored (large and/or regenerable).
The pipeline reaches this directory through `CAS_SMILES_STORAGE` in `.env`.
Each database/cache has a `*.meta.json` sidecar with its provenance.

| Path | What | Built by |
|---|---|---|
| `pubchem/pubchem_cas_smiles.parquet` | PubChem `cas, cid, smiles, inchikey, n_cids_for_cas` (~4.3M CAS) | `build_db/download_pubchem.py` |
| `pubchem/pubchem_compounds.parquet` | every PubChem compound: `cid, smiles, inchikey`, sorted by CID (for CID and InChIKey lookups) | `build_db/download_pubchem.py --tables compounds` |
| `pubchem/pubchem_inchikey.parquet` | `inchikey, cid`, sorted by InChIKey | `build_db/download_pubchem.py --tables compounds` |
| `pubchem/pubchem_names.parquet` | `cid, name, iupac_name`, sorted by CID (for the name columns) | `build_db/download_pubchem.py --tables names` |
| `webchem/raw/*.txt` | raw R/webchem output (C&L 2024-05-27, REACH 2024-05-22) | – (original data) |
| `webchem/webchem_cas_smiles.csv` | `CAS, SMILES, data_source, date_of_retrieval` (59,331 CAS, webchem results only) | `build_db/build_webchem_db.py` |
| `api_cache/cas_registry.jsonl`, `cirpy.jsonl`, `pubchem_rest.jsonl` | one line per queried CAS: `cas, status_code, last_query_attempt, smiles, cid, inchikey, response` (raw API payload). Found and not-found results are cached, transient errors are not | `get_smiles.py --api ...` |
| `cas_to_smiles.duckdb` | all of the above in one db (tables per source, `all_sources`, `cas_to_smiles_best`, `sources_metadata`) | `build_db/build_duckdb.py` |
| `Cactus/` | NCI/CADD Cactus SDF dump (2012), not used | – |

To force a re-query of a CAS delete its line from the cache (or use `--refresh-failed-after-days`).
