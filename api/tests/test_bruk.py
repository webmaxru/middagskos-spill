"""Bruksregnskapet: én rad per kall, summering per dag, og aldri en feil som tar kvelden."""

import dataclasses
import urllib.error
from datetime import date

import pytest

from spill import bruk, data as data_modul, tjeneste
from spill.klient import ModellFeil, MockKlient
from spill.lager import MinneLager

DATO = date(2027, 3, 21)


class BraketeLager(MinneLager):
    """Lagring som feiler på skriving, slik en treg tabell kan gjøre."""

    def sett(self, tabell, pk, rk, data):
        raise RuntimeError("tabellen svarte ikke")


class StumKlient(MockKlient):
    def vurder(self, tilstand, sporsmal):
        raise ModellFeil("modellen svarte 500")


def test_hvert_kall_blir_en_rad():
    lager = MinneLager()
    bruk.registrer(lager, DATO, "modell", inn_tokens=120, ut_tokens=30, varighet_ms=850,
                   modell="Microsoft-Decision-1.1", beslutning="middag")
    rader = lager.skann(bruk.TABELL, DATO.isoformat())
    assert len(rader) == 1
    assert rader[0]["type"] == "modell"
    assert rader[0]["inn_tokens"] == 120 and rader[0]["ut_tokens"] == 30
    assert rader[0]["beslutning"] == "middag"
    assert rader[0]["kl"], "raden skal ha et klokkeslett"


def test_ukjent_type_noteres_ikke():
    lager = MinneLager()
    bruk.registrer(lager, DATO, "noe-annet")
    assert lager.skann(bruk.TABELL, DATO.isoformat()) == []


def test_uten_lagring_skjer_ingenting():
    bruk.registrer(None, DATO, "modell", inn_tokens=1)


def test_skrivefeil_stopper_ikke_kallet():
    bruk.registrer(BraketeLager(), DATO, "modell", inn_tokens=1)


def test_tabellen_lages_av_skrivingen_og_ikke_av_en_egen_sikring():
    """Regnskapet kaller ikke sikre selv: skrivingen lager tabellen hvis den mangler.

    Lå sikringen som et eget kall før skrivingen, ville hver regnskapsrad spurt tjenesten om lov
    til å opprette en tabell som alt finnes — det var det som tok ned prøvedagen 29. desember.
    """
    class TellendeLager(MinneLager):
        skrevet: list[tuple[str, str]] = []

        def sikre(self, tabell):  # skal ikke kalles fra bruk.registrer
            raise AssertionError("bruk.registrer skal ikke sikre tabellen selv")

        def sett(self, tabell, pk, rk, data):
            self.skrevet.append((tabell, pk))
            super().sett(tabell, pk, rk, data)

    lager = TellendeLager()
    bruk.registrer(lager, DATO, "modell")
    assert lager.skrevet == [(bruk.TABELL, DATO.isoformat())]
    assert len(lager.skann(bruk.TABELL, DATO.isoformat())) == 1


def test_oppsummering_per_type():
    lager = MinneLager()
    bruk.registrer(lager, DATO, "modell", inn_tokens=100, ut_tokens=20, varighet_ms=800)
    bruk.registrer(lager, DATO, "modell", inn_tokens=50, ut_tokens=10, varighet_ms=400)
    bruk.registrer(lager, DATO, "vaer", varighet_ms=120)
    bruk.registrer(lager, DATO, "vaer", ok=False, varighet_ms=8000, feil="URLError")

    tall = bruk.oppsummer(lager, DATO)
    assert tall["kall"] == 4 and tall["feil"] == 1
    assert tall["inn_tokens"] == 150 and tall["ut_tokens"] == 30
    assert tall["per_type"]["modell"]["kall"] == 2
    assert tall["per_type"]["modell"]["varighet_ms_snitt"] == 600
    assert tall["per_type"]["vaer"]["feil"] == 1
    assert tall["per_type"]["vaer"]["varighet_ms_maks"] == 8000
    assert tall["per_type"]["ferje"]["kall"] == 0


def test_tom_dag_gir_null():
    tall = bruk.oppsummer(MinneLager(), DATO)
    assert tall["kall"] == 0 and tall["inn_tokens"] == 0
    assert tall["per_type"]["modell"]["varighet_ms_snitt"] == 0


def test_kostnad_er_ikke_satt_som_standard(konf):
    tall = bruk.oppsummer(MinneLager(), DATO)
    kostnad = bruk.kostnad(tall, konf)
    assert kostnad["satt"] is False and kostnad["belop"] is None
    assert "ikke satt" in kostnad["merknad"]


def test_kostnad_regnes_ut_nar_prisen_er_satt(konf):
    med_pris = dataclasses.replace(konf, pris_inn_per_1000=0.5, pris_ut_per_1000=2.0)
    tall = {"inn_tokens": 2000, "ut_tokens": 500}
    kostnad = bruk.kostnad(tall, med_pris)
    assert kostnad["satt"] is True
    assert kostnad["belop"] == pytest.approx(2.0)


def test_modellkallet_noteres_med_tokens(konf, uten_nett):
    lager = MinneLager()
    tjeneste.lag_dagen(DATO, konf, klient=MockKlient(), lager=lager)
    tall = bruk.oppsummer(lager, DATO)
    assert tall["per_type"]["modell"]["kall"] > 0
    assert tall["inn_tokens"] > 0 and tall["ut_tokens"] > 0


def test_modellfeil_noteres_som_feil(konf, uten_nett):
    lager = MinneLager()
    dag = tjeneste.lag_dagen(DATO, konf, klient=StumKlient(), lager=lager)
    assert dag["motor"]["modus"] == "husregler", "husvekten tar over naar modellen ikke svarer"
    tall = bruk.oppsummer(lager, DATO)
    assert tall["per_type"]["modell"]["feil"] > 0


def test_bufret_svar_telles_ikke_som_nytt_kall(konf):
    data_modul._buffer.clear()
    lager = MinneLager()
    dag = {"data": {"sted": {"lat": 59.91, "lon": 10.75}}}
    data_modul.hent_forhold(dag, konf, lager=lager, dato=DATO)
    data_modul.hent_forhold(dag, konf, lager=lager, dato=DATO)
    rader = [rad for rad in lager.skann(bruk.TABELL, DATO.isoformat()) if rad["type"] == "vaer"]
    assert len(rader) <= 1, "andre henting kommer fra bufferet og er ikke et kall til MET"


def test_feil_i_datakallet_noteres(konf, monkeypatch):
    data_modul._buffer.clear()
    lager = MinneLager()

    def feiler(*args, **kwargs):
        raise urllib.error.URLError("nede")

    # Nettet feiler under det ekte kallet, saa noteringen i _hent_json blir proevd ogsaa.
    monkeypatch.setattr(data_modul.urllib.request, "urlopen", feiler)
    forhold = data_modul.hent_forhold({"data": {"sted": {"lat": 59.91, "lon": 10.75}}}, konf,
                                      lager=lager, dato=DATO)
    assert forhold["vaer"].ok is False
    tall = bruk.oppsummer(lager, DATO)
    assert tall["per_type"]["vaer"]["kall"] == 1
    assert tall["per_type"]["vaer"]["feil"] == 1
