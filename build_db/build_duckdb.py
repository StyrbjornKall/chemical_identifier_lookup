"""Merge all local databases and API caches into one convenience duckdb file.

Tables (identical columns: cas, smiles, cid, inchikey, data_source, date_of_retrieval):
    pubchem, webchem, cas_registry, cirpy, pubchem_rest   (only those that exist)
View  all_sources            union of the tables with a `priority` column (1 = best)
View  cas_to_smiles_best     one row per CAS from the highest-priority source with a SMILES
Table sources_metadata       the .meta.json sidecar of every database/cache

Usage (from the repo root):
    uv run python -m chem_utils.cas_to_smiles.build_db.build_duckdb [--out FILE]
"""

import argparse
import json
from pathlib import Path

import duckdb
from loguru import logger

from chem_utils.cas_to_smiles.build_db.metadata import read_meta

DB_DIR = Path(__file__).resolve().parents[1] / "databases_and_cache"
# (table, priority, path relative to DB_DIR)
SOURCES = [
    ("pubchem", 1, "pubchem/pubchem_cas_smiles.parquet"),
    ("webchem", 2, "webchem/webchem_cas_smiles.csv"),
    ("cas_registry", 3, "api_cache/cas_registry.jsonl"),
    ("cirpy", 4, "api_cache/cirpy.jsonl"),
    ("pubchem_rest", 5, "api_cache/pubchem_rest.jsonl"),
]
JSONL = "read_json('{path}', format='newline_delimited', columns={{cas: 'VARCHAR', status_code: 'INTEGER', last_query_attempt: 'TIMESTAMPTZ', smiles: 'VARCHAR', cid: 'BIGINT', inchikey: 'VARCHAR'}})"


def select_for(table: str, path: Path) -> str:
    if table == "pubchem":
        retrieved = min(f["downloaded_at"] for f in read_meta(path)["source_files"])[:10]
        return f"SELECT cas, smiles, cid, inchikey, 'pubchem' AS data_source, DATE '{retrieved}' AS date_of_retrieval FROM '{path}'"
    if table == "webchem":
        return (
            "SELECT CAS AS cas, SMILES AS smiles, NULL::BIGINT AS cid, NULL::VARCHAR AS inchikey, "
            f"data_source, CAST(date_of_retrieval AS DATE) AS date_of_retrieval FROM read_csv('{path}', header=true)"
        )
    return (
        f"SELECT cas, smiles, cid, inchikey, '{table}' AS data_source, "
        f"CAST(last_query_attempt AS DATE) AS date_of_retrieval FROM {JSONL.format(path=path)} WHERE smiles IS NOT NULL"
    )


def build(db_dir: Path, out: Path | None = None) -> Path:
    out = out or db_dir / "cas_to_smiles.duckdb"
    con = duckdb.connect(str(out))
    con.execute("CREATE OR REPLACE TABLE sources_metadata (name VARCHAR, meta JSON)")
    present = []
    for table, priority, rel in SOURCES:
        path = db_dir / rel
        if not path.exists():
            logger.warning(f"{rel} missing, skipping {table}")
            continue
        con.execute(f"CREATE OR REPLACE TABLE {table} AS {select_for(table, path)}")
        con.execute("INSERT INTO sources_metadata VALUES (?, ?)", [table, json.dumps(read_meta(path))])
        present.append((table, priority))
        logger.info(f"{table}: {con.execute(f'SELECT count(*) FROM {table}').fetchone()[0]} rows")
    union = " UNION ALL ".join(f"SELECT *, {prio} AS priority FROM {t}" for t, prio in present)
    con.execute(f"CREATE OR REPLACE VIEW all_sources AS {union}")
    con.execute(
        "CREATE OR REPLACE VIEW cas_to_smiles_best AS "
        "SELECT * EXCLUDE (priority) FROM all_sources WHERE smiles IS NOT NULL "
        "QUALIFY row_number() OVER (PARTITION BY cas ORDER BY priority) = 1"
    )
    best = con.execute("SELECT data_source, count(*) FROM cas_to_smiles_best GROUP BY 1 ORDER BY 2 DESC").fetchall()
    logger.success(f"Wrote {out}; best-source counts: {best}")
    con.close()
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--db-dir", type=Path, default=DB_DIR)
    p.add_argument("--out", type=Path, help="default: <db-dir>/cas_to_smiles.duckdb")
    args = p.parse_args()
    build(args.db_dir, args.out)


if __name__ == "__main__":
    main()
