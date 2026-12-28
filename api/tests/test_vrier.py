"""Vrier: innholdsformatet som 200 vrier skal fylles i.

Testene validerer hver fil, så en innholdsfeil stopper i CI. De sier også hva en vri ikke kan gjøre:
den har ingen felt for å overstyre husreglene.
"""

import pytest

from spill import vrier


def test_minst_en_vri_finnes():
    assert vrier.alle()


def test_hver_vri_er_gyldig():
    alle = vrier.alle()
    kjente = {vri["id"] for vri in alle}
    feil = []
    for vri in alle:
        feil.extend(vrier.valider(vri, kjente))
    assert not feil, "\n".join(feil)


def test_id_er_unik():
    ider = [vri["id"] for vri in vrier.alle()]
    assert len(ider) == len(set(ider))


def test_filene_ligger_i_et_tema():
    for fil in vrier.filer():
        assert fil.stem in vrier.TEMAER, f"{fil.name} hører ikke til et tema"


def test_vrien_kan_ikke_røre_husreglene():
    """Budsjettet kan endres, men det finnes ingen vei rundt allergen- eller budsjettregelen."""
    for vri in vrier.alle():
        virkning = vri["virkning"]
        assert not ({"allergi", "allergener", "regler", "husregler"} & set(virkning))


@pytest.mark.parametrize("brok", [
    {"id": "feil-1"},
    {"id": "vri-x", "tema": "ukjent", "alvor": 9},
])
def test_validering_fanger_feil(brok):
    assert vrier.valider(brok)
