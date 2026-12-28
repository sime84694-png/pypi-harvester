"""Zajednički fixturi. Testovi ne koriste pravi popis popularnih paketa (nije u repozitoriju):
imena ispod su ručno sastavljena mala testna lista dobro poznatih paketa."""
import pytest

from harvester import typosquat
from harvester.typosquat import Popular

TESTNA_IMENA = [
    "requests", "numpy", "pandas", "flask", "flask-cors", "django", "pytest", "pytest-cov",
    "google-auth", "python-dateutil", "jellyfish", "typing-extensions", "urllib3", "boto3",
    "six", "pip", "setuptools", "websockets", "beautifulsoup4", "pyyaml",
]


@pytest.fixture
def testni_popis() -> Popular:
    return Popular.from_names(TESTNA_IMENA)


@pytest.fixture(autouse=True)
def prazan_kes_popisa():
    """default_popular() pamti rezultat; ne smije curiti iz jednog testa u drugi."""
    typosquat.default_popular.cache_clear()
    yield
    typosquat.default_popular.cache_clear()
