"""Testovi detektora bez RabbitMQ-a i PostgreSQL-a: lažni poslužitelj baze koji drži tablice u memoriji,
poštuje UNIQUE/ON CONFLICT DO NOTHING i vraća stanje natrag kad transakcija pukne."""
import contextlib
import copy
import json
from types import SimpleNamespace

import psycopg
import pytest

from harvester import detector, typosquat
from harvester.db import ReconnectingDb
from harvester.typosquat import Popular

POPULAR = Popular.from_names(["requests", "google-auth"])


class LazniPoslužitelj:
    """Zajedničko stanje baze za sve veze, uz mogućnost ubacivanja grešaka u zadane pozive execute()."""

    def __init__(self, greske=None, greske_pri_spajanju=0):
        self.checks = {}      # package -> True
        self.findings = {}    # (package, similar_to, rule) -> (score, explanation)
        self.greske = greske or {}   # redni broj poziva execute() -> iznimka
        self.greske_pri_spajanju = greske_pri_spajanju
        self.spajanja = 0
        self.execute_pozivi = 0
        self.sql = []
        self.commitovi = 0

    def connect(self):
        self.spajanja += 1
        if self.greske_pri_spajanju:
            self.greske_pri_spajanju -= 1
            raise psycopg.OperationalError("baza nije dostupna")
        return LaznaVeza(self)


class LaznaVeza:
    def __init__(self, server):
        self.server = server
        self.zatvorena = False

    def close(self):
        self.zatvorena = True

    @contextlib.contextmanager
    def transaction(self):
        s = self.server
        snimka = copy.deepcopy((s.checks, s.findings))
        try:
            yield
        except BaseException:
            s.checks, s.findings = snimka  # rollback
            raise
        s.commitovi += 1

    def execute(self, sql, params=()):
        s = self.server
        s.execute_pozivi += 1
        s.sql.append(sql)
        if s.execute_pozivi in s.greske:
            raise s.greske[s.execute_pozivi]
        if "typosquat_checks" in sql:
            assert "ON CONFLICT (package) DO NOTHING" in sql
            s.checks.setdefault(params[0], True)
        else:
            assert "typosquat_findings" in sql and "ON CONFLICT (package, similar_to, rule) DO NOTHING" in sql
            package, similar_to, rule, score, explanation = params
            s.findings.setdefault((package, similar_to, rule), (score, explanation))


def poruka(**polja):
    return json.dumps(polja).encode()


def obradi(server, tijelo, popular=POPULAR):
    return detector.process(ReconnectingDb(server.connect), tijelo, popular)


# --- upis nalaza ---

def test_sumnjiv_paket_se_sprema_s_nalazom_i_provjerom():
    s = LazniPoslužitelj()
    assert obradi(s, poruka(package="reqeusts")) is True
    assert list(s.checks) == ["reqeusts"]
    ((paket, slican, pravilo), (ocjena, objasnjenje)), = s.findings.items()
    assert (paket, slican, pravilo) == ("reqeusts", "requests", "edit_distance")
    assert 50 <= ocjena <= 100
    assert "requests" in objasnjenje


def test_provjera_i_nalazi_upisuju_se_u_istoj_transakciji():
    s = LazniPoslužitelj()
    obradi(s, poruka(package="reqeusts"))
    assert s.commitovi == 1
    assert s.execute_pozivi >= 2  # provjera + barem jedan nalaz, a transakcija je samo jedna


def test_cist_paket_dobiva_samo_zapis_provjere():
    s = LazniPoslužitelj()
    assert obradi(s, poruka(package="my-own-unrelated-project")) is True
    assert list(s.checks) == ["my-own-unrelated-project"]
    assert s.findings == {}


def test_popularni_paket_je_provjeren_ali_bez_nalaza():
    s = LazniPoslužitelj()
    assert obradi(s, poruka(package="Requests")) is True
    assert list(s.checks) == ["requests"] and s.findings == {}


def test_ime_se_normalizira_prije_upisa():
    s = LazniPoslužitelj()
    obradi(s, poruka(package="Reqeusts"))
    assert list(s.checks) == ["reqeusts"]
    assert all(k[0] == "reqeusts" for k in s.findings)


def test_ponovljena_poruka_ne_stvara_duplikate():
    s = LazniPoslužitelj()
    for _ in range(3):
        assert obradi(s, poruka(package="reqeusts")) is True
    assert list(s.checks) == ["reqeusts"]
    assert len(s.findings) == 1


def test_isti_paket_u_razlicitom_zapisu_je_ista_provjera():
    s = LazniPoslužitelj()
    obradi(s, poruka(package="Reqeusts"))
    obradi(s, poruka(package="reqeusts", link="https://pypi.org/project/reqeusts/", published="x"))
    assert list(s.checks) == ["reqeusts"] and len(s.findings) == 1


def test_vise_nalaza_za_jedan_paket():
    s = LazniPoslužitelj()
    obradi(s, poruka(package="g00gle-auth"))
    assert {k[2] for k in s.findings} >= {"lookalike"}
    assert all(k[:2] == ("g00gle-auth", "google-auth") for k in s.findings)


# --- obnova veze ---

def test_prekinuta_veza_se_jednom_obnovi_i_upis_se_ponovi():
    s = LazniPoslužitelj(greske={1: psycopg.OperationalError("server closed the connection unexpectedly")})
    assert obradi(s, poruka(package="reqeusts")) is True
    assert s.spajanja == 2
    assert list(s.checks) == ["reqeusts"] and len(s.findings) == 1


def test_interface_error_takodjer_obnavlja_vezu():
    s = LazniPoslužitelj(greske={1: psycopg.InterfaceError("connection already closed")})
    assert obradi(s, poruka(package="reqeusts")) is True
    assert s.spajanja == 2


def test_ako_ni_ponovljeni_upis_ne_uspije_poruka_ide_u_nack():
    s = LazniPoslužitelj(greske={1: psycopg.OperationalError("prekid"), 2: psycopg.OperationalError("opet prekid")})
    assert obradi(s, poruka(package="reqeusts")) is False
    assert s.spajanja == 2  # jedna početna veza + jedna obnova, ne više
    assert s.execute_pozivi == 2
    assert s.checks == {} and s.findings == {}


def test_neuspjelo_spajanje_se_ponovi_jednom():
    s = LazniPoslužitelj(greske_pri_spajanju=1)
    assert obradi(s, poruka(package="reqeusts")) is True
    assert s.spajanja == 2


def test_dva_neuspjela_spajanja_znace_nack():
    s = LazniPoslužitelj(greske_pri_spajanju=2)
    assert obradi(s, poruka(package="reqeusts")) is False
    assert s.spajanja == 2


def test_greska_koja_nije_prekid_veze_se_ne_ponavlja():
    s = LazniPoslužitelj(greske={1: psycopg.errors.DataError("loš podatak")})
    assert obradi(s, poruka(package="reqeusts")) is False
    assert s.spajanja == 1 and s.execute_pozivi == 1


def test_neuspjeh_usred_transakcije_ne_ostavlja_pola_zapisa():
    # prvi execute (provjera) uspije, drugi (nalaz) pukne ne-mrežnom greškom
    s = LazniPoslužitelj(greske={2: psycopg.errors.DataError("loš podatak")})
    assert obradi(s, poruka(package="reqeusts")) is False
    assert s.checks == {} and s.findings == {}


def test_veza_se_obnavlja_i_za_sljedecu_poruku():
    s = LazniPoslužitelj(greske={1: psycopg.OperationalError("prekid")})
    database = ReconnectingDb(s.connect)
    assert detector.process(database, poruka(package="reqeusts"), POPULAR) is True
    assert detector.process(database, poruka(package="g00gle-auth"), POPULAR) is True
    assert s.spajanja == 2  # druga poruka koristi već obnovljenu vezu


# --- pokvarene poruke ---

@pytest.mark.parametrize("tijelo", [
    b"ovo nije json",
    b"",
    b"[]",
    b"{}",
    b'{"link": "https://pypi.org/project/x/"}',
    b'{"package": 5}',
    b'{"package": null}',
    b'{"package": ""}',
    b'{"package": "ab cd"}',
    b'{"package": "-_."}',
    '{"package": "requеsts"}'.encode(),  # ćirilično 'е'
    b"\xff\xfe",
])
def test_pokvarena_poruka_vraca_false_bez_diranja_baze(tijelo):
    s = LazniPoslužitelj()
    assert obradi(s, tijelo) is False
    assert s.spajanja == 0 and s.execute_pozivi == 0


# --- petlja consumera ---

class LazniKanal:
    def __init__(self, poruke):
        self.poruke = poruke
        self.potvrde, self.odbijeno, self.pozivi = [], [], []

    def basic_qos(self, prefetch_count):
        self.pozivi.append(("basic_qos", prefetch_count))

    def consume(self, queue, inactivity_timeout):
        self.pozivi.append(("consume", queue, inactivity_timeout))
        for i, tijelo in enumerate(self.poruke, start=1):
            yield SimpleNamespace(delivery_tag=i), None, tijelo
        yield None, None, None

    def basic_ack(self, tag):
        self.potvrde.append(tag)

    def basic_nack(self, tag, requeue):
        self.odbijeno.append((tag, requeue))

    def cancel(self):
        self.pozivi.append(("cancel",))

    def __getattr__(self, ime):  # exchange_declare, queue_declare, queue_bind...
        return lambda **kw: self.pozivi.append((ime, kw))


class LazniMqVeza:
    def __init__(self, kanal):
        self.kanal, self.zatvorena = kanal, False

    def channel(self):
        return self.kanal

    def close(self):
        self.zatvorena = True


def test_main_potvrduje_dobre_poruke_a_pokvarene_odbija_bez_vracanja_u_red(monkeypatch):
    s = LazniPoslužitelj()
    kanal = LazniKanal([poruka(package="reqeusts"), b"nije json", poruka(package="flask-nesto-novo")])
    veza = LazniMqVeza(kanal)
    monkeypatch.delenv("RUN_FOREVER", raising=False)
    monkeypatch.setattr(detector, "connect", lambda: veza)
    monkeypatch.setattr(detector, "default_popular", lambda: POPULAR)
    monkeypatch.setattr(detector, "ReconnectingDb", lambda: ReconnectingDb(s.connect))
    detector.main()
    assert kanal.potvrde == [1, 3]
    assert kanal.odbijeno == [(2, False)]
    assert ("consume", "packages.typosquat", 5) in kanal.pozivi  # čita iz reda detektora, ne iz reda workera
    assert ("basic_qos", 1) in kanal.pozivi
    assert any(p[0] == "queue_declare" for p in kanal.pozivi)  # topologija je deklarirana
    assert veza.zatvorena
    assert list(s.checks) == ["reqeusts", "flask-nesto-novo"]


def test_main_staje_odmah_ako_popis_nedostaje_i_ne_dira_redove(monkeypatch, tmp_path):
    monkeypatch.setattr(typosquat, "DATA_PATH", tmp_path / "nema.json")

    def ne_smije_se_pozvati(*a, **k):
        raise AssertionError("detektor se ne smije spajati na RabbitMQ ni na bazu bez popisa")

    monkeypatch.setattr(detector, "connect", ne_smije_se_pozvati)
    monkeypatch.setattr(detector, "ReconnectingDb", ne_smije_se_pozvati)
    with pytest.raises(SystemExit) as e:
        detector.main()
    poruka = str(e.value.code)
    assert "python -m scripts.update_top_packages" in poruka
    assert "GREŠKA" in poruka


def test_main_s_run_forever_nema_inactivity_timeout(monkeypatch):
    kanal = LazniKanal([])
    monkeypatch.setenv("RUN_FOREVER", "1")
    monkeypatch.setattr(detector, "connect", lambda: LazniMqVeza(kanal))
    monkeypatch.setattr(detector, "default_popular", lambda: POPULAR)
    monkeypatch.setattr(detector, "ReconnectingDb", lambda: ReconnectingDb(LazniPoslužitelj().connect))
    detector.main()
    assert ("consume", "packages.typosquat", None) in kanal.pozivi
