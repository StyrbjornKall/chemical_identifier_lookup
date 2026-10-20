"""Download the PubChem FTP tables needed for CAS -> CID/SMILES/InChIKey and build the local db.

PubChem has no CAS table: CAS numbers are the synonyms of a CID that look like a CAS RN.
From https://ftp.ncbi.nlm.nih.gov/pubchem/Compound/Extras/ we use

    CID-Synonym-filtered.gz   CID <tab> synonym (names inconsistent with the structure removed)
    CID-SMILES.gz             CID <tab> isomeric SMILES
    CID-InChI-Key.gz          CID <tab> InChI <tab> InChIKey

Every file is downloaded (resumable) and verified against its published .md5. The result is
pubchem/pubchem_cas_smiles.parquet (cas, cid, smiles, inchikey, n_cids_for_cas) next to a
pubchem_cas_smiles.meta.json recording exact URLs, FTP timestamps, md5s and retrieval dates.
A CAS that maps to several CIDs resolves to the lowest CID (n_cids_for_cas keeps the ambiguity).

Usage (from the repo root):
    uv run python -m chem_utils.cas_to_smiles.build_db.download_pubchem [--keep-raw]
"""

import argparse
import hashlib
from pathlib import Path

import duckdb
import requests
from loguru import logger

from chem_utils.cas_to_smiles.build_db.metadata import git_commit, read_meta, update_meta, utc_now

BASE_URL = "https://ftp.ncbi.nlm.nih.gov/pubchem/Compound/Extras/"
FILES = ["CID-Synonym-filtered.gz", "CID-SMILES.gz", "CID-InChI-Key.gz"]
CAS_REGEX = r"^[0-9]{2,7}-[0-9]{2}-[0-9]$"
DB_DIR = Path(__file__).resolve().parents[1] / "databases_and_cache" / "pubchem"
OUT_NAME = "pubchem_cas_smiles.parquet"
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
    tsv = "delim='\t', header=false, quote='', escape='', compression='gzip'"
    con.execute(f"""
        CREATE TEMP TABLE cas_cid AS
        SELECT cid, trim(name) AS cas FROM (
            SELECT DISTINCT cid, name FROM read_csv({gz(FILES[0])}, {tsv},
                columns={{'cid': 'BIGINT', 'name': 'VARCHAR'}})
            WHERE regexp_matches(trim(name), '{CAS_REGEX}')
        )""")
    con.execute("""
        CREATE TEMP TABLE best AS
        SELECT cas, min(cid) AS cid, count(DISTINCT cid) AS n_cids_for_cas FROM cas_cid GROUP BY cas""")
    con.execute(f"""
        CREATE TEMP TABLE smiles AS
        SELECT cid, smiles FROM read_csv({gz(FILES[1])}, {tsv},
            columns={{'cid': 'BIGINT', 'smiles': 'VARCHAR'}})
        WHERE cid IN (SELECT cid FROM best)""")
    con.execute(f"""
        CREATE TEMP TABLE inchikey AS
        SELECT cid, inchikey FROM read_csv({gz(FILES[2])}, {tsv},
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


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--db-dir", type=Path, default=DB_DIR)
    p.add_argument("--keep-raw", action="store_true", help="keep the downloaded .gz files after building")
    p.add_argument("--skip-download", action="store_true", help="rebuild from existing raw files")
    args = p.parse_args()

    raw_dir = args.db_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    out = args.db_dir / OUT_NAME

    if args.skip_download:
        entries = read_meta(out)["source_files"]
    else:
        entries = []
        for name in FILES:
            entries.append(download(name, raw_dir))
            update_meta(out, source_files=entries)
    stats = build(raw_dir, out)
    logger.success(f"Built {out}: {stats}")
    update_meta(
        out,
        description="PubChem CAS -> CID/SMILES/InChIKey (CAS mined from CID-Synonym-filtered)",
        source_files=entries,
        cas_regex=CAS_REGEX,
        cid_tie_break="lowest CID",
        built_at=utc_now(),
        build_script="build_db/download_pubchem.py",
        git_commit=git_commit(),
        **stats,
    )
    if not args.keep_raw:
        for name in FILES:
            (raw_dir / name).unlink(missing_ok=True)
        logger.info("Deleted raw files (use --keep-raw to keep them)")


if __name__ == "__main__":
    main()
