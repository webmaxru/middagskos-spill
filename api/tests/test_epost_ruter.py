"""Rutene for e-post, kalt slik Azure kaller dem: gjennom handlerne i function_app.

Testene går gjennom function_app og ikke bare gjennom spill.epost, så en manglende import i
function_app feiler her i stedet for i produksjon. Lageret er i minnet, konfigurasjonen leses fra
miljøvariablene slik den gjør på serveren, og sendingene fanges i stedet for å gå på nettet.
"""

import json
from datetime import date, datetime

import azure.functions as func
import pytest

import function_app
from spill import epost, konfig as konfig_modul
from spill.lager import MinneLager

ADRESSE = "test@example.no"
DATO = date(2027, 3, 26)
MILJO = {
    "SPILL_EPOST_ENDPOINT": "https://epost.example",
    "SPILL_EPOST_AVSENDER": "middager@epost.middagskos.no",
    "SPILL_EPOST_HEMMELIGHET": "hemmelig-verdi",
    "SPILL_EPOST_PAMINNELSE": "17:00",
}


def _naa(time: int = 12, minutt: int = 0) -> datetime:
    return datetime(2027, 3, 26, time, minutt, tzinfo=konfig_modul.TIDSSONE)


@pytest.fixture()
def lager(monkeypatch):
    """Ett lager i minnet for hele testen, slik at rutene ser det samme som testen setter opp."""
    felles = MinneLager()
    monkeypatch.setattr(function_app, "lag_lager", lambda konf: felles)
    return felles


@pytest.fixture()
def sendt(monkeypatch):
    """Fanger e-postsendingene i stedet for å kalle ACS."""
    logg = []

    def falsk_send(lager, konf, til, emne, tekst, dato=None):
        logg.append({"til": til, "emne": emne, "tekst": tekst})
        return {"ok": True}

    monkeypatch.setattr(epost, "send", falsk_send)
    return logg


@pytest.fixture()
def klokke(monkeypatch):
    """Fast klokke, slik at påminnelsen kan testes uten å vente på riktig minutt."""
    monkeypatch.setattr(konfig_modul, "naa", lambda: _naa(17, 0))


@pytest.fixture()
def aapen(monkeypatch):
    """Påmeldingen er åpen: samme variabler som Infrastruktur setter i Azure."""
    for navn, verdi in MILJO.items():
        monkeypatch.setenv(navn, verdi)


@pytest.fixture()
def stengt(monkeypatch):
    for navn in MILJO:
        monkeypatch.delenv(navn, raising=False)


def _post(kropp, sti="paamelding", hoder=None):
    return func.HttpRequest(
        method="POST", url=f"http://localhost/api/{sti}",
        headers=hoder or {}, params={}, route_params={},
        body=json.dumps(kropp).encode("utf-8"))


def _get(sti, parametre=None):
    return func.HttpRequest(
        method="GET", url=f"http://localhost/api/{sti}",
        headers={}, params=parametre or {}, route_params={}, body=b"")


def _kropp(svar):
    return json.loads(svar.get_body().decode("utf-8"))


def test_paamelding_med_ugyldig_adresse_gir_400(aapen, lager, sendt):
    svar = function_app.paamelding(_post({"epost": "ikke-en-adresse", "samtykke": True}))
    assert svar.status_code == 400
    assert "adresse" in _kropp(svar)["grunn"]
    assert sendt == []


def test_paamelding_uten_samtykke_gir_400(aapen, lager, sendt):
    svar = function_app.paamelding(_post({"epost": ADRESSE}))
    assert svar.status_code == 400
    assert "samtykke" in _kropp(svar)["grunn"]
    assert sendt == []


def test_paamelding_med_gyldig_adresse_gir_200_og_en_bekreftelse(aapen, lager, sendt):
    svar = function_app.paamelding(_post({"epost": ADRESSE, "samtykke": True},
                                         hoder={"x-forwarded-for": "1.2.3.4"}))
    assert svar.status_code == 200
    assert _kropp(svar)["ok"] is True
    assert len(sendt) == 1 and sendt[0]["til"] == ADRESSE
    rad = lager.hent(epost.TABELL, "epost", epost._nokkel(ADRESSE))
    assert rad["status"] == epost.STATUS_VENTER


def test_paamelding_naar_den_er_stengt_gir_404(stengt, lager, sendt):
    """Nettleseren leser denne koden: stengt påmelding er 404, ikke 500 og ikke 400."""
    for kropp in ({}, {"epost": "ikke-en-adresse"}, {"epost": ADRESSE, "samtykke": True}):
        svar = function_app.paamelding(_post(kropp))
        assert svar.status_code == 404
        assert "ikke åpen" in _kropp(svar)["feil"]
    assert sendt == []


def test_bekreft_lenken_fra_bekreftelsen_gir_200(aapen, lager, sendt):
    med = konfig_modul.fra_miljo()
    epost.meld_pa(lager, med, ADRESSE, samtykke=True, naa=_naa())
    svar = function_app.bekreft(_get("bekreft", {"t": epost.token(med, ADRESSE)}))
    assert svar.status_code == 200
    assert "Bekreftet" in svar.get_body().decode("utf-8")
    assert lager.hent(epost.TABELL, "epost", epost._nokkel(ADRESSE))["status"] == epost.STATUS_BEKREFTET


def test_bekreft_ukjent_lenke_gir_400(aapen, lager, sendt):
    svar = function_app.bekreft(_get("bekreft", {"t": "lager-opp-en-lenke"}))
    assert svar.status_code == 400
    assert "Lenken" in svar.get_body().decode("utf-8")


def test_avmeld_etter_bekreftelse_gir_200(aapen, lager, sendt):
    med = konfig_modul.fra_miljo()
    epost.meld_pa(lager, med, ADRESSE, samtykke=True, naa=_naa())
    epost.bekreft(lager, med, epost.token(med, ADRESSE))
    svar = function_app.avmeld(_get("avmeld", {"t": epost.token(med, ADRESSE)}))
    assert svar.status_code == 200
    assert lager.hent(epost.TABELL, "epost", epost._nokkel(ADRESSE))["status"] == epost.STATUS_AVMELDT


def test_paaminnelsen_sender_til_bekreftede_en_gang(aapen, lager, sendt, klokke):
    med = konfig_modul.fra_miljo()
    epost.meld_pa(lager, med, "en@example.no", samtykke=True, naa=_naa())
    epost.meld_pa(lager, med, "to@example.no", samtykke=True, naa=_naa())
    epost.bekreft(lager, med, epost.token(med, "en@example.no"))
    sendt.clear()

    function_app.send_paminnelse(None)
    assert [sending["til"] for sending in sendt] == ["en@example.no"]

    function_app.send_paminnelse(None)
    assert len(sendt) == 1, "påminnelsen går bare én gang per dag"


def test_paaminnelsen_gjor_ingenting_for_klokka(aapen, lager, sendt, monkeypatch):
    monkeypatch.setattr(konfig_modul, "naa", lambda: _naa(16, 30))
    med = konfig_modul.fra_miljo()
    epost.meld_pa(lager, med, ADRESSE, samtykke=True, naa=_naa())
    epost.bekreft(lager, med, epost.token(med, ADRESSE))
    sendt.clear()

    function_app.send_paminnelse(None)
    assert sendt == []
    assert lager.hent(epost.TABELL, f"utsendt:{DATO.isoformat()}", "dag") is None


def test_rutene_er_registrert():
    navn = {funksjon.get_function_name() for funksjon in function_app.app.get_functions()}
    assert {"helse", "dag", "stemme", "telling", "bakrom",
            "paamelding", "bekreft", "avmeld"} <= navn
