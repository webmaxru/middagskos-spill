"""E-post: samtykke, dobbel bekreftelse, avmelding, tak, og påminnelse bare i sesongen."""

import dataclasses
from datetime import date, datetime

import pytest

from spill import bruk, epost, konfig as konfig_modul
from spill.lager import MinneLager

DATO = date(2027, 3, 26)
ADRESSE = "test@example.no"


def _konf(konf, **endringer):
    basis = dict(epost_endepunkt="https://epost.example",
                 epost_avsender="middager@epost.middagskos.no",
                 epost_hemmelighet="hemmelig-verdi", epost_paminnelse="17:00")
    basis.update(endringer)
    return dataclasses.replace(konf, **basis)


def _naa(time: int = 12, minutt: int = 0):
    return datetime(2027, 3, 26, time, minutt, tzinfo=konfig_modul.TIDSSONE)


@pytest.fixture()
def sendt(monkeypatch):
    """Fanger sendingene i stedet for å gå på nettet, og teller dem i bruk-tabellen."""
    logg = []

    def falsk_send(lager, konf, til, emne, tekst, dato=None):
        logg.append({"til": til, "emne": emne, "tekst": tekst})
        bruk.registrer(lager, dato or DATO, "epost", ok=True, varighet_ms=5)
        return {"ok": True}

    monkeypatch.setattr(epost, "send", falsk_send)
    return logg


def test_uten_samtykke_sendes_ingenting(konf, sendt):
    svar = epost.meld_pa(MinneLager(), _konf(konf), ADRESSE, samtykke=False)
    assert svar["ok"] is False
    assert sendt == []


def test_samtykke_gir_en_bekreftelse_og_en_rad(konf, sendt):
    med = _konf(konf)
    lager = MinneLager()
    svar = epost.meld_pa(lager, med, ADRESSE, samtykke=True, naa=_naa())
    assert svar["ok"] is True
    assert len(sendt) == 1
    assert "bekreft" in sendt[0]["tekst"]
    rad = lager.hent(epost.TABELL, "epost", epost._nokkel(ADRESSE))
    assert rad["status"] == epost.STATUS_VENTER
    assert rad["samtykke_versjon"] == epost.SAMTYKKE_VERSJON


def test_bekreft_med_lenken_setter_status(konf, sendt):
    med = _konf(konf)
    lager = MinneLager()
    epost.meld_pa(lager, med, ADRESSE, samtykke=True, naa=_naa())
    assert epost.bekreft(lager, med, epost.token(med, ADRESSE))["ok"] is True
    assert lager.hent(epost.TABELL, "epost", epost._nokkel(ADRESSE))["status"] == epost.STATUS_BEKREFTET


def test_avmelding_virker_uten_utlop(konf, sendt):
    med = _konf(konf)
    lager = MinneLager()
    epost.meld_pa(lager, med, ADRESSE, samtykke=True, naa=_naa())
    epost.bekreft(lager, med, epost.token(med, ADRESSE))
    assert epost.avmeld(lager, med, epost.token(med, ADRESSE))["ok"] is True
    assert lager.hent(epost.TABELL, "epost", epost._nokkel(ADRESSE))["status"] == epost.STATUS_AVMELDT


def test_ny_pamelding_innen_ti_minutter_sender_ikke_igjen(konf, sendt):
    med = _konf(konf)
    lager = MinneLager()
    epost.meld_pa(lager, med, ADRESSE, samtykke=True, naa=_naa())
    andre = epost.meld_pa(lager, med, ADRESSE, samtykke=True, naa=_naa(12, 5))
    assert andre["ok"] is True and andre.get("allerede") is True
    assert len(sendt) == 1


def test_for_mange_fra_samme_sted_stoppes(konf, sendt):
    med = _konf(konf)
    lager = MinneLager()
    for nummer in range(epost.PER_IP_PER_TIME):
        epost.meld_pa(lager, med, f"test{nummer}@example.no", samtykke=True, ip="1.2.3.4", naa=_naa())
    svar = epost.meld_pa(lager, med, "siste@example.no", samtykke=True, ip="1.2.3.4", naa=_naa())
    assert svar["ok"] is False
    assert "samme sted" in svar["grunn"]


def test_paminnelsen_gaar_bare_til_bekreftede_og_bare_en_gang(konf, sendt):
    med = _konf(konf)
    lager = MinneLager()
    epost.meld_pa(lager, med, "en@example.no", samtykke=True, naa=_naa())
    epost.meld_pa(lager, med, "to@example.no", samtykke=True, naa=_naa())
    epost.bekreft(lager, med, epost.token(med, "en@example.no"))
    sendt.clear()

    forste = epost.paminnelse(lager, med, DATO, _naa(17))
    assert forste["sendt"] == 1, "bare den bekreftede"
    andre = epost.paminnelse(lager, med, DATO, _naa(17, 15))
    assert andre["sendt"] == 0 and andre.get("allerede") is True


def test_utenfor_sesongen_sendes_ingenting(konf, sendt):
    med = _konf(konf)
    lager = MinneLager()
    epost.meld_pa(lager, med, ADRESSE, samtykke=True, naa=_naa())
    epost.bekreft(lager, med, epost.token(med, ADRESSE))
    sendt.clear()
    svar = epost.paminnelse(lager, med, date(2027, 4, 5), _naa(17))
    assert svar["sendt"] == 0 and "sesong" in svar["grunn"]


def test_dagstaket_stopper_sending(konf):
    med = _konf(konf, epost_maks_dag=1, epost_maks_time=100)
    lager = MinneLager()
    bruk.registrer(lager, DATO, "epost", ok=True)
    svar = epost.send(lager, med, ADRESSE, "Test", "Tekst", DATO)
    assert svar["ok"] is False and "tak" in svar["grunn"]


def test_lenkene_utledes_av_adressen(konf):
    med = _konf(konf)
    assert epost.token(med, "A@Example.no") == epost.token(med, "a@example.no")
    assert epost.token(med, "a@example.no") != epost.token(med, "b@example.no")
    assert "bekreft?t=" in epost.lenke(med, "bekreft", ADRESSE)


def test_ingen_leverandoernavn_i_det_abonnenten_faar(konf):
    med = _konf(konf)
    tekst = epost.kveldens_tekst(med, DATO) + epost._bekreftelsestekst(med, ADRESSE)
    for ord_ in ("Microsoft-Decision", "dep-decision", "Foundry", "deployment", "leverandor"):
        assert ord_ not in tekst


def test_uten_oppsett_er_pameldingen_stengt(konf, sendt):
    svar = epost.meld_pa(MinneLager(), konf, ADRESSE, samtykke=True)
    assert svar["ok"] is False and "ikke åpen" in svar["grunn"]
