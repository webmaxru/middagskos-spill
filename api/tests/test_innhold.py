"""Innholdet i hver dag: formen siden og motoren forutsetter.

Testene her gjelder hver dag som er skrevet, ikke bare dag 1, så en ny dag ikke kan legges inn
med feil form uten at det stopper i CI.
"""

import json
from pathlib import Path

import pytest

from spill import data, dager, husregler

INNHOLD = Path(__file__).resolve().parent.parent / "spill" / "innhold"
RETNINGER = {"husets", "inviter", "lat_som", "trekk_seg", "snakk_om_det"}
TJENESTER = {"vaer", "prisindeks", "ferje"}
SKREVET = [rad for rad in dager.alle() if rad.get("fil")]


def _les(rad: dict) -> dict:
    return json.loads((INNHOLD / rad["fil"]).read_text(encoding="utf-8"))


def test_minst_en_dag_er_skrevet():
    assert SKREVET


@pytest.mark.parametrize("rad", SKREVET, ids=lambda rad: rad["fil"])
def test_dagen_folger_sesongen(rad):
    innhold = _les(rad)
    assert innhold["nr"] == rad["nr"]
    assert innhold["dato"] == rad["dato"]
    assert [b["id"] for b in innhold["beslutninger"]] == ["middag", "plass", "replikk"]
    for nokkel in ("aapning", "replikk", "fortelling"):
        assert innhold["scene"][nokkel].strip()


@pytest.mark.parametrize("rad", SKREVET, ids=lambda rad: rad["fil"])
def test_hvert_alternativ_er_komplett(rad):
    innhold = _les(rad)
    for beslutning in innhold["beslutninger"]:
        assert len(beslutning["alternativer"]) >= 3, beslutning["id"]
        for alternativ in beslutning["alternativer"]:
            assert alternativ["tekst"].strip()
            assert alternativ["konsekvens"].strip()
            assert alternativ["retning"] in RETNINGER
            assert isinstance(alternativ.get("allergener", []), list)
            for kobling in alternativ.get("datakobling") or []:
                assert kobling["tjeneste"] in TJENESTER
                assert kobling["effekt"].strip()


@pytest.mark.parametrize("rad", SKREVET, ids=lambda rad: rad["fil"])
def test_husreglene_feller_minst_en_rett(rad):
    """Også det som ble valgt bort skal kunne inspiseres, så hver dag må ha et avvist alternativ."""
    innhold = _les(rad)
    middag = next(b for b in innhold["beslutninger"] if b["id"] == "middag")
    _, avviste = husregler.vurder(middag["alternativer"], innhold["husstand"])
    assert avviste, "ingen rett ble avvist i dag"
    assert all(a.regel in {"H01", "H02"} for a in avviste)


@pytest.mark.parametrize("rad", SKREVET, ids=lambda rad: rad["fil"])
def test_reise_peker_pa_en_hentbar_tjeneste(rad):
    """Entur-koblingen skal ha en reise å spørre om, ellers blir kortet stående uten verdi."""
    innhold = _les(rad)
    bruker_ferje = any(k["tjeneste"] == "ferje"
                       for b in innhold["beslutninger"] for a in b["alternativer"]
                       for k in a.get("datakobling") or [])
    if bruker_ferje:
        reise = innhold["data"]["reise"]
        assert reise["fra"] and reise["til"] and reise["naar"]


@pytest.mark.parametrize("rad", SKREVET, ids=lambda rad: rad["fil"])
def test_hver_datakobling_henter_dagen_selv(rad):
    """En kobling mot en tjeneste dagen ikke ber om, blir aldri hentet.

    Da står kortet med «kilden svarte ikke» om noe ingen har spurt, og det er ikke et manglende
    svar, det er en feil i innholdet. Tirsdag 23. mars pekte på prisen uten å hente den.
    """
    innhold = _les(rad)
    hentet = set(data.tjenester(innhold))
    feil = []
    for beslutning in innhold["beslutninger"]:
        for alternativ in beslutning["alternativer"]:
            for kobling in alternativ.get("datakobling") or []:
                if kobling["tjeneste"] not in hentet:
                    feil.append(f"{beslutning['id']}/{alternativ['id']} peker på "
                                f"{kobling['tjeneste']}, men dagen henter "
                                f"{sorted(hentet) or 'ingenting'}")
    assert not feil, "datakobling mot en tjeneste dagen ikke henter:\n" + "\n".join(feil)
