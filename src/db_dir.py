"""Where the local databases and API caches live."""

import os
from pathlib import Path

from dotenv import find_dotenv, load_dotenv

REPO_DB_DIR = Path(__file__).resolve().parents[1] / "databases_and_cache"


def default_db_dir() -> Path:
    """CAS_SMILES_STORAGE (environment or .env), else databases_and_cache/ next to the code.

    The fallback is only useful in a source checkout, not in an installed package.
    """
    load_dotenv(find_dotenv(usecwd=True))
    return Path(os.getenv("CAS_SMILES_STORAGE") or REPO_DB_DIR)
