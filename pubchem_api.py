import requests
import pandas as pd
import argparse
from tqdm import tqdm
from concurrent.futures import ThreadPoolExecutor, as_completed
import time
import random
import pubchempy as pcp
from loguru import logger
from utils.setup_logger import setup_logger

# Create a session for better performance
session = requests.Session()


def cas_to_smiles_pubchem(cas, debug=False):
    compounds = pcp.get_compounds(cas, "name", listkey_count=2)
    if not compounds:
        return cas, None, None
    comp = compounds[0]
    return cas, comp.smiles, comp.cid


def chem_name_to_smiles_pubchem(name, debug=False):
    compounds = pcp.get_compounds(name, "name", listkey_count=2)
    if not compounds:
        return name, None, None
    comp = compounds[0]
    return name, comp.smiles, comp.cid


def fetch_smiles_from_cas_pubchem_parallel(
    cas_list, debug=False, max_workers=4
) -> list:
    """Fetch SMILES in parallel using ThreadPoolExecutor."""
    results = []
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_cas = {
            executor.submit(cas_to_smiles_pubchem, cas, debug): cas for cas in cas_list
        }
        for future in tqdm(
            as_completed(future_to_cas), total=len(cas_list), desc="Fetching SMILES"
        ):
            cas, smiles, cid = future.result()
            results.append((cas, smiles, cid))
    return results


def fetch_smiles_from_name_pubchem_parallel(name_list, debug=False, max_workers=4):
    """Fetch SMILES in parallel using ThreadPoolExecutor."""
    results = []
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_name = {
            executor.submit(chem_name_to_smiles_pubchem, name, debug): name
            for name in name_list
        }
        for future in tqdm(
            as_completed(future_to_name), total=len(name_list), desc="Fetching SMILES"
        ):
            name, smiles, cid = future.result()
            results.append((name, smiles, cid))
    return results


def test():
    cas_numbers = [
        "50-00-0",  # Formaldehyde
        "67-64-1",  # Acetone
        "71-43-2",  # Benzene
        "64-17-5",  # Ethanol
        "7732-18-5",  # Water
    ]

    names = [
        "Formaldehyde",
        "Acetone",
        "Benzene",
        "Ethanol",
        "Water",
    ]

    smiles = [cas_to_smiles_pubchem(cas) for cas in cas_numbers]

    print("\nResults from CAS numbers:")
    df = pd.DataFrame()
    df["cas"] = cas_numbers
    df["SMILES"] = [smiles for _, smiles, _ in smiles]
    df["CID"] = [cid for _, _, cid in smiles]

    logger.info("\nResults from CAS numbers:")
    logger.info(df.head())

    logger.info("\nResults from chemical names:")
    smiles_names = [chem_name_to_smiles_pubchem(name) for name in names]
    df_names = pd.DataFrame()
    df_names["Name"] = names
    df_names["SMILES"] = [smiles for _, smiles, _ in smiles_names]
    df_names["CID"] = [cid for _, _, cid in smiles_names]

    logger.info("\nResults from chemical names:")
    logger.info(df_names.head())


def main():
    setup_logger()

    parser = argparse.ArgumentParser(description="Process and pickle a file.")
    parser.add_argument("--file", required=True, help="Input file path")
    parser.add_argument("--out", required=True, help="Output file path")
    parser.add_argument(
        "--debug", required=False, default=False, help="debug less data"
    )

    args = parser.parse_args()

    if (args.debug == "TRUE") or (args.debug == "True") or (args.debug == "true"):
        debug = True
    else:
        debug = False

    # Read the input file
    if args.file.endswith(".zip"):
        df = pd.read_csv(args.file, compression="zip", low_memory=False)
    else:
        df = pd.read_csv(args.file, low_memory=False)

    if debug:
        df = df.head(100)

    unique_cas = df[~df.cas.isna() & df.SMILES_PC.isna()]["cas"].unique()

    logger.info(
        f"Number of unique CAS numbers with no SMILES: {len(unique_cas)}/{df.cas.nunique()}"
    )

    logger.info(f"Fetching {len(unique_cas)} SMILES from PubChem...")
    smiles_mapping_pm = fetch_smiles_from_cas_pubchem_parallel(unique_cas, debug=debug)
    # Convert to DataFrame
    smiles_df_pm = pd.DataFrame(
        smiles_mapping_pm, columns=["cas", "SMILES_PC2", "CID_PC2"]
    )
    logger.info(
        f"Found SMILES for {len(smiles_df_pm.SMILES_PC2.dropna().nunique())} CAS numbers."
    )
    df = df.merge(smiles_df_pm, on="cas", how="left")

    logger.info(
        f"Failed to find SMILES for {len(unique_cas) - smiles_df_pm.SMILES_PC2.dropna().nunique()} CAS numbers."
    )
    unique_cas = df[~df.cas.isna() & df.SMILES_PC.isna() & df.SMILES_PC2.isna()][
        "cas"
    ].unique()
    logger.info(
        f"Number of unique CAS numbers remaining with no SMILES: {len(unique_cas)}/{df.cas.nunique()}"
    )
    logger.info(
        f"Attemping to fetch SMILES for remaining {len(unique_cas)} CAS numbers using chemical names..."
    )
    chem_names = df[df.cas.isin(unique_cas) & ~df.Chemical_Name.isna()][
        "Chemical_Name"
    ].unique()
    smiles_mapping_names = fetch_smiles_from_name_pubchem_parallel(
        chem_names, debug=debug
    )
    smiles_df_names = pd.DataFrame(
        smiles_mapping_names, columns=["Chemical_Name", "SMILES_PC2", "CID_PC2"]
    )
    logger.info(
        f"Found an additional {len(smiles_df_names.SMILES_PC2.dropna().nunique())} SMILES using chemical names."
    )
    df = df.merge(smiles_df_names, on="Chemical_Name", how="left")

    logger.info(
        f"Failed to find SMILES for {len(chem_names) - smiles_df_names.SMILES_PC2.dropna().nunique()} chemical names."
    )

    if debug:
        logger.info(df.head())

    # Save the output file
    if args.out.endswith(".zip"):
        df.to_csv(args.out, compression="zip", index=False)
    else:
        df.to_csv(args.out, index=False)

    size_mb = df.memory_usage(deep=True).sum() / (1024 * 1024)
    logger.info(f"Output saved to {args.out} ({size_mb:.2f} MB)")


if __name__ == "__main__":
    main()
