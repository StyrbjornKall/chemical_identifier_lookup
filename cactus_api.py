import requests
import pandas as pd
import argparse
from tqdm import tqdm
from concurrent.futures import ThreadPoolExecutor, as_completed
import time
import random

# Create a session for better performance
session = requests.Session()


def cas_to_smiles_cactus(cas, debug=False):
    """Fetch SMILES from Cactus API with error handling."""
    url = f"https://cactus.nci.nih.gov/chemical/structure/{cas}/smiles"
    time.sleep(random.uniform(1, 2))  # Sleep to avoid hitting rate limits

    try:
        response = session.get(url, timeout=5)
        response.raise_for_status()
        smiles = response.text.strip()
        smiles = smiles if smiles else None
    except requests.exceptions.RequestException as e:
        if debug:
            print(f"[Cactus] Error fetching cas {cas}: {e}")
        smiles = None
    return cas, smiles, response.status_code


def cas_to_cactusid(cas, debug=False):
    """Fetch Cactus ID from Cactus API with error handling."""
    url = f"https://cactus.nci.nih.gov/chemical/structure/{cas}/hashisy"
    time.sleep(random.uniform(1, 2))  # Sleep to avoid hitting rate limits

    try:
        response = session.get(url, timeout=5)
        response.raise_for_status()
        cactus_id = response.text.strip()
        cactus_id = cactus_id if cactus_id else None
    except requests.exceptions.RequestException as e:
        if debug:
            print(f"[Cactus] Error fetching cas {cas}: {e}")
        cactus_id = None
    return cas, cactus_id, response.status_code


def fetch_smiles_from_cas_cactus_parallel(cas_list, debug=False, max_workers=1):
    """Fetch SMILES in parallel using ThreadPoolExecutor."""
    results = []
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_cas = {
            executor.submit(cas_to_smiles_cactus, cas, debug): cas for cas in cas_list
        }
        for future in tqdm(
            as_completed(future_to_cas), total=len(cas_list), desc="Fetching SMILES"
        ):
            cas, smiles, status = future.result()
            results.append((cas, smiles, status))
    return results


def fetch_cactusid_from_cas_parallel(cas_list, debug=False, max_workers=1):
    """Fetch Cactus IDs in parallel using ThreadPoolExecutor."""
    results = []
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_cas = {
            executor.submit(cas_to_cactusid, cas, debug): cas for cas in cas_list
        }
        for future in tqdm(
            as_completed(future_to_cas), total=len(cas_list), desc="Fetching Cactus IDs"
        ):
            cas, cactus_id, status = future.result()
            results.append((cas, cactus_id, status))
    return results


def test():
    test_cas = "50-00-0"  # Formaldehyde
    print(cas_to_smiles_cactus(test_cas, debug=True))
    print(cas_to_cactusid(test_cas, debug=True))


if __name__ == "__main__":
    test()
