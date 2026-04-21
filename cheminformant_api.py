import requests
import pandas as pd
import argparse
import ChemInformant as ci
from loguru import logger
from typing import Union

# ci.setup_cache(expire_after="30d")  # Cache results for 30 days


def identifiers_to_smiles_cheminformant(
    identifiers: Union[str, list], properties: list = ["canonical_smiles"]
) -> pd.DataFrame:
    identifiers = identifiers if isinstance(identifiers, list) else [identifiers]
    properties = properties
    results = ci.get_properties(identifiers, properties)
    results.rename(columns={"canonical_smiles": "SMILES"}, inplace=True)
    return results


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

    results = identifiers_to_smiles_cheminformant(
        identifiers=cas_numbers, properties=["canonical_smiles"]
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
    results = identifiers_to_smiles_cheminformant(
        identifiers=names, properties=["canonical_smiles"]
    )
    logger.info(results.head())


if __name__ == "__main__":
    test()
