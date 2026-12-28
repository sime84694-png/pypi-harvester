"""Testovi pomoćnih funkcija za usporedbu imena i lokalne kopije popisa popularnih paketa (bez mreže)."""
import json
from pathlib import Path

import pytest

from harvester.similarity import damerau_levenshtein, fold_confusables, normalize_name
from scripts.update_top_packages import build_dataset

DATA = Path(__file__).resolve().parent.parent / "harvester" / "data" / "top-pypi-packages.json"


# --- normalize_name (PEP 503) ---

@pytest.mark.parametrize("ulaz, izlaz", [
    ("requests", "requests"),
    ("Requests", "requests"),
    ("Typing_Extensions", "typing-extensions"),
    ("zope.interface", "zope-interface"),
    ("a--b", "a-b"),
    ("a_.-b", "a-b"),
    ("Foo__Bar.Baz", "foo-bar-baz"),
    ("a", "a"),
    ("7", "7"),
    ("jeIlyfish", "jeilyfish"),
])
def test_normalize_name_prema_pep_503(ulaz, izlaz):
    assert normalize_name(ulaz) == izlaz


@pytest.mark.parametrize("ime", [
    "", " ", "-", "_.-", "-abc", "abc-", ".abc", "abc_", "ab cd", "abc\n", " abc",
    "requеsts",  # ćirilično 'е'
    "naïve", "日本語", "a/b", "a@b",
])
def test_normalize_name_odbija_nevaljana_imena(ime):
    with pytest.raises(ValueError):
        normalize_name(ime)


@pytest.mark.parametrize("ime", [None, 5, b"abc", ["abc"]])
def test_normalize_name_odbija_ne_stringove(ime):
    with pytest.raises(ValueError):
        normalize_name(ime)


def test_normalize_name_je_idempotentna():
    for ime in ["Foo_Bar.Baz", "a--b", "Requests"]:
        assert normalize_name(normalize_name(ime)) == normalize_name(ime)


# --- fold_confusables ---

def test_fold_nula_je_o():
    assert fold_confusables("g00gle-auth") == fold_confusables("google-auth")


def test_fold_jedan_i_l_i_veliko_I_su_isti_znak():
    # normalizacija pretvara veliko I u i, a i, 1 i l svode se na isti znak
    assert fold_confusables(normalize_name("jeIlyfish")) == fold_confusables("jellyfish")
    assert fold_confusables("jel1yfish") == fold_confusables("jellyfish")
    assert fold_confusables("jeilyfish") == fold_confusables("jellyfish")


def test_fold_rn_je_m_i_vv_je_w():
    assert fold_confusables("modernizr") == fold_confusables("rnodernizr")
    assert fold_confusables("websockets") == fold_confusables("vvebsockets")
    assert fold_confusables("rn") == "m"
    assert fold_confusables("vv") == "w"


def test_fold_ne_dira_ostale_znakove():
    assert fold_confusables("requests-2") == "requests-2"
    assert fold_confusables("") == ""


def test_fold_razlicita_imena_ostaju_razlicita():
    assert fold_confusables("requests") != fold_confusables("flask")


def test_fold_je_idempotentan():
    for ime in ["g00gle", "rnodernizr", "jeIlyfish", "vvebsockets", "l1i0"]:
        assert fold_confusables(fold_confusables(ime)) == fold_confusables(ime)


# --- damerau_levenshtein ---

@pytest.mark.parametrize("a, b, d", [
    ("requests", "requests", 0),
    ("reqeusts", "requests", 1),    # susjedna zamjena
    ("requets", "requests", 1),     # brisanje
    ("reqeuests", "requests", 1),   # umetanje
    ("requestz", "requests", 1),    # zamjena
    ("ca", "abc", 2),               # prava Damerau-Levenshtein, OSA bi dala 3
    ("", "abc", 3),
    ("abc", "", 3),
    ("", "", 0),
    ("kitten", "sitting", 3),
    ("ab", "ba", 1),
    ("abcdef", "badcfe", 3),
])
def test_damerau_levenshtein_poznate_vrijednosti(a, b, d):
    assert damerau_levenshtein(a, b) == d


@pytest.mark.parametrize("a, b", [("reqeusts", "requests"), ("ca", "abc"), ("", "x"), ("flask", "falsk")])
def test_damerau_levenshtein_je_simetrican(a, b):
    assert damerau_levenshtein(a, b) == damerau_levenshtein(b, a)


def test_damerau_levenshtein_duga_imena_su_brza_i_tocna():
    a, b = "a" * 1000, "a" * 999 + "b"
    assert damerau_levenshtein(a, b) == 1


# --- lokalna kopija popisa popularnih ---

def test_popis_popularnih_ima_5000_normaliziranih_jedinstvenih_imena():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    imena = data["packages"]
    assert data["count"] == len(imena) == 5000
    assert len(set(imena)) == 5000
    assert all(normalize_name(i) == i for i in imena)
    assert {"requests", "numpy", "typing-extensions"} <= set(imena)
    assert data["source_url"].startswith("https://")
    assert data["last_update"]


# --- build_dataset ---

def _izvor(*parovi):
    return json.dumps({
        "last_update": "2026-01-01 00:00:00",
        "rows": [{"project": p, "download_count": n} for p, n in parovi],
    })


def test_build_dataset_sortira_normalizira_i_ogranicava():
    raw = _izvor(("Tri_Tri", 1), ("prvi", 30), ("drugi.Dva", 20))
    ds = build_dataset(raw, limit=2)
    assert ds["packages"] == ["prvi", "drugi-dva"]
    assert ds["count"] == 2
    assert ds["last_update"] == "2026-01-01 00:00:00"


def test_build_dataset_izbacuje_duplikate_nakon_normalizacije():
    raw = _izvor(("Foo_Bar", 10), ("foo-bar", 9), ("baz", 8))
    assert build_dataset(raw)["packages"] == ["foo-bar", "baz"]
