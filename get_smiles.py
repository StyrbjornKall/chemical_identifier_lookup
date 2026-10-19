import argparse
import os
import sys
import time
from pathlib import Path
import duckdb
import pandas as pd
import polars as pl
from loguru import logger

# Allow importing from the parent src/ directory
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.setup_logger import setup_logger
from chem_utils.cas_to_smiles.cheminformant_api import (
    identifiers_to_smiles_cheminformant,
)
from chem_utils.cas_to_smiles.cactus_api import fetch_smiles_from_cas_cactus_parallel
from chem_utils.cas_to_smiles.cirpy_api import identifiers_to_smiles_cirpy
from chem_utils.cas_to_smiles.cas_registry_service_api import (
    CasRegistryCache,
    fetch_smiles_from_cas_cas_registry_parallel,
)

# Persistent databases and caches shipped with the package (not tracked in git)
DB_DIR = Path(__file__).resolve().parent / "databases_and_cache"
DEFAULT_SMILES_CACHE = DB_DIR / "cas_smiles_cache.csv"
DEFAULT_CAS_REGISTRY_CACHE = DB_DIR / "cas_registry_cache.jsonl"


def parse_args():
    parser = argparse.ArgumentParser(
        description="Map CAS numbers to CIDs and SMILES using PubChem flat files."
    )
    parser.add_argument(
        "-f",
        "--file",
        required=True,
        help="Input file with CAS numbers (.csv, .csv.zip, or .txt)",
    )
    parser.add_argument(
        "-n",
        "--chemical-names-file",
        required=False,
        help="Input file with chemical names (.csv, .csv.zip, or .txt)",
    )
    parser.add_argument(
        "-o",
        "--out",
        default="tmp_out.txt",
        help="Output file name (default: tmp_out.txt)",
    )
    parser.add_argument(
        "--database_out", required=False, help="Output file path for duckdb database"
    )
    parser.add_argument(
        "--cas_cid_file",
        required=False,
        help="PubChem CID-CAS mapping file (default: CID-CAS-filtered)",
    )
    parser.add_argument(
        "--cid_smiles_file",
        required=False,
        help="PubChem CID-SMILES mapping file (default: CID-SMILES)",
    )
    parser.add_argument(
        "--candl_smiles_file",
        required=False,
        help="CANDL CAS-SMILES mapping file (default: CANDL_CAS_SMILES)",
    )
    parser.add_argument(
        "--reach_smiles_file",
        required=False,
        help="REACH CAS-SMILES mapping file (default: REACH_CAS_SMILES)",
    )
    parser.add_argument(
        "--query-pubchem-api",
        action="store_true",
        help="Query PubChem API for missing SMILES",
    )
    parser.add_argument(
        "--query-cas-registry-api",
        action="store_true",
        help="Query the CAS Common Chemistry API for missing SMILES "
        "(takes precedence over Cactus/cirpy; requires CAS_REGISTRY_SERVICE_API_KEY)",
    )
    parser.add_argument(
        "--cas-registry-cache",
        default=str(DEFAULT_CAS_REGISTRY_CACHE),
        help="JSONL file caching the full CAS Registry response for every request "
        "(default: %(default)s)",
    )
    parser.add_argument(
        "--smiles-cache",
        default=str(DEFAULT_SMILES_CACHE),
        help="Persistent CSV cache of resolved SMILES (cas, SMILES, CID, source, status_code), "
        "read with --use-cached and updated on every run (default: %(default)s)",
    )
    parser.add_argument(
        "--query-cactus-api",
        action="store_true",
        help="Query Cactus API for missing SMILES",
    )
    parser.add_argument(
        "--use-cirpy", action="store_true", help="Use cirpy for querying Cactus"
    )
    parser.add_argument(
        "--use-cached",
        action="store_true",
        help="Reuse previously resolved SMILES from --smiles-cache",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Debug mode: print diagnostics and limit to 10 rows",
    )
    return parser.parse_args()


def read_input_file(path: str, debug: bool) -> pl.DataFrame:
    null_values = ["", "NA"]
    if path.endswith(".zip"):
        df = pd.read_csv(
            path,
            compression="zip",
            low_memory=False,
            na_values=null_values,
            header=None,
            names=["cas"],
        )
    elif path.endswith(".csv"):
        df = pd.read_csv(
            path, na_values=null_values, low_memory=False, header=None, names=["cas"]
        )
    elif path.endswith(".txt"):
        df = pd.read_csv(
            path, sep="\t", na_values=null_values, header=None, names=["cas"]
        )
    else:
        raise ValueError(
            "Unsupported file format. Please provide a .csv, .csv.zip, or .txt file. "
            "Script assumes the file contains a column named 'cas' with CAS numbers."
        )
    if debug:
        df = df.head(10)
    return pl.from_pandas(df)


def expand_cas_column(df: pl.DataFrame) -> pl.DataFrame:
    return (
        df.with_columns(pl.col("cas").cast(pl.Utf8).str.split(";"))
        .explode("cas")
        .with_columns(pl.col("cas").str.strip_chars())
    )


def main():
    args = parse_args()
    setup_logger(level="DEBUG" if args.debug else "INFO")
    # Control user specified at least one source of SMILES (local files, PubChem API, or Cactus API)
    if (
        not (args.cas_cid_file and args.cid_smiles_file)
        and not (args.candl_smiles_file and args.reach_smiles_file)
        and not args.query_pubchem_api
        and not args.query_cas_registry_api
        and not args.query_cactus_api
    ):
        raise ValueError(
            "No source of SMILES specified. Please provide local mapping files or enable API queries."
        )

    start_time = time.time()

    # Step 1: Read input
    logger.info("Loading data...")
    df = read_input_file(args.file, args.debug)
    logger.info(f"Data loaded with {df.height} rows and {df.width} columns.")

    # Step 2: Split rows with multiple CAS numbers
    df = expand_cas_column(df)
    if args.debug:
        logger.debug(df.head())

    # Optional: try to load cache of previously fetched SMILES to avoid redundant API calls, reads cache file with columns: cas, SMILES, CID, source, status_code
    old_cache_df = None
    if args.use_cached and os.path.exists(args.smiles_cache):
        logger.info(f"Cache file {args.smiles_cache} found. Loading...")
        cache = pl.read_csv(
            args.smiles_cache,
            separator=",",
            has_header=True,
            schema={
                "cas": pl.Utf8,
                "SMILES": pl.Utf8,
                "CID": pl.Int64,
                "source": pl.Utf8,
                "status_code": pl.Int64,
            },
            null_values=["", "NA", "null", "None"],
        )
        logger.info(f"Loaded cache with {cache.height} rows.")
        old_cache_df = cache.to_pandas()  # Store for later merge
        df = df.join(cache, on="cas", how="left")
        if args.debug:
            logger.debug(df.head())
        logger.info(
            f"After joining with cache, {df.filter(pl.col('SMILES').is_not_null()).height} rows have SMILES from cache."
        )
    else:
        logger.info(
            "No cache file found or --use-cached not set. Proceeding without cache."
        )
        # Add empty columns for SMILES, CID, source, and status_code to maintain consistent schema
        df = df.with_columns(
            pl.lit(None).cast(pl.Utf8).alias("SMILES"),
            pl.lit(None).cast(pl.Int64).alias("CID"),
            pl.lit(None).cast(pl.Utf8).alias("source"),
            pl.lit(None).cast(pl.Int64).alias("status_code"),
        )

    # Step 3: Load CAS --> CID mapping
    if args.cid_smiles_file and args.cas_cid_file:
        logger.info("Loading CID --> cas mapping...")
        cas_cid = pl.read_csv(
            args.cas_cid_file,
            separator=" ",
            has_header=False,
            new_columns=["CID", "cas"],
            schema={"CID": pl.Int64, "cas": pl.Utf8},
        )
        cid_smiles = pl.read_csv(
            args.cid_smiles_file,
            separator="\t",
            has_header=False,
            new_columns=["CID", "SMILES"],
            schema={"CID": pl.Int64, "SMILES": pl.Utf8},
            n_rows=100000 if args.debug else None,
        )

        # Build a deduplicated cas -> CID -> SMILES lookup table
        cas_smiles_lookup = (
            cas_cid.join(cid_smiles, on="CID", how="left")
            .unique(subset=["cas"])
            .select(["cas", "CID", "SMILES"])
        )
        if args.debug:
            logger.debug(cas_smiles_lookup.head())

        n_missing = df.filter(
            pl.col("cas").is_not_null() & pl.col("SMILES").is_null()
        ).height
        logger.info(f"Fetching SMILES for {n_missing} CAS numbers without SMILES...")

        failed_cid = cas_smiles_lookup.filter(
            pl.col("cas").is_in(df["cas"].drop_nulls()) & pl.col("CID").is_null()
        ).height
        logger.info(f"Failed to find CID for {failed_cid} cas numbers...")

        # Left-join the lookup onto df, coalescing to fill only null values
        df = (
            df.join(cas_smiles_lookup, on="cas", how="left", suffix="_lookup")
            .with_columns(
                pl.coalesce(["SMILES", "SMILES_lookup"]).alias("SMILES"),
                pl.coalesce(["CID", "CID_lookup"]).alias("CID"),
                pl.when(
                    pl.col("source").is_null() & pl.col("SMILES_lookup").is_not_null()
                )
                .then(pl.lit("PubChem local"))
                .otherwise(pl.col("source"))
                .alias("source"),
            )
            .drop(["SMILES_lookup", "CID_lookup"])
        )

        failed_smiles = df.filter(
            pl.col("cas").is_not_null() & pl.col("SMILES").is_null()
        ).height
        logger.info(f"Failed to find SMILES for {failed_smiles} CAS numbers...")

        elapsed = time.time() - start_time
        logger.info(f"Execution time: {elapsed:.2f}s")

    # Convert back to pandas for output
    df = df.to_pandas()

    # Step 6. Check for the remaining CAS numbers with no SMILES after local mapping using CandL and REACH datasets
    if args.reach_smiles_file and args.candl_smiles_file:
        unique_cas = df[df.cas.notna() & df.SMILES.isna()]["cas"].unique()
        logger.info(
            f"Number of unique CAS numbers with no SMILES after local mapping: {len(unique_cas)}/{df.cas.nunique()}"
        )
        logger.info(
            f"Attempting to fetch SMILES for remaining {len(unique_cas)} CAS numbers using CandL and REACH datasets..."
        )
        candl = pl.read_csv(
            args.candl_smiles_file,
            separator=",",
            has_header=True,
            schema={
                "CAS": pl.Utf8,
                "SMILES_WC": pl.Utf8,
                "CID": pl.Int64,
                "SMILES_PC": pl.Utf8,
                "SMILES_CIR": pl.Utf8,
                "SMILES": pl.Utf8,
            },
            n_rows=100000 if args.debug else None,
            null_values=["", "NA", "null", "None"],
        )
        reach = pl.read_csv(
            args.reach_smiles_file,
            separator=",",
            has_header=True,
            schema={
                "CAS": pl.Utf8,
                "SMILES_WC": pl.Utf8,
                "CID": pl.Int64,
                "SMILES_PC": pl.Utf8,
                "SMILES_CIR": pl.Utf8,
                "SMILES": pl.Utf8,
            },
            n_rows=100000 if args.debug else None,
            null_values=["", "NA", "null", "None"],
        )

        logger.debug(candl.head())
        logger.debug(reach.head())

        # Combine CandL and REACH datasets
        combined = pl.concat([candl, reach], how="vertical").unique(subset=["CAS"])

        combined_unique = combined.unique(subset=["CAS"])
        smiles_df_combined = combined_unique.join(
            pl.DataFrame({"cas": list(unique_cas)}),
            left_on="CAS",
            right_on="cas",
            how="right",
        ).select(["cas", "SMILES_WC", "CID", "SMILES_PC", "SMILES_CIR"])
        smiles_lookup = smiles_df_combined.to_pandas().set_index("cas")

        # Fill SMILES from CandL/REACH datasets, prioritizing SMILES_PC > SMILES_CIR > SMILES_WC, keeping track of source (_PC = PubChem, _CIR = CACTUS, WEBCHEM)
        df["SMILES"] = df["SMILES"].fillna(df["cas"].map(smiles_lookup["SMILES_PC"]))
        df["CID"] = df["CID"].fillna(df["cas"].map(smiles_lookup["CID"]))
        df["source"] = df["source"].fillna(
            df["cas"].map(
                smiles_lookup.apply(
                    lambda row: (
                        "CandL/REACH PubChem" if pd.notna(row["SMILES_PC"]) else None
                    ),
                    axis=1,
                )
            )
        )
        df["SMILES"] = df["SMILES"].fillna(df["cas"].map(smiles_lookup["SMILES_CIR"]))
        df["source"] = df["source"].fillna(
            df["cas"].map(
                smiles_lookup.apply(
                    lambda row: (
                        "CandL/REACH Cactus" if pd.notna(row["SMILES_CIR"]) else None
                    ),
                    axis=1,
                )
            )
        )
        df["SMILES"] = df["SMILES"].fillna(df["cas"].map(smiles_lookup["SMILES_WC"]))
        df["source"] = df["source"].fillna(
            df["cas"].map(
                smiles_lookup.apply(
                    lambda row: (
                        "CandL/REACH WebChem" if pd.notna(row["SMILES_WC"]) else None
                    ),
                    axis=1,
                )
            )
        )

        unique_cas = df[df.cas.notna() & df.SMILES.isna()]["cas"].unique()
        logger.info(
            f"Number of unique CAS numbers with no SMILES after CandL/REACH mapping: {len(unique_cas)}/{df.cas.nunique()}"
        )

    # Step 8: Use PubChem API to fetch SMILES for any remaining CAS numbers without SMILES
    if args.query_pubchem_api:
        unique_cas = df[df.cas.notna() & df.SMILES.isna()]["cas"].unique()
        logger.info(
            f"Number of unique CAS numbers with no SMILES: {len(unique_cas)}/{df.cas.nunique()}"
        )
        logger.info(f"Fetching {len(unique_cas)} SMILES from PubChem API...")
        smiles_mapping_pm = identifiers_to_smiles_cheminformant(
            identifiers=list(unique_cas), properties=["canonical_smiles"]
        )
        smiles_mapping_pm = smiles_mapping_pm.rename(
            columns={
                "input_identifier": "cas",
                "canonical_smiles": "SMILES",
                "cid": "CID",
            }
        )
        smiles_mapping_pm.loc[smiles_mapping_pm["SMILES"].notna(), "source"] = (
            "PubChem API"
        )
        logger.success(
            f"Found SMILES for {smiles_mapping_pm.SMILES.dropna().nunique()} CAS numbers using PubChem API."
        )
        lookup_pm = smiles_mapping_pm.set_index("cas")
        df["SMILES"] = df["SMILES"].fillna(df["cas"].map(lookup_pm["SMILES"]))
        df["CID"] = df["CID"].fillna(df["cas"].map(lookup_pm["CID"]))
        df["source"] = df["source"].fillna(df["cas"].map(lookup_pm["source"]))

    # Step 8b: Use CAS Common Chemistry API (takes precedence over Cactus/cirpy)
    if args.query_cas_registry_api:
        unique_cas = df[df.cas.notna() & df.SMILES.isna()]["cas"].unique()
        logger.info(
            f"Fetching {len(unique_cas)} SMILES from CAS Registry API "
            f"({df.cas.nunique()} unique CAS in total)..."
        )
        cache_path = args.cas_registry_cache
        os.makedirs(os.path.dirname(os.path.abspath(cache_path)), exist_ok=True)
        cr_cache = CasRegistryCache(cache_path)
        logger.info(f"CAS Registry cache {cache_path}: {len(cr_cache)} entries.")
        smiles_mapping_cr = pd.DataFrame(
            fetch_smiles_from_cas_cas_registry_parallel(
                unique_cas, debug=args.debug, cache=cr_cache
            ),
            columns=["cas", "SMILES", "status_code"],
        )
        smiles_mapping_cr.loc[smiles_mapping_cr["SMILES"].notna(), "source"] = (
            "CAS Registry API"
        )
        logger.success(
            f"Found SMILES for {smiles_mapping_cr.SMILES.dropna().nunique()} CAS numbers using CAS Registry API."
        )
        lookup_cr = smiles_mapping_cr.set_index("cas")
        df["SMILES"] = df["SMILES"].fillna(df["cas"].map(lookup_cr["SMILES"]))
        df["source"] = df["source"].fillna(df["cas"].map(lookup_cr["source"]))

    # Step 9: Use Cactus API to fetch SMILES for any remaining CAS numbers without SMILES
    if args.query_cactus_api:
        unique_cas = df[df.cas.notna() & df.SMILES.isna()]["cas"].unique()
        logger.info(
            f"Number of unique CAS numbers with no SMILES: {len(unique_cas)}/{df.cas.nunique()}"
        )
        if args.use_cirpy:
            logger.info(
                f"Fetching {len(unique_cas)} SMILES from Cactus API using cirpy..."
            )
            smiles_mapping_cirpy = identifiers_to_smiles_cirpy(identifiers=unique_cas)
            smiles_mapping_cirpy = smiles_mapping_cirpy.rename(
                columns={"input_identifier": "cas", "SMILES": "SMILES"}
            )
            smiles_mapping_cirpy.loc[
                smiles_mapping_cirpy["SMILES"].notna(), "source"
            ] = "Cactus API (cirpy)"
            logger.success(
                f"Found SMILES for {smiles_mapping_cirpy.SMILES.dropna().nunique()} CAS numbers using Cactus API with cirpy."
            )
            lookup_cirpy = smiles_mapping_cirpy.set_index("cas")
            df["SMILES"] = df["SMILES"].fillna(df["cas"].map(lookup_cirpy["SMILES"]))
            df["source"] = df["source"].fillna(df["cas"].map(lookup_cirpy["source"]))
        else:
            logger.info(f"Fetching {len(unique_cas)} SMILES from Cactus API...")
            smiles_mapping_cactus = fetch_smiles_from_cas_cactus_parallel(
                unique_cas, debug=args.debug
            )
            smiles_mapping_cactus = pd.DataFrame(
                smiles_mapping_cactus, columns=["cas", "SMILES", "status_code"]
            )
            smiles_mapping_cactus.loc[
                smiles_mapping_cactus["SMILES"].notna(), "source"
            ] = "Cactus API"
            logger.success(
                f"Found SMILES for {smiles_mapping_cactus.SMILES.dropna().nunique()} CAS numbers using Cactus API."
            )
            lookup_cactus = smiles_mapping_cactus.set_index("cas")
            df["SMILES"] = df["SMILES"].fillna(df["cas"].map(lookup_cactus["SMILES"]))
            df["source"] = df["source"].fillna(df["cas"].map(lookup_cactus["source"]))
            df["status_code"] = df["cas"].map(lookup_cactus["status_code"])

    # Step 10: Notify user how many CAS numbers still have no SMILES after all attempts
    unique_cas = df[df.cas.notna() & df.SMILES.isna()]["cas"].unique()
    logger.warning(
        f"Number of unique CAS numbers with no SMILES after all attempts: {len(unique_cas)}/{df.cas.nunique()}"
    )

    # Step 11: Save final output — columns: cas, SMILES, CID, source, status_code
    if not args.debug:
        df = df[["cas", "SMILES", "CID", "source", "status_code"]]

        # Merge with old cache if it exists to accumulate results across runs
        if old_cache_df is not None:
            logger.info(
                "Merging new results with old cache to preserve previously fetched SMILES..."
            )
            # Union: keep new results, but also keep old results for CAS not in current run
            merged = pd.concat([df, old_cache_df], ignore_index=True)
            # Drop duplicates, keeping first occurrence (new results take precedence)
            merged = merged.drop_duplicates(subset=["cas"], keep="first")
            df = merged
            logger.info(f"Merged cache now contains {len(df)} unique CAS entries.")

        # Set dtypes
        df["cas"] = df["cas"].astype("string")
        df["SMILES"] = df["SMILES"].astype("string")
        df["CID"] = pd.to_numeric(df["CID"], errors="coerce").astype("Int64")
        df["source"] = df["source"].astype("string")
        df["status_code"] = pd.to_numeric(df["status_code"], errors="coerce").astype(
            "Int64"
        )

        df.to_csv(args.out, index=False)
        logger.success(f"Final output with all SMILES sources saved to {args.out}.")
        os.makedirs(os.path.dirname(os.path.abspath(args.smiles_cache)), exist_ok=True)
        df.to_csv(args.smiles_cache, index=False)
        logger.success(
            f"SMILES cache updated at {args.smiles_cache} ({len(df)} entries) to avoid redundant lookups in future runs."
        )

        if args.database_out:
            # Save to duckdb database as "cas_to_smiles"
            con = duckdb.connect(args.database_out)
            con.execute("CREATE OR REPLACE TABLE cas_to_smiles AS SELECT * FROM df")
            con.close()

            logger.success(
                "Saved cas lookup results to duckdb database under table name 'cas_to_smiles'."
            )


if __name__ == "__main__":
    main()
