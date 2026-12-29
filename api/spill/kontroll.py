"""Kontroll: det admin kan gjøre, bak samme nøkkel som tallene.

To regler styrer alt her. En handling skal aldri kunne ødelegge kvelden for en ekte besøkende, og
alt en bot skriver skal være merket som simulert og holdes utenfor det det besøkende ser, med mindre
flagget sier noe annet. Derfor nekter nullstilling mens stemmevinduet er åpent, og «åpne» kan ikke
åpne et vindu som ikke er åpent: regelen om at en kveld varer fra 18:30 til 18:30 står på siden, og
en knapp skal ikke kunne bryte den.

Alle handlingene tåler å kjøres om igjen. Sletting av en rad som ikke finnes er ikke en feil.
"""

from __future__ import annotations

import logging
from datetime import date

from . import admin as admin_modul
from . import botter, konfig as konfig_modul, stemmer

logger = logging.getLogger(__name__)

KONTROLL = "kontroll"
BOTTER = "botter"
VINDU = "vindu"
MAKS_BOTTER = 50


def stengt(lager, dato: date) -> bool:
    """Har admin stengt stemmingen for denne dagen for hånd?"""
    try:
        rad = lager.hent(KONTROLL, dato.isoformat(), VINDU)
    except Exception:  # lagring skal aldri stoppe en stemme
        logger.warning("Kunne ikke lese vindusstatus", exc_info=True)
        return False
    return bool(rad and rad.get("stengt"))


def nullstill(lager, konf, dato: date, naa=None, tving: bool = False) -> dict:
    """Sletter dagens stemmer, vrien, dagstatus og de bufrede svarene. Trygt å kjøre to ganger."""
    naa = naa or konfig_modul.naa()
    # Bare det ekte stemmevinduet sperrer: mellom åpning og telling kan folk sitte med skjermen
    # foran seg. Etter at dagen er talt er det ingen som stemmer lenger, og da er det bare
    # publiserte tall som står i veien, og de krever et bevisst tving.
    if stemmer.er_aapen(konf, dato, naa) and not stemmer.er_talt(konf, dato, naa):
        return {"ok": False,
                "grunn": "Stemmevinduet er åpent nå. Nullstilling ville tatt stemmer fra folk som "
                         "er inne, så den nekter."}
    if stemmer.er_talt(konf, dato, naa) and not tving:
        return {"ok": False,
                "grunn": "Dagen er talt og publisert. Kjør med tving for å slette den likevel."}

    slettet: dict[str, int] = {}
    for tabell in (stemmer.STEMMER, "provenans", "vrier", stemmer.DAGSSTATUS):
        rader = lager.skann(tabell, dato.isoformat(), med_nokler=True)
        for rad in rader:
            lager.slett(tabell, dato.isoformat(), rad["_rk"])
        slettet[tabell] = len(rader)

    # En nullstilt dag skal kunne velges på nytt, så sesongbruken av vrien må bort også.
    sesong = [rad for rad in lager.skann("vrier", "sesong", med_nokler=True)
              if rad.get("dato") == dato.isoformat()]
    for rad in sesong:
        lager.slett("vrier", "sesong", rad["_rk"])
    slettet["sesong"] = len(sesong)
    return {"ok": True, "slettet": slettet}


def start_botter(lager, konf, dato: date, antall=10, klokke: str | None = None, naa=None) -> dict:
    """Lar N botter stemme. Stemmene er merket simulert og havner aldri i det besøkende ser."""
    try:
        antall = int(antall)
    except (TypeError, ValueError):
        return {"ok": False, "grunn": "Antall må være et tall."}
    antall = max(0, min(antall, MAKS_BOTTER))

    lager.sett(KONTROLL, BOTTER, "stopp", {"stopp": False})
    naar = konfig_modul.klokke(dato, klokke) if klokke else (naa or konfig_modul.naa())
    resultat = botter.driv(lager, konf, dato, antall, naa=naar)
    return {"ok": True, "antall": antall, "klokke": naar.isoformat(timespec="minutes"), **resultat}


def stopp_botter(lager) -> dict:
    lager.sett(KONTROLL, BOTTER, "stopp", {"stopp": True})
    return {"ok": True, "stoppet": True}


def steng(lager, dato: date, naa=None) -> dict:
    """Stenger stemmingen for dagen for hånd. Stemmer som alt er inne blir stående."""
    naa = naa or konfig_modul.naa()
    lager.sett(KONTROLL, dato.isoformat(), VINDU, {"stengt": True,
                                                   "satt": naa.isoformat(timespec="seconds")})
    return {"ok": True, "stengt": True}


def opne(lager, konf, dato: date, naa=None) -> dict:
    """Åpner igjen etter en manuell stenging. Kan ikke åpne et vindu som ikke er åpent."""
    naa = naa or konfig_modul.naa()
    if not stemmer.er_aapen(konf, dato, naa):
        aapner, stenger = stemmer.vindu(konf, dato)
        return {"ok": False,
                "grunn": "Stemmevinduet for denne kvelden er ikke åpent nå. Det står mellom "
                         f"{aapner.strftime('%d.%m. klokka %H:%M')} og "
                         f"{stenger.strftime('%d.%m. klokka %H:%M')}, og en knapp skal ikke kunne "
                         "ta imot stemmer utenfor det."}
    lager.sett(KONTROLL, dato.isoformat(), VINDU, {"stengt": False,
                                                   "satt": naa.isoformat(timespec="seconds")})
    return {"ok": True, "stengt": False}


def utfor(lager, konf, dato: date, nokkel: str | None, kropp: dict) -> tuple[int, dict]:
    """Tar imot en handling fra panelet. Krever nøkkelen, som resten av admin."""
    if not admin_modul.autorisert(konf, nokkel):
        return 401, {"feil": "Feil eller manglende nøkkel."}

    handling = str((kropp or {}).get("handling") or "").strip()
    naa = konfig_modul.naa()
    if handling == "nullstill":
        resultat = nullstill(lager, konf, dato, naa, tving=bool(kropp.get("tving")))
    elif handling == "start_botter":
        resultat = start_botter(lager, konf, dato, kropp.get("antall", 10), kropp.get("klokke"), naa)
    elif handling == "stopp_botter":
        resultat = stopp_botter(lager)
    elif handling == "steng":
        resultat = steng(lager, dato, naa)
    elif handling == "opne":
        resultat = opne(lager, konf, dato, naa)
    else:
        return 400, {"feil": "Vi kjenner ikke igjen den handlingen."}

    return (200 if resultat.get("ok") else 409), {
        "handling": handling,
        "dato": dato.isoformat(),
        "naa": naa.isoformat(timespec="seconds"),
        **resultat,
    }
