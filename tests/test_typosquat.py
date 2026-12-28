"""Testovi pravila za typosquatting. Bez mreže i baze; većina testova koristi lažni scoring,
a na kraju su testovi s pravom funkcijom similarity_score na stvarnom popisu popularnih paketa."""
import json

import pytest

from harvester import typosquat
from harvester.scoring import RULES
from harvester.typosquat import (
    DATA_PATH, MIN_SCORE, Popular, PopularListMissing, check_package, default_popular, load_popular, max_distance,
)


@pytest.fixture
def lazni_score(monkeypatch):
    """similarity_score koji uvijek vraća 100, da se testira samo biranje kandidata."""
    monkeypatch.setattr(typosquat, "similarity_score", lambda c, p, r: 100)


def pravila(findings):
    return {(f.similar_to, f.rule) for f in findings}


# --- prag po duljini ---

@pytest.mark.parametrize("duljina, prag", [(1, 0), (4, 0), (5, 1), (8, 1), (9, 2), (30, 2)])
def test_prag_udaljenosti_raste_s_duljinom(duljina, prag):
    assert max_distance(duljina) == prag


# --- edit_distance ---

@pytest.mark.parametrize("ime", ["reqeusts", "requets", "reqeuests", "requestz"])
def test_edit_distance_nalazi_tipfelere(lazni_score, ime):
    popular = Popular.from_names(["requests"])
    assert pravila(check_package(ime, popular)) == {("requests", "edit_distance")}


def test_edit_distance_granica_za_8_znakova(lazni_score):
    popular = Popular.from_names(["requests"])
    assert pravila(check_package("requests1", popular)) == {("requests", "edit_distance")}  # d=1
    assert check_package("rqeuets", popular) == []  # d=2, a kraće ime ima 7 znakova: prag 1


def test_edit_distance_granica_za_9_znakova(lazni_score):
    popular = Popular.from_names(["beautiful"])
    assert pravila(check_package("beatuiful", popular)) == {("beautiful", "edit_distance")}  # d=1
    assert pravila(check_package("beatuifull", popular)) == {("beautiful", "edit_distance")}  # d=2, oba imena >= 9
    assert check_package("beatuifulll", popular) == []  # d=3
    assert check_package("beatuifl", popular) == []  # d=2, ali kraće ime ima 8 znakova: prag 1


def test_kratka_imena_ne_koriste_edit_distance(lazni_score):
    popular = Popular.from_names(["abcd", "six", "pip"])
    assert check_package("abce", popular) == []
    assert check_package("sux", popular) == []
    assert check_package("pap", popular) == []


def test_minimalna_duljina_od_5_znakova_radi(lazni_score):
    popular = Popular.from_names(["abcde"])
    assert pravila(check_package("abcdf", popular)) == {("abcde", "edit_distance")}
    assert check_package("abcxx", popular) == []


# --- popularni paket nije sumnjiv ---

@pytest.mark.parametrize("ime", ["requests", "Requests", "REQUESTS", "typing_extensions", "Typing.Extensions"])
def test_popularni_paket_nije_sumnjiv(lazni_score, ime):
    popular = Popular.from_names(["requests", "typing-extensions"])
    assert check_package(ime, popular) == []


def test_popularni_paket_blizu_drugog_popularnog_nije_sumnjiv(lazni_score):
    popular = Popular.from_names(["requests", "requestz", "python-requests"])
    assert check_package("requestz", popular) == []
    assert check_package("python-requests", popular) == []  # i sam je na popisu, iako je requests + prefiks


# --- lookalike ---

def test_lookalike_nula_umjesto_o(lazni_score):
    popular = Popular.from_names(["google-auth"])
    assert ("google-auth", "lookalike") in pravila(check_package("g00gle-auth", popular))


def test_lookalike_veliko_I_umjesto_l(lazni_score):
    popular = Popular.from_names(["jellyfish"])
    assert ("jellyfish", "lookalike") in pravila(check_package("jeIlyfish", popular))


@pytest.mark.parametrize("ime, popularni", [
    ("jel1yfish", "jellyfish"), ("jeilyfish", "jellyfish"),
    ("rnodernizr", "modernizr"), ("vvebsockets", "websockets"),
])
def test_lookalike_ostale_zamjene(lazni_score, ime, popularni):
    assert (popularni, "lookalike") in pravila(check_package(ime, Popular.from_names([popularni])))


def test_lookalike_bez_slicnih_znakova_nema_nalaza(lazni_score):
    popular = Popular.from_names(["jellyfish"])
    assert check_package("elephant-seal", popular) == []


# --- affix, oba smjera ---

@pytest.mark.parametrize("ime", ["python-requests", "py-requests", "requests-dev", "requests-python",
                                 "requests-py", "requests-lib", "requests-official", "Requests_Dev"])
def test_affix_dodani_prefiks_ili_sufiks(lazni_score, ime):
    assert pravila(check_package(ime, Popular.from_names(["requests"]))) == {("requests", "affix")}


def test_affix_kandidatu_nedostaje_prefiks(lazni_score):
    popular = Popular.from_names(["python-dateutil"])
    assert pravila(check_package("dateutil", popular)) == {("python-dateutil", "affix")}


def test_affix_kandidatu_nedostaje_sufiks(lazni_score):
    popular = Popular.from_names(["mylibrary-dev"])
    assert pravila(check_package("mylibrary", popular)) == {("mylibrary-dev", "affix")}


def test_affix_izvan_zatvorenog_popisa_nije_nalaz(lazni_score):
    popular = Popular.from_names(["requests", "flask"])
    assert check_package("requests-toolbelt", popular) == []
    assert check_package("flask-cors", popular) == []
    assert check_package("super-requests", popular) == []


def test_affix_ne_primjenjuje_se_na_kratka_osnovna_imena(lazni_score):
    popular = Popular.from_names(["six"])
    assert check_package("six-dev", popular) == []
    assert check_package("python-six", popular) == []
    popular = Popular.from_names(["python-six"])
    assert check_package("six", popular) == []  # obrnuti smjer, osnova prekratka


def test_affix_kandidat_na_popisu_nema_nalaza_u_oba_smjera(lazni_score):
    popular = Popular.from_names(["python-dateutil", "dateutil"])
    assert check_package("dateutil", popular) == []
    assert check_package("python-dateutil", popular) == []


# --- MIN_SCORE i ograničenje broja nalaza ---

def test_min_score_je_50():
    assert MIN_SCORE == 50


@pytest.mark.parametrize("ocjena, ocekivano", [(49, 0), (50, 1), (51, 1)])
def test_nalaz_se_zapisuje_tek_od_min_score(monkeypatch, ocjena, ocekivano):
    monkeypatch.setattr(typosquat, "similarity_score", lambda c, p, r: ocjena)
    assert len(check_package("reqeusts", Popular.from_names(["requests"]))) == ocekivano


def test_najvise_tri_nalaza_najbolji_prvi(monkeypatch):
    popular = Popular.from_names(["abcdefg1", "abcdefg2", "abcdefg3", "abcdefg4", "abcdefg5"])
    ocjene = {"abcdefg1": 60, "abcdefg2": 90, "abcdefg3": 70, "abcdefg4": 80, "abcdefg5": 55}
    monkeypatch.setattr(typosquat, "similarity_score", lambda c, p, r: ocjene[p])
    nalazi = check_package("abcdefgx", popular)
    assert [f.similar_to for f in nalazi] == ["abcdefg2", "abcdefg4", "abcdefg3"]
    assert [f.score for f in nalazi] == [90, 80, 70]


def test_isti_paket_s_dva_pravila_daje_dva_nalaza(monkeypatch):
    # "goog1e" je udaljen 1 od "google" (edit distance) i ima isti kostur (lookalike)
    monkeypatch.setattr(typosquat, "similarity_score", lambda c, p, r: 80)
    nalazi = check_package("goog1e", Popular.from_names(["google"]))
    assert {f.rule for f in nalazi} == {"edit_distance", "lookalike"}


def test_nalaz_ima_sva_polja(lazni_score):
    (f,) = check_package("Reqeusts", Popular.from_names(["requests"]))
    assert (f.package, f.similar_to, f.rule, f.score) == ("reqeusts", "requests", "edit_distance", 100)
    assert "requests" in f.explanation


def test_scoring_dobiva_normalizirana_imena_i_pravilo(monkeypatch):
    pozivi = []
    monkeypatch.setattr(typosquat, "similarity_score", lambda c, p, r: pozivi.append((c, p, r)) or 100)
    check_package("Reqeusts", Popular.from_names(["requests"]))
    assert pozivi == [("reqeusts", "requests", "edit_distance")]


def test_redoslijed_nalaza_je_deterministicki(lazni_score):
    popular = Popular.from_names(["abcdefg1", "abcdefg2", "abcdefg3", "abcdefg4"])
    prvi = check_package("abcdefgx", popular)
    assert prvi == check_package("abcdefgx", popular)
    assert [f.similar_to for f in prvi] == ["abcdefg1", "abcdefg2", "abcdefg3"]  # isti score -> po imenu


# --- dopuna A: grupiranje po duljini ---

def test_ime_od_1000_znakova_ne_usporeduje_se_ni_s_jednim(monkeypatch, testni_popis):
    pozivi = []
    monkeypatch.setattr(typosquat, "damerau_levenshtein", lambda a, b: pozivi.append((a, b)) or 99)
    assert check_package("a" * 1000, testni_popis) == []
    assert pozivi == []


def test_usporeduju_se_samo_imena_unutar_praga_duljine(monkeypatch):
    pozivi = []
    monkeypatch.setattr(typosquat, "damerau_levenshtein", lambda a, b: pozivi.append(b) or 99)
    popular = Popular.from_names(["x" * 3, "y" * 7, "z" * 9, "w" * 10, "v" * 11, "u" * 12, "t" * 30])
    check_package("a" * 10, popular)  # kandidat od 10 znakova, prag 2
    assert sorted(pozivi, key=len) == ["z" * 9, "w" * 10, "v" * 11, "u" * 12]


def test_prag_za_kratko_ime_odreduje_se_po_kracem_od_dva_imena(monkeypatch):
    pozivi = []
    monkeypatch.setattr(typosquat, "damerau_levenshtein", lambda a, b: pozivi.append(b) or 99)
    popular = Popular.from_names(["a" * 4, "b" * 5, "c" * 6, "d" * 7, "e" * 8])
    check_package("z" * 6, popular)  # kandidat od 6 znakova: prag 1 -> duljine 5, 6, 7 (4 ima prag 0)
    assert sorted(pozivi) == ["b" * 5, "c" * 6, "d" * 7]


def test_preskakanje_duljina_ne_gubi_nalaze(lazni_score):
    # bez preskakanja bi rezultat bio isti: razlika u duljini je donja granica udaljenosti
    popular = Popular.from_names(["requests", "reqests-extra-long-name"])
    assert pravila(check_package("reqeusts", popular)) == {("requests", "edit_distance")}


# --- nevaljani ulazi ---

@pytest.mark.parametrize("ime", ["", "-", "_.-", "abc def", "requеsts", None, 5])
def test_nevaljano_ime_baca_value_error(lazni_score, ime):
    with pytest.raises(ValueError):
        check_package(ime, Popular.from_names(["requests"]))


def test_prazan_popis_ne_daje_nalaze(lazni_score):
    assert check_package("reqeusts", Popular.from_names([])) == []


# --- Popular i učitavanje ---

def test_popular_from_names_gradi_indekse():
    p = Popular.from_names(["requests", "requests", "python-dateutil", "google"])
    assert p.names == {"requests", "python-dateutil", "google"}
    assert p.by_length[8] == ("requests",)
    assert p.by_stripped["dateutil"] == (("python-dateutil", "prefiks 'python-'"),)
    assert p.by_skeleton[typosquat.fold_confusables("google")] == ("google",)


# --- učitavanje popisa iz datoteke (datoteka nije u repozitoriju) ---

def test_load_popular_cita_datoteku(tmp_path):
    datoteka = tmp_path / "popis.json"
    datoteka.write_text(json.dumps({"packages": ["alfa", "beta-gama"]}), encoding="utf-8")
    assert load_popular(datoteka).names == {"alfa", "beta-gama"}


def test_load_popular_bez_datoteke_baca_gresku_s_uputom(tmp_path):
    with pytest.raises(PopularListMissing) as e:
        load_popular(tmp_path / "nema.json")
    assert "python -m scripts.update_top_packages" in str(e.value)
    assert isinstance(e.value, FileNotFoundError)


def test_default_popular_bez_datoteke_baca_gresku_s_uputom(monkeypatch, tmp_path):
    monkeypatch.setattr(typosquat, "DATA_PATH", tmp_path / "nema.json")
    with pytest.raises(PopularListMissing, match="scripts.update_top_packages"):
        default_popular()


def test_default_popular_ne_pamti_gresku(monkeypatch, tmp_path):
    datoteka = tmp_path / "popis.json"
    monkeypatch.setattr(typosquat, "DATA_PATH", datoteka)
    with pytest.raises(PopularListMissing):
        default_popular()
    datoteka.write_text(json.dumps({"packages": ["alfa"]}), encoding="utf-8")
    assert default_popular().names == {"alfa"}  # nakon preuzimanja popisa isti proces radi dalje


@pytest.mark.skipif(not DATA_PATH.is_file(), reason="popis nije preuzet (python -m scripts.update_top_packages)")
def test_preuzeti_popis_ako_postoji_je_ispravan():
    imena = default_popular().names
    assert len(imena) == 5000
    assert all(i == i.lower() for i in imena)


# --- prava funkcija similarity_score na maloj testnoj listi ---

@pytest.mark.parametrize("ime, popularni, pravilo", [
    ("reqeusts", "requests", "edit_distance"),
    ("g00gle-auth", "google-auth", "lookalike"),
    ("requests-dev", "requests", "affix"),
    ("dateutil", "python-dateutil", "affix"),
])
def test_pravi_scoring_pronalazi_poznate_typosquatove(testni_popis, ime, popularni, pravilo):
    nalazi = check_package(ime, testni_popis)
    assert (popularni, pravilo) in pravila(nalazi), nalazi
    assert all(MIN_SCORE <= f.score <= 100 and f.rule in RULES for f in nalazi)


@pytest.mark.parametrize("ime", ["requests", "Requests", "numpy", "flask-cors", "pytest-cov", "my-very-own-unrelated-project-name", "zqxjkvw"])
def test_pravi_scoring_ne_oznacava_cista_imena(testni_popis, ime):
    assert check_package(ime, testni_popis) == []
