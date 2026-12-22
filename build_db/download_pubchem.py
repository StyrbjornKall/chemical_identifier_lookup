"""Download the PubChem FTP tables needed for CAS -> CID/SMILES/InChIKey and build the local db.

PubChem has no CAS table: CAS numbers are the synonyms of a CID that look like a CAS RN.
From https://ftp.ncbi.nlm.nih.gov/pubchem/Compound/Extras/ we use

    CID-Synonym-filtered.gz   CID <tab> synonym (names inconsistent with the structure removed)
    CID-SMILES.gz             CID <tab> isomeric SMILES
    CID-InChI-Key.gz          CID <tab> InChI <tab> InChIKey
    CID-Title.gz              CID <tab> common name (the title of the PubChem compound page)
    CID-IUPAC.gz              CID <tab> IUPAC name

Every file is downloaded (resumable) and verified against its published .md5. The result is
pubchem/pubchem_cas_smiles.parquet (cas, cid, smiles, inchikey, n_cids_for_cas) next to a
pubchem_cas_smiles.meta.json recording exact URLs, FTP timestamps, md5s and retrieval dates.
A CAS that maps to several CIDs resolves to the lowest CID (n_cids_for_cas keeps the ambiguity).

--tables compounds (for CID and InChIKey lookups) covers every compound, with or without a CAS.
It needs only CID-SMILES and CID-InChI-Key and writes pubchem/pubchem_compounds.parquet (cid,
smiles, inchikey; sorted by cid), pubchem/pubchem_inchikey.parquet (inchikey, cid; sorted by
inchikey) and pubchem_compounds.meta.json.

--tables names (for the name and iupac_name output columns) writes pubchem/pubchem_names.parquet
(cid, name, iupac_name; sorted by cid) and pubchem_names.meta.json from CID-Title and CID-IUPAC.

Usage:
    uv run python -m chemical_identifier_lookup.build_db.download_pubchem [--tables cas compounds names] [--keep-raw]
"""

import argparse
import hashlib
from pathlib import Path

import duckdb
import requests
from loguru import logger

from ..src.db_dir import default_db_dir
from .metadata import git_commit, read_meta, update_meta, utc_now

BASE_URL = "https://ftp.ncbi.nlm.nih.gov/pubchem/Compound/Extras/"
FILES = ["CID-Synonym-filtered.gz", "CID-SMILES.gz", "CID-InChI-Key.gz", "CID-Title.gz", "CID-IUPAC.gz"]
CAS_REGEX = r"^[0-9]{2,7}-[0-9]{2}-[0-9]$"
OUT_NAME = "pubchem_cas_smiles.parquet"
COMPOUNDS_NAME = "pubchem_compounds.parquet"
INCHIKEY_NAME = "pubchem_inchikey.parquet"
NAMES_NAME = "pubchem_names.parquet"
TABLE_FILES = {"cas": FILES[:3], "compounds": FILES[1:3], "names": FILES[3:]}
TSV = "delim='\\t', header=false, quote='', escape='', compression='gzip'"
CHUNK = 1 << 24


def md5_of(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        while chunk := f.read(CHUNK):
            h.update(chunk)
    return h.hexdigest()


def download(name: str, raw_dir: Path) -> dict:
    """Download (resuming) and md5-verify one file; returns its metadata entry."""
    url = BASE_URL + name
    path = raw_dir / name
    head = requests.head(url, allow_redirects=True, timeout=60)
    head.raise_for_status()
    size = int(head.headers["Content-Length"])
    md5_expected = requests.get(url + ".md5", timeout=60).text.split()[0]

    have = path.stat().st_size if path.exists() else 0
    if have != size:
        headers = {"Range": f"bytes={have}-"} if 0 < have < size else {}
        if not headers:
            have = 0
        logger.info(f"Downloading {url} ({size / 1e9:.2f} GB, resuming at {have / 1e9:.2f} GB)")
        with requests.get(url, headers=headers, stream=True, timeout=60) as r:
            r.raise_for_status()
            with open(path, "ab" if headers else "wb") as f:
                for chunk in r.iter_content(CHUNK):
                    f.write(chunk)
    md5 = md5_of(path)
    if md5 != md5_expected:
        raise ValueError(f"md5 mismatch for {name}: expected {md5_expected}, got {md5}")
    logger.success(f"{name}: md5 verified")
    return {
        "file": name,
        "url": url,
        "ftp_last_modified": head.headers.get("Last-Modified"),
        "size_bytes": size,
        "md5_expected": md5_expected,
        "md5_verified": True,
        "downloaded_at": utc_now(),
    }


def build(raw_dir: Path, out: Path) -> dict:
    con = duckdb.connect()
    con.execute(f"SET temp_directory='{out.parent}/duckdb_tmp'")
    gz = lambda n: f"'{raw_dir / n}'"
    con.execute(f"""
        CREATE TEMP TABLE cas_cid AS
        SELECT cid, trim(name) AS cas FROM (
            SELECT DISTINCT cid, name FROM read_csv({gz(FILES[0])}, {TSV},
                columns={{'cid': 'BIGINT', 'name': 'VARCHAR'}})
            WHERE regexp_matches(trim(name), '{CAS_REGEX}')
        )""")
    con.execute("""
        CREATE TEMP TABLE best AS
        SELECT cas, min(cid) AS cid, count(DISTINCT cid) AS n_cids_for_cas FROM cas_cid GROUP BY cas""")
    con.execute(f"""
        CREATE TEMP TABLE smiles AS
        SELECT cid, smiles FROM read_csv({gz(FILES[1])}, {TSV},
            columns={{'cid': 'BIGINT', 'smiles': 'VARCHAR'}})
        WHERE cid IN (SELECT cid FROM best)""")
    con.execute(f"""
        CREATE TEMP TABLE inchikey AS
        SELECT cid, inchikey FROM read_csv({gz(FILES[2])}, {TSV},
            columns={{'cid': 'BIGINT', 'inchi': 'VARCHAR', 'inchikey': 'VARCHAR'}})
        WHERE cid IN (SELECT cid FROM best)""")
    con.execute(f"""
        COPY (
            SELECT b.cas, b.cid, s.smiles, k.inchikey, b.n_cids_for_cas
            FROM best b LEFT JOIN smiles s USING (cid) LEFT JOIN inchikey k USING (cid)
            ORDER BY b.cas
        ) TO '{out}' (FORMAT parquet, COMPRESSION zstd)""")
    stats = con.execute(f"""
        SELECT count(*), count(smiles), count(inchikey), count(*) FILTER (n_cids_for_cas > 1)
        FROM '{out}'""").fetchone()
    return {
        "n_cas": stats[0],
        "n_cas_with_smiles": stats[1],
        "n_cas_with_inchikey": stats[2],
        "n_cas_with_multiple_cids": stats[3],
        "duckdb_version": duckdb.__version__,
    }


def build_compounds(raw_dir: Path, out: Path, inchikey_out: Path) -> dict:
    """All compounds sorted by CID, and an InChIKey -> CID table sorted by InChIKey."""
    con = duckdb.connect()
    con.execute(f"SET temp_directory='{out.parent}/duckdb_tmp'")
    gz = lambda n: f"'{raw_dir / n}'"
    # write to temporary files so a failed build never leaves a truncated table behind
    tmp, inchikey_tmp = out.with_suffix(".tmp"), inchikey_out.with_suffix(".tmp")
    con.execute(f"""
        COPY (
            SELECT cid, s.smiles, k.inchikey
            FROM read_csv({gz(FILES[1])}, {TSV}, columns={{'cid': 'BIGINT', 'smiles': 'VARCHAR'}}) s
            LEFT JOIN (
                SELECT cid, inchikey FROM read_csv({gz(FILES[2])}, {TSV},
                    columns={{'cid': 'BIGINT', 'inchi': 'VARCHAR', 'inchikey': 'VARCHAR'}})
            ) k USING (cid)
            ORDER BY cid
        ) TO '{tmp}' (FORMAT parquet, COMPRESSION zstd)""")
    con.execute(f"""
        COPY (SELECT inchikey, cid FROM read_parquet('{tmp}') WHERE inchikey IS NOT NULL ORDER BY inchikey, cid)
        TO '{inchikey_tmp}' (FORMAT parquet, COMPRESSION zstd)""")
    stats = con.execute(f"SELECT count(*), count(smiles), count(inchikey) FROM read_parquet('{tmp}')").fetchone()
    con.close()
    tmp.replace(out)
    inchikey_tmp.replace(inchikey_out)
    return {
        "n_compounds": stats[0],
        "n_compounds_with_smiles": stats[1],
        "n_compounds_with_inchikey": stats[2],
        "duckdb_version": duckdb.__version__,
    }


def build_names(raw_dir: Path, out: Path) -> dict:
    """Common and IUPAC name of every compound that has either, sorted by CID."""
    con = duckdb.connect()
    con.execute(f"SET temp_directory='{out.parent}/duckdb_tmp'")
    read = lambda n, column: (
        f"read_csv('{raw_dir / n}', {TSV}, columns={{'cid': 'BIGINT', '{column}': 'VARCHAR'}})"
    )
    tmp = out.with_suffix(".tmp")
    con.execute(f"""
        COPY (
            SELECT cid, t.name, i.iupac_name
            FROM {read(FILES[3], "name")} t FULL JOIN {read(FILES[4], "iupac_name")} i USING (cid)
            ORDER BY cid
        ) TO '{tmp}' (FORMAT parquet, COMPRESSION zstd)""")
    stats = con.execute(f"SELECT count(*), count(name), count(iupac_name) FROM read_parquet('{tmp}')").fetchone()
    con.close()
    tmp.replace(out)
    return {
        "n_compounds": stats[0],
        "n_compounds_with_name": stats[1],
        "n_compounds_with_iupac_name": stats[2],
        "duckdb_version": duckdb.__version__,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--db-dir", type=Path, default=default_db_dir() / "pubchem", help="the pubchem folder (default: %(default)s)")
    p.add_argument("--tables", nargs="+", choices=list(TABLE_FILES), default=["cas"], help="cas: for CAS lookups; compounds: for CID and InChIKey lookups; names: for the name columns (default: cas)")
    p.add_argument("--keep-raw", action="store_true", help="keep the downloaded .gz files after building")
    p.add_argument("--skip-download", action="store_true", help="rebuild from existing raw files")
    args = p.parse_args()

    raw_dir = args.db_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    outputs = {"cas": args.db_dir / OUT_NAME, "compounds": args.db_dir / COMPOUNDS_NAME, "names": args.db_dir / NAMES_NAME}
    tables = list(dict.fromkeys(args.tables))
    needed = [f for f in FILES if any(f in TABLE_FILES[t] for t in tables)]

    if args.skip_download:
        known = {e["file"]: e for out in outputs.values() for e in read_meta(out).get("source_files", [])}
        entries = {name: known[name] for name in needed}
    else:
        entries = {name: download(name, raw_dir) for name in needed}

    for table in tables:
        out = outputs[table]
        sources = [entries[name] for name in TABLE_FILES[table]]
        update_meta(out, source_files=sources)
        if table == "cas":
            stats = build(raw_dir, out)
            extra = {
                "description": "PubChem CAS -> CID/SMILES/InChIKey (CAS mined from CID-Synonym-filtered)",
                "cas_regex": CAS_REGEX,
                "cid_tie_break": "lowest CID",
            }
        elif table == "names":
            stats = build_names(raw_dir, out)
            extra = {"description": "PubChem CID -> common name (CID-Title) and IUPAC name (CID-IUPAC)"}
        else:
            stats = build_compounds(raw_dir, out, args.db_dir / INCHIKEY_NAME)
            extra = {"description": f"All PubChem compounds: CID -> SMILES/InChIKey, plus {INCHIKEY_NAME}"}
        logger.success(f"Built {out}: {stats}")
        update_meta(
            out,
            **extra,
            built_at=utc_now(),
            build_script="build_db/download_pubchem.py",
            git_commit=git_commit(),
            **stats,
        )

    if not args.keep_raw:
        for name in needed:
            (raw_dir / name).unlink(missing_ok=True)
        logger.info("Deleted raw files (use --keep-raw to keep them)")


if __name__ == "__main__":
    main()
