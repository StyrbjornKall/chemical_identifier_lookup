import gzip
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import polars as pl
import pytest

from chemical_identifier_lookup import resolver
from chemical_identifier_lookup.build_db import download_pubchem
from chemical_identifier_lookup.build_db.build_webchem_db import build, date_from_filename
from chemical_identifier_lookup.get_smiles import read_identifiers
from chemical_identifier_lookup.src.api_cache import ApiCache, cached_lookup
from chemical_identifier_lookup.src.db_dir import default_db_dir


def make_db(tmp_path: Path) -> Path:
    (tmp_path / "pubchem").mkdir()
    (tmp_path / "webchem").mkdir()
    pl.DataFrame(
        {"cas": ["50-00-0", "64-17-5"], "cid": [712, 702], "smiles": ["C=O", "CCO"], "inchikey": ["IK1", "IK2"], "n_cids_for_cas": [1, 1]}
    ).write_parquet(tmp_path / "pubchem" / "pubchem_cas_smiles.parquet")
    pl.DataFrame(
        {"CAS": ["64-17-5", "71-43-2"], "SMILES": ["OCC", "c1ccccc1"], "data_source": "webchem", "date_of_retrieval": "2024-05-27"}
    ).write_csv(tmp_path / "webchem" / "webchem_cas_smiles.csv")
    return tmp_path


def test_cascade_priority_and_unresolved(tmp_path):
    out = resolver.resolve(pl.Series(["64-17-5", "71-43-2", "50-00-0", "0-00-0"]), make_db(tmp_path))
    rows = {r["cas"]: r for r in out.iter_rows(named=True)}
    assert rows["64-17-5"]["SMILES"] == "CCO" and rows["64-17-5"]["source"] == "PubChem local"  # PubChem wins over webchem
    assert rows["71-43-2"]["source"] == "Webchem local" and rows["71-43-2"]["CID"] is None
    assert rows["50-00-0"]["InChIKey"] == "IK1"
    assert rows["0-00-0"]["SMILES"] is None and rows["0-00-0"]["source"] is None
    assert out.columns == ["cas", "SMILES", "CID", "InChIKey", "name", "iupac_name", "source"]
    assert out["name"].null_count() == out.height  # no names table


def test_missing_webchem_table_is_skipped(tmp_path):
    db = make_db(tmp_path)
    (db / "webchem" / "webchem_cas_smiles.csv").unlink()
    out = resolver.resolve(pl.Series(["50-00-0", "71-43-2"]), db)
    assert out["source"].to_list() == ["PubChem local", None]
    assert resolver.resolve(pl.Series(["71-43-2"]), db)["SMILES"].to_list() == [None]  # nothing found anywhere


def test_db_dir_from_argument_or_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("CAS_SMILES_STORAGE", str(make_db(tmp_path)))
    assert default_db_dir() == tmp_path
    assert resolver.resolve(pl.Series(["50-00-0"]))["SMILES"].item() == "C=O"
    assert resolver.resolve(pl.Series(["50-00-0"]), str(tmp_path))["SMILES"].item() == "C=O"


def test_read_identifiers_splits_multi_cas_cells(tmp_path):
    f = tmp_path / "cas.csv"
    f.write_text("50-00-0; 64-17-5\n71-43-2\n\n")
    assert read_identifiers(str(f)).to_list() == ["50-00-0", "64-17-5", "71-43-2"]


def test_api_cache_roundtrip_and_negative_refresh(tmp_path):
    path = tmp_path / "c.jsonl"
    cache = ApiCache(path, endpoint="x")
    cache.put("50-00-0", 200, {"a": 1}, smiles="C=O")
    cache.put("0-00-0", 404, None)
    reloaded = ApiCache(path, endpoint="x")
    assert reloaded.get("50-00-0")["smiles"] == "C=O"
    assert "last_query_attempt" in reloaded.get("0-00-0")
    assert reloaded.get("0-00-0", refresh_failed_after_days=1) is not None  # fresh negative stays cached
    old = reloaded._entries["0-00-0"]
    old["last_query_attempt"] = (datetime.now(timezone.utc) - timedelta(days=5)).isoformat()
    assert reloaded.get("0-00-0", refresh_failed_after_days=1) is None  # stale negative is re-queried
    assert reloaded.get("50-00-0", refresh_failed_after_days=1) is not None  # hits never expire


def test_cached_lookup_only_fetches_misses_and_skips_transient_errors(tmp_path):
    cache = ApiCache(tmp_path / "c.jsonl", endpoint="x")
    cache.put("50-00-0", 200, None, smiles="C=O")
    calls = []

    def fetch(cas):
        calls.append(cas)
        return {"64-17-5": (200, "CCO", {"smiles": "CCO"}), "0-00-0": (404, None, {}), "1-1-1": (503, None, {})}[cas]

    df = cached_lookup(["50-00-0", "64-17-5", "0-00-0", "1-1-1"], cache, fetch)
    assert sorted(calls) == ["0-00-0", "1-1-1", "64-17-5"]
    assert df.filter(pl.col("SMILES").is_not_null())["cas"].sort().to_list() == ["50-00-0", "64-17-5"]
    assert cache.get("1-1-1") is None and cache.get("0-00-0") is not None
    calls.clear()
    cached_lookup(["50-00-0", "64-17-5", "0-00-0"], cache, fetch)
    assert calls == []


def test_webchem_filename_date_and_merge(tmp_path):
    assert date_from_filename(Path("All_C&L_20240527_CAS_With_SMILES_from_webchem.txt")) == "2024-05-27"
    cl = tmp_path / "All_C&L_20240527_x.txt"
    cl.write_text('"CAS"\t"SMILES_WC"\r\n"1"\t"50-00-0"\t"C=O"\r\n"2"\t"1-1-1"\tNA\r\n')
    reach = tmp_path / "All_REACH_20240522_y.txt"
    reach.write_text('"SMILES_WC"\t"CAS"\n"C=O"\t"50-00-0"\n"CCO"\t"64-17-5"\n')
    df = build([cl, reach])
    assert df.columns == ["CAS", "SMILES", "data_source", "date_of_retrieval"]
    assert df["CAS"].to_list() == ["50-00-0", "64-17-5"]
    assert df.filter(pl.col("CAS") == "50-00-0")["date_of_retrieval"].item() == "2024-05-27"
    reach.write_text('"SMILES_WC"\t"CAS"\n"OTHER"\t"50-00-0"\n')
    with pytest.raises(ValueError):
        build([cl, reach])


def test_no_pandas_in_subrepo():
    root = Path(__file__).resolve().parents[1]
    offenders = [str(p) for p in root.rglob("*.py") if ".venv" not in p.parts and "pandas" in p.read_text() and p.name != Path(__file__).name]
    assert not offenders


def make_compounds(tmp_path: Path, monkeypatch) -> Path:
    """Build the compounds tables from tiny .gz files with the real build function."""
    db = make_db(tmp_path)
    raw = tmp_path / "raw"
    raw.mkdir()
    # CID 2244 has no CAS; CIDs 5 and 6 share an InChIKey
    keys = {702: "A" * 14 + "-" + "B" * 10 + "-N", 712: "C" * 14 + "-" + "D" * 10 + "-N", 2244: "E" * 14 + "-" + "F" * 10 + "-N"}
    keys[5] = keys[6] = "G" * 14 + "-" + "H" * 10 + "-N"
    smiles = {2244: "CC(=O)O", 702: "CCO", 6: "O", 712: "C=O", 5: "N"}
    with gzip.open(raw / "CID-SMILES.gz", "wt") as f:
        f.writelines(f"{c}\t{s}\n" for c, s in smiles.items())
    with gzip.open(raw / "CID-InChI-Key.gz", "wt") as f:
        f.writelines(f"{c}\tInChI=1S/x\t{k}\n" for c, k in keys.items())
    stats = download_pubchem.build_compounds(raw, db / "pubchem" / "pubchem_compounds.parquet", db / "pubchem" / "pubchem_inchikey.parquet")
    assert stats["n_compounds"] == 5 and stats["n_compounds_with_inchikey"] == 5
    return db


def test_cid_lookup_keeps_bad_and_unknown_rows(tmp_path, monkeypatch):
    db = make_compounds(tmp_path, monkeypatch)
    queries = ["2244", " 702 ", "abc", "-1", "0", "1.5", "9" * 30, "", "999", None, "702"]
    out = resolver.resolve(pl.Series(queries), db, identifier="cid")
    assert out.columns == ["query", "cas", "SMILES", "CID", "InChIKey", "name", "iupac_name", "source"]
    assert out["query"].to_list() == [q for q in queries if q is not None]
    assert out["SMILES"].to_list() == ["CC(=O)O", "CCO"] + [None] * 7 + ["CCO"]
    assert out["cas"].to_list()[:2] == [None, "64-17-5"]
    assert out["source"].to_list()[:3] == ["PubChem local", "PubChem local", None]


def test_cid_lookup_accepts_numbers(tmp_path, monkeypatch):
    db = make_compounds(tmp_path, monkeypatch)
    assert resolver.resolve(pl.Series([712]), db, identifier="cid")["SMILES"].to_list() == ["C=O"]
    assert resolver.resolve(pl.Series([712.0, 712.5]), db, identifier="cid")["SMILES"].to_list() == ["C=O", None]
    empty = resolver.resolve(pl.Series(["x", "y"]), db, identifier="cid")
    assert empty.height == 2 and empty["SMILES"].null_count() == 2 and empty["CID"].dtype == pl.Int64


def test_inchikey_lookup(tmp_path, monkeypatch):
    db = make_compounds(tmp_path, monkeypatch)
    shared = "G" * 14 + "-" + "H" * 10 + "-N"
    ethanol = "InChIKey=" + "a" * 14 + "-" + "b" * 10 + "-n"
    out = resolver.resolve(pl.Series([shared, ethanol, "nonsense", "Z" * 14 + "-" + "Z" * 10 + "-N"]), db, identifier="inchikey")
    assert out["CID"].to_list() == [5, 702, None, None]  # lowest CID for a shared key
    assert out["cas"].to_list() == [None, "64-17-5", None, None]
    assert out["query"][1] == ethanol


def test_several_cas_per_cid_takes_numerically_lowest(tmp_path, monkeypatch):
    db = make_compounds(tmp_path, monkeypatch)
    pl.DataFrame(
        {"cas": ["1000-00-0", "64-17-5"], "cid": [702, 702], "smiles": ["CCO"] * 2, "inchikey": ["k"] * 2, "n_cids_for_cas": [1, 1]}
    ).write_parquet(db / "pubchem" / "pubchem_cas_smiles.parquet")
    assert resolver.resolve(pl.Series(["702"]), db, identifier="cid")["cas"].to_list() == ["64-17-5"]
    (db / "pubchem" / "pubchem_cas_smiles.parquet").unlink()
    assert resolver.resolve(pl.Series(["702"]), db, identifier="cid")["cas"].to_list() == [None]


def test_identifier_setup_errors(tmp_path):
    db = make_db(tmp_path)
    with pytest.raises(ValueError):
        resolver.resolve(pl.Series(["1"]), db, identifier="name")
    with pytest.raises(ValueError):
        resolver.resolve(pl.Series(["1"]), db, ["cirpy"], identifier="cid")
    for identifier in ("cid", "inchikey"):
        with pytest.raises(FileNotFoundError, match="--tables compounds"):
            resolver.resolve(pl.Series(["1"]), db, identifier=identifier)


def test_names_are_added_by_cid(tmp_path, monkeypatch):
    db = make_compounds(tmp_path, monkeypatch)
    raw = tmp_path / "raw"
    with gzip.open(raw / "CID-Title.gz", "wt") as f:
        f.write('702\tEthanol\n712\tFormaldehyde\n2244\tSay "aspirin"\n')
    with gzip.open(raw / "CID-IUPAC.gz", "wt") as f:
        f.write("702\tethanol\n5\tazane\n")
    stats = download_pubchem.build_names(raw, db / "pubchem" / "pubchem_names.parquet")
    assert stats["n_compounds"] == 4 and stats["n_compounds_with_name"] == 3

    out = resolver.resolve(pl.Series(["2244", "abc", "702", "5"]), db, identifier="cid")
    assert out["query"].to_list() == ["2244", "abc", "702", "5"]
    assert out["name"].to_list() == ['Say "aspirin"', None, "Ethanol", None]
    assert out["iupac_name"].to_list() == [None, None, "ethanol", "azane"]
    cas = resolver.resolve(pl.Series(["50-00-0", "71-43-2"]), db)  # webchem hit has no CID
    assert cas["name"].to_list() == ["Formaldehyde", None]
