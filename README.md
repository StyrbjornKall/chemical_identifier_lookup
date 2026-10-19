# Map CAS to SMILES
This repo contains a bunch of convenience scripts for mapping a list of CAS numbers to SMILES. It does some preprocessing and makes a lookup using a local copy of PubChem, and API calls through Webchem (Cactus) and PubMed.

Based on ~100 000 CAS numbers tested, PubChem usually finds 95% of them. About 1000 of the remaining ones could be found in Webchem and another 200 through PubMed.

## Databases and caches
Local reference tables and persistent caches live in `databases_and_cache/` (git-ignored, see its README).
`get_smiles.py` keeps two caches there so repeated runs, including new dated pipeline runs, do not re-query the APIs:
`cas_smiles_cache.csv` (resolved SMILES) and `cas_registry_cache.jsonl` (full CAS Common Chemistry responses).
Use `--query-cas-registry-api` (needs `CAS_REGISTRY_SERVICE_API_KEY` in `.env`) to query the official CAS registry before Cactus/cirpy.

