"""Testovi topologije RabbitMQ-a i objave poruka: lažni kanal umjesto pravog brokera."""
import json

from harvester import crawler, mq, send


FEED = """<?xml version="1.0"?>
<rss version="2.0"><channel>
<item><link>https://pypi.org/project/alpha/</link></item>
<item><link>https://pypi.org/project/beta-pkg/</link></item>
</channel></rss>"""


class LazniKanal:
    def __init__(self):
        self.pozivi = []  # (metoda, kwargs)

    def __getattr__(self, ime):
        def zabiljezi(**kwargs):
            self.pozivi.append((ime, kwargs))
        return zabiljezi

    def pozivi_od(self, metoda):
        return [kw for m, kw in self.pozivi if m == metoda]


class LazneVeze:
    def __init__(self):
        self.kanal = LazniKanal()
        self.zatvorena = False

    def channel(self):
        return self.kanal

    def close(self):
        self.zatvorena = True


def _deklaracije():
    ch = LazniKanal()
    mq.declare_queues(ch)
    return ch


def test_postojeci_red_i_njegov_dlx_ostaju_deklarirani_identicno():
    # RabbitMQ odbija ponovnu deklaraciju s drugim argumentima, pa ovo mora ostati isto kao prije
    ch = _deklaracije()
    assert {"exchange": "packages.dlx", "exchange_type": "fanout", "durable": True} in ch.pozivi_od("exchange_declare")
    assert {"queue": "packages.dead", "durable": True} in ch.pozivi_od("queue_declare")
    assert {"queue": "packages.dead", "exchange": "packages.dlx"} in ch.pozivi_od("queue_bind")
    assert {"queue": "packages", "durable": True, "arguments": {"x-dead-letter-exchange": "packages.dlx"}} in ch.pozivi_od("queue_declare")


def test_deklariran_je_fanout_exchange():
    ch = _deklaracije()
    assert {"exchange": "packages.fanout", "exchange_type": "fanout", "durable": True} in ch.pozivi_od("exchange_declare")


def test_oba_reda_su_vezana_na_fanout_exchange():
    ch = _deklaracije()
    veze = ch.pozivi_od("queue_bind")
    assert {"queue": "packages", "exchange": "packages.fanout"} in veze
    assert {"queue": "packages.typosquat", "exchange": "packages.fanout"} in veze


def test_detektor_ima_vlastiti_dead_letter_exchange_i_red():
    ch = _deklaracije()
    assert {"exchange": "packages.typosquat.dlx", "exchange_type": "fanout", "durable": True} in ch.pozivi_od("exchange_declare")
    assert {"queue": "packages.typosquat.dead", "durable": True} in ch.pozivi_od("queue_declare")
    assert {"queue": "packages.typosquat.dead", "exchange": "packages.typosquat.dlx"} in ch.pozivi_od("queue_bind")
    assert {
        "queue": "packages.typosquat", "durable": True,
        "arguments": {"x-dead-letter-exchange": "packages.typosquat.dlx"},
    } in ch.pozivi_od("queue_declare")


def test_redovi_workera_i_detektora_ne_dijele_dead_letter_red():
    ch = _deklaracije()
    argumenti = {kw["queue"]: kw["arguments"]["x-dead-letter-exchange"]
                 for kw in ch.pozivi_od("queue_declare") if "arguments" in kw}
    assert argumenti["packages"] != argumenti["packages.typosquat"]


def test_svi_redovi_i_exchangei_su_trajni():
    ch = _deklaracije()
    assert all(kw["durable"] for kw in ch.pozivi_od("queue_declare") + ch.pozivi_od("exchange_declare"))


def _provjeri_objavu(veza, ocekivana_imena):
    objave = veza.kanal.pozivi_od("basic_publish")
    assert [json.loads(o["body"])["package"] for o in objave] == ocekivana_imena
    for o in objave:
        assert o["exchange"] == "packages.fanout"  # ne default exchange ("")
        assert o["routing_key"] == ""
        assert o["properties"].delivery_mode == 2  # trajna poruka
    assert veza.kanal.pozivi_od("queue_bind")  # topologija je deklarirana prije objave
    assert veza.zatvorena


def test_crawler_objavljuje_na_fanout_exchange(monkeypatch):
    veza = LazneVeze()
    monkeypatch.setattr(crawler, "fetch", lambda url: FEED)
    monkeypatch.setattr(crawler, "connect", lambda: veza)
    crawler.main()
    _provjeri_objavu(veza, ["alpha", "beta-pkg"])


def test_send_objavljuje_na_fanout_exchange(monkeypatch):
    veza = LazneVeze()
    monkeypatch.setattr(send, "connect", lambda: veza)
    send.main(["reqeusts", "flask"])
    _provjeri_objavu(veza, ["reqeusts", "flask"])


def test_send_bez_argumenata_salje_requests(monkeypatch):
    veza = LazneVeze()
    monkeypatch.setattr(send, "connect", lambda: veza)
    send.main([])
    _provjeri_objavu(veza, ["requests"])
