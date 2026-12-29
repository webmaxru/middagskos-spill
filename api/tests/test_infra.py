"""Infrastruktur: hemmelighetene skal ikke inn i malen.

Malen deklarerer hele listen av app-innstillinger, så en utrulling skriver den som hele listen. De to
hemmelighetene settes derfor av arbeidsflyten etter utrullingen, fra GitHub-secrets. Denne testen holder
dem ute av malen og holder det steget på plass: en verdi i malen havner i utrullingshistorikken, og et
steg som forsvinner tar innstillingene med seg ved neste kjøring.
"""

from pathlib import Path

ROT = Path(__file__).resolve().parents[2]
MAL = ROT / "infra" / "main.bicep"
ARBEIDSFLYT = ROT / "ci" / "infrastruktur.yml"

HEMMELIGHETER = ("SPILL_ADMIN_NOKKEL", "SPILL_EPOST_HEMMELIGHET")


def test_hemmelighetene_staar_ikke_i_malen():
    mal = MAL.read_text(encoding="utf-8")
    parametere = (ROT / "infra" / "main.bicepparam").read_text(encoding="utf-8")
    for navn in HEMMELIGHETER:
        assert f"'{navn}'" not in mal, (
            f"{navn} skal ikke deklareres i infra/main.bicep: da havner verdien i utrullingshistorikken. "
            "Den settes av Infrastruktur etter utrullingen, se docs/DRIFT.md."
        )
        assert navn not in parametere, f"{navn} skal ikke stå i infra/main.bicepparam"


def test_arbeidsflyten_setter_dem_etter_utrullingen():
    flyt = ARBEIDSFLYT.read_text(encoding="utf-8")
    assert "az functionapp config appsettings set" in flyt
    for navn in HEMMELIGHETER:
        assert f"secrets.{navn}" in flyt, f"{navn} mangler som hemmelighet i ci/infrastruktur.yml"
    utrulling = flyt.index("az deployment group")
    settes = flyt.index("az functionapp config appsettings set")
    assert utrulling < settes, "hemmelighetene må settes etter utrullingen, ellers fjernes de igjen"


def test_loggen_viser_aldri_verdiene():
    for nummer, linje in enumerate(ARBEIDSFLYT.read_text(encoding="utf-8").splitlines(), 1):
        if "echo" in linje:
            for navn in HEMMELIGHETER:
                assert f"${navn}" not in linje, f"linje {nummer} skriver ut verdien av {navn}"


def test_malen_setter_vritiden_og_brevklokka():
    """Vrien slår inn 18:00 og brevet går ut 18:45, og begge står i malen."""
    mal = MAL.read_text(encoding="utf-8")
    assert "'SPILL_VRI_KLOKKE'" in mal
    assert "'SPILL_STEMMER_AAPNER'" not in mal, "klokka 16:00 er ikke lenger en åpningstid"
    assert "param epostPaminnelse string = '18:45'" in mal
