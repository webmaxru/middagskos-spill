"""Valg av vri: deterministisk, stabilt gjennom kvelden, og bare når den treffer dagen."""

from datetime import date, datetime
from types import SimpleNamespace

from spill import konfig as konfig_modul
from spill import tjeneste, vrier
from spill.klient import MockKlient
from spill.lager import MinneLager

DATO = date(2027, 3, 26)   # dag 6


def _naa(time: int, minutt: int = 0):
    return datetime(2027, 3, 26, time, minutt, tzinfo=konfig_modul.TIDSSONE)


def _vri(**endringer):
    vri = {
        "id": "vri-test-001",
        "tittel": "En test",
        "tema": "familie",
        "alvor": 1,
        "dager": [6],
        "utloser": {"type": "apning"},
        "virkning": {"sporsmal": "Hva skjer naa da?", "datakobling": []},
        "fortelling": "Noe skjer, og alle merker det.",
        "provenans": "Fordi det er skrevet for denne dagen.",
        "neste": [],
    }
    vri.update(endringer)
    return vri


def _forhold(verdi, ok=True, enhet="mm", sett="met.no"):
    return {"vaer": SimpleNamespace(ok=ok, verdi=verdi, enhet=enhet, sett=sett)}


def test_valget_er_det_samme_hver_gang():
    en = vrier.velg(DATO, 6)
    to = vrier.velg(DATO, 6)
    assert en is not None and en["id"] == to["id"]


def test_lagret_valg_staar_selv_om_dataene_endrer_seg():
    lager = MinneLager()
    forste = vrier.velg(DATO, 6, forhold={}, lager=lager)
    andre = vrier.velg(DATO, 6, forhold=_forhold(9.9), lager=lager)
    assert forste["id"] == andre["id"]
    assert lager.hent(vrier.TABELL, DATO.isoformat(), vrier.VALGT)["id"] == forste["id"]


def test_samme_vri_brukes_bare_en_kveld():
    lager = MinneLager()
    forste = vrier.velg(DATO, 6, lager=lager)
    assert lager.skann(vrier.TABELL, vrier.SESONG)
    neste = vrier.velg(date(2027, 3, 27), 6, lager=lager)
    assert neste is None or neste["id"] != forste["id"]


def test_dagene_styrer_hvilken_kveld_vrien_kan_treffe():
    assert vrier.aktuell(_vri(), DATO, 6)
    assert not vrier.aktuell(_vri(), DATO, 1)


def test_apning_treffer_alltid_pa_dagen_sin():
    assert vrier.aktuell(_vri(utloser={"type": "apning"}), DATO, 6)


def test_stemmevri_krever_at_kvelden_for_enda_der():
    vri = _vri(utloser={"type": "stemme", "retning": "snakk_om_det"})
    assert not vrier.aktuell(vri, DATO, 6, forrige_retning=None)
    assert not vrier.aktuell(vri, DATO, 6, forrige_retning="lat_som")
    assert vrier.aktuell(vri, DATO, 6, forrige_retning="snakk_om_det")


def test_datavri_krever_verdi_pa_rett_side_av_grensen():
    vri = _vri(utloser={"type": "data", "tjeneste": "vaer", "over": 1.0})
    assert not vrier.aktuell(vri, DATO, 6, forhold=_forhold("0,4 mm"))
    assert vrier.aktuell(vri, DATO, 6, forhold=_forhold("2,5 mm"))
    assert not vrier.aktuell(vri, DATO, 6, forhold=_forhold("2,5 mm", ok=False))


def test_tilfeldig_vri_er_avgjort_av_datoen():
    vri = _vri(utloser={"type": "tilfeldig", "sannsynlighet": 1.0})
    assert vrier.aktuell(vri, DATO, 6)
    vri["utloser"]["sannsynlighet"] = 0.0
    assert not vrier.aktuell(vri, DATO, 6)


def test_ingen_kandidat_gir_none(monkeypatch, tmp_path):
    """Med tom vrimappe finnes det ingen kandidater, uansett hvor mange vrier innholdet har."""
    monkeypatch.setattr(vrier, "MAPPE", tmp_path)
    assert vrier.alle() == []
    assert vrier.velg(DATO, 6, lager=MinneLager()) is None


def test_som_json_har_det_siden_trenger():
    ut = vrier.som_json(_vri())
    assert ut["id"] == "vri-test-001"
    assert ut["tittel"] and ut["fortelling"] and ut["provenans"]
    assert "budsjett_endring_kr" not in ut, "husreglene skal ikke kunne endres gjennom en vri"


def test_lag_dagen_har_vrien_med(konf, uten_nett):
    lager = MinneLager()
    dag = tjeneste.lag_dagen(DATO, konf, klient=MockKlient(), lager=lager, naa=_naa(19))
    assert "vri" in dag
    vri = dag["vri"]
    assert vri is not None, "dag 6 har vrier som treffer"
    assert vri["id"].startswith("vri-")
    assert vri["id"] in {v.get("id") for v in vrier.alle()}, "vrien skal komme fra innholdet"
    assert isinstance(vri["bevis"], list)


def test_lag_dagen_gir_samme_vri_to_ganger(konf, uten_nett):
    lager = MinneLager()
    en = tjeneste.lag_dagen(DATO, konf, klient=MockKlient(), lager=lager, naa=_naa(19))
    to = tjeneste.lag_dagen(DATO, konf, klient=MockKlient(), lager=lager, naa=_naa(19))
    assert en["vri"]["id"] == to["vri"]["id"]


def test_vrien_blir_valgt_men_ikke_vist_foer_klokka_atten(konf, uten_nett):
    """Valget tas og lagres med en gang, men siden ser det ikke før vrien slår inn."""
    lager = MinneLager()
    dag = tjeneste.lag_dagen(DATO, konf, klient=MockKlient(), lager=lager, naa=_naa(17))
    assert dag["vri"] is None
    assert dag["vri_status"]["status"] == "venter"
    assert lager.hent(vrier.TABELL, DATO.isoformat(), vrier.VALGT)["id"].startswith("vri-")


def test_dag_uten_vri_har_null(konf, uten_nett, monkeypatch, tmp_path):
    """Uten vrier i det hele tatt skal dagen ha null, ikke en tom vri."""
    monkeypatch.setattr(vrier, "MAPPE", tmp_path)
    dag = tjeneste.lag_dagen(date(2027, 3, 21), konf, klient=MockKlient(), lager=MinneLager())
    assert dag["vri"] is None
