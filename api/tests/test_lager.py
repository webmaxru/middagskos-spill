"""Lagring: tabellrader tar bare skalarer, og provenansen er ikke skalar.

Feilen som stoppet produksjonen: `lag_dagen` skrev modellens svar per spørsmål som et objekt rett i
en tabellrad. MinneLager tok imot det, tabelltjenesten gjorde det ikke, og hver side fikk 500 mens
helsesjekken var grønn. Testene her holder den klassen feil borte.
"""

from datetime import date, datetime

from spill import konfig as konfig_modul, tjeneste
from spill.klient import MockKlient
from spill.lager import Lager, fra_tabell, til_tabell

SKALARER = (str, int, float, bool, bytes, datetime, type(None))


def test_skalarer_gaar_urort_gjennom():
    for verdi in ("tekst", 3, 0.5, True, None, datetime(2027, 3, 21, 16, 0)):
        assert til_tabell(verdi) == verdi
        assert fra_tabell(verdi) == verdi


def test_objekter_blir_json_og_kommer_tilbake():
    verdi = {"landar": 0.72, "bryt_regel": 0.1}
    lagret = til_tabell(verdi)
    assert isinstance(lagret, str)
    assert fra_tabell(lagret) == verdi


def test_vanlig_tekst_som_ligner_json_blir_staaende():
    assert fra_tabell("{ikke json") == "{ikke json"


class Rekorder(Lager):
    """Fanger opp alt som skrives, uten å lagre noe."""

    def __init__(self):
        self.rader = []

    def hent(self, tabell, pk, rk):
        return None

    def sett(self, tabell, pk, rk, data):
        self.rader.append((tabell, rk, dict(data)))

    def skann(self, tabell, pk):
        return []


def test_alt_som_skrives_kan_ligge_i_en_tabellrad():
    rekorder = Rekorder()
    tjeneste.lag_dagen(date(2026, 12, 28), konfig_modul.Konfig(ki_leverandor="mock", lagringskonto=""),
                       klient=MockKlient(), lager=rekorder)
    assert rekorder.rader
    for tabell, rad, data in rekorder.rader:
        for navn, verdi in data.items():
            assert isinstance(til_tabell(verdi), SKALARER), f"{tabell}/{rad}: {navn} er ikke lagringsbar"
