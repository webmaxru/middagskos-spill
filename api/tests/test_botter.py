"""Botter og simulert aktivitet.

Det viktigste her er at en simulert stemme aldri kan forveksles med en ekte: den er merket i raden, og
den telles bare med når konfigurasjonen sier det.
"""

from datetime import date, datetime

import pytest

from spill import botter, konfig as konfig_modul, stemmer
from spill.lager import MinneLager

DATO = date(2027, 3, 21)


def _naa(time: int = 17):
    return datetime(2027, 3, 21, time, 0, tzinfo=konfig_modul.TIDSSONE)


def _konf(simulerte: str = "skjul"):
    return konfig_modul.Konfig(ki_leverandor="mock", lagringskonto="", simulerte_stemmer=simulerte)


def _alle_rader(lager):
    return lager.skann(stemmer.STEMMER, DATO.isoformat())


def test_botter_merkes_som_simulert():
    lager = MinneLager()
    resultat = botter.driv(lager, _konf(), DATO, antall=3, naa=_naa())
    assert resultat["stemmer"] == 9, "tre botter og tre beslutninger"
    assert _alle_rader(lager)
    assert all(rad.get("simulert") is True for rad in _alle_rader(lager))


def test_simulerte_telles_ikke_for_besokende_som_standard():
    lager = MinneLager()
    konf = _konf()
    stemmer.stem(lager, konf, DATO, "middag", "laksegryte", "klient-1111", "nonce-1111",
                 ["laksegryte", "kjottkaker", "rester"], naa=_naa())
    botter.driv(lager, konf, DATO, antall=5, naa=_naa())

    resultat = stemmer.telling(lager, DATO, "middag", [
        {"id": "laksegryte", "retning": "husets"},
        {"id": "kjottkaker", "retning": "husets"},
        {"id": "rester", "retning": "husets"},
    ], konf)
    assert resultat["antall"] == 1, "bare den ekte stemmen skal telles"
    assert resultat["simulerte_skjult"] == 5
    assert resultat["simulert_antall"] == 0


def test_simulerte_telles_nar_flagget_sier_det():
    lager = MinneLager()
    konf = _konf("tell")
    botter.driv(lager, konf, DATO, antall=4, naa=_naa())
    resultat = stemmer.telling(lager, DATO, "middag", [
        {"id": "laksegryte", "retning": "husets"},
        {"id": "kjottkaker", "retning": "husets"},
        {"id": "rester", "retning": "husets"},
    ], konf)
    assert resultat["antall"] == 4
    assert resultat["simulert_antall"] == 4
    assert resultat["simulerte_skjult"] == 0


def test_en_bot_stemmer_en_gang_per_beslutning():
    lager = MinneLager()
    konf = _konf()
    botter.driv(lager, konf, DATO, antall=2, naa=_naa())
    andre = botter.driv(lager, konf, DATO, antall=2, naa=_naa())
    assert andre["stemmer"] == 0 and andre["gjentatt"] == 6
    assert len(_alle_rader(lager)) == 6


def test_botter_stemmer_ikke_etter_tellingen():
    """Klokka 19:00 er kvelden talt, og en bot skal ikke kunne legge stemmer i den."""
    lager = MinneLager()
    resultat = botter.driv(lager, _konf(), DATO, antall=2, naa=_naa(19))
    assert resultat["stemmer"] == 0 and resultat["avvist"] == 6
    assert _alle_rader(lager) == []


def test_valget_er_deterministisk():
    dag = __import__("spill.dager", fromlist=["dagens"]).dagens(DATO)
    beslutning = dag.innhold["beslutninger"][0]
    forste = botter.velg("0001", DATO, beslutning)
    assert botter.velg("0001", DATO, beslutning)["id"] == forste["id"]
    assert forste["id"] in [a["id"] for a in beslutning["alternativer"]]


def test_offentlig_telling_viser_ikke_simulerte_tall():
    lager = MinneLager()
    konf = _konf("tell")
    botter.driv(lager, konf, DATO, antall=2, naa=_naa())
    resultat = stemmer.telling(lager, DATO, "middag", [
        {"id": "laksegryte", "retning": "husets"},
        {"id": "kjottkaker", "retning": "husets"},
        {"id": "rester", "retning": "husets"},
    ], konf)
    assert "simulert_antall" in resultat and "simulerte_skjult" in resultat, "admin ser dem"
    bare_for_besokende = stemmer.offentlig(resultat)
    assert "simulert_antall" not in bare_for_besokende
    assert "simulerte_skjult" not in bare_for_besokende
    assert bare_for_besokende["antall"] == 2
