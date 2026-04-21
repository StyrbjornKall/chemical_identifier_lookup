import cirpy
import pandas as pd
from loguru import logger
from typing import Union
import time
from tqdm import tqdm


def identifiers_to_smiles_cirpy(
    identifiers: Union[str, list], resolvers: list[str] = ["cas_number"]
) -> pd.DataFrame:
    if isinstance(identifiers, str):
        identifiers = [identifiers]
    elif not isinstance(identifiers, list):
        identifiers = list(identifiers)
    rows = []
    errors = []

    for idx, identifier in enumerate(tqdm(
        identifiers, desc="Resolving identifiers to SMILES with cirpy"
    ), 1):
        if pd.isna(identifier):
            rows.append({"input_identifier": None, "SMILES": None})
            continue

        identifier_str = str(identifier).strip()
        try:
            time.sleep(0.1)  # To avoid overwhelming the cirpy service
            smiles = cirpy.resolve(identifier_str, "smiles", resolvers=resolvers)
        except Exception as exc:
            logger.warning(f"cirpy lookup failed for {identifier_str}: {exc}")
            smiles = None
            errors.append((identifier_str, str(exc)))

        if isinstance(smiles, list):
            smiles = smiles[0] if smiles else None

        rows.append({"input_identifier": identifier_str, "SMILES": smiles})
        
        if idx % 100 == 0:
            successful = sum(1 for row in rows if row["SMILES"] is not None)
            logger.info(f"Processed {idx} identifiers: {successful} successful SMILES retrievals")
            if errors:
                logger.warning(f"Number of errors: {len(errors)}. Last error encountered: {errors[-1]}")

    return pd.DataFrame(rows)


def test():
    cas_numbers = [
        "50-00-0",  # Formaldehyde
        "67-64-1",  # Acetone
        "71-43-2",  # Benzene
        "64-17-5",  # Ethanol
        "7732-18-5",  # Water
        "100469-15-6",  # Non-existent CAS for testing
        "fdjvofjdov",  # Invalid CAS for testing
    ]

    results = identifiers_to_smiles_cirpy(
        identifiers=cas_numbers, resolvers=["cas_number"]
    )

    print("\nResults from CAS numbers:")
    logger.info(results.head())

    names = [
        "Formaldehyde",
        "Acetone",
        "Benzene",
        "Ethanol",
        "Water",
        "NonExistentChemical",  # Non-existent name for testing
        "asldkfjalsdf",  # Invalid name for testing
    ]

    logger.info("\nResults from chemical names:")
    results = identifiers_to_smiles_cirpy(identifiers=names, resolvers=["name"])
    logger.info(results.head())


if __name__ == "__main__":
    test()
