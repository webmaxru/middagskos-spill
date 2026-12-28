"""Det besøkende kan hente skal ikke røpe hvilken motor som svarer. Admin skal fortsatt se det."""

import dataclasses
from datetime import date
from pathlib import Path

from spill import admin, tjeneste
from spill.klient import MockKlient
from spill.lager import MinneLager

DATO = date(2027, 3, 21)
HEMMELIGE = ("Microsoft-Decision", "dep-decision", "Foundry", "deployment", "leverandor")


def test_dagen_roeper_ikke_hvem_som_svarte(konf, uten_nett):
    tekst = str(tjeneste.lag_dagen(DATO, konf, klient=MockKlient(), lager=MinneLager()))
    for ord_ in HEMMELIGE:
        assert ord_ not in tekst, f"det offentlige svaret nevner «{ord_}»"


def test_admin_svaret_har_beviset(konf):
    med = dataclasses.replace(konf, admin_nokkel="nokkel")
    kode, kropp = admin.svar(MinneLager(), med, DATO, "nokkel")
    assert kode == 200
    assert kropp["motor"]["deployment"] == med.foundry_deployment
    assert kropp["motor"]["modell"] == "Microsoft-Decision-1.1"


def test_helse_sier_bare_at_appen_lever():
    kilde = (Path(__file__).resolve().parents[1] / "function_app.py").read_text(encoding="utf-8")
    helse = kilde.split('route="helse"', 1)[1].split("@app.route", 1)[0]
    assert "Microsoft-Decision" not in helse
    assert "foundry_deployment" not in helse
