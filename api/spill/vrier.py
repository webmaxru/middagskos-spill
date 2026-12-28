"""Vrier: hendelser som skyver kvelden i en retning og bygger historien videre.

En vri er innhold, ikke kode. Den sier hva som skjer, hvilke dager den kan treffe, hva som utløser
den, og hva den gjør med kvelden. Husreglene (allergi, budsjett, reise) kan en vri ikke røre: den kan
endre husstandens budsjett, men reglene kjøres etterpå og gjelder som før.

Alt valideres her, så en innholdsfeil stopper i CI og ikke i en kveld.
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import date
from pathlib import Path

logger = logging.getLogger(__name__)

MAPPE = Path(__file__).parent / "innhold" / "vrier"

TEMAER = ("okonomi", "arbeid", "familie", "helse", "vaer", "samfunn", "hoytid", "transport",
          "media", "nabolag")
RETNINGER = ("husets", "inviter", "lat_som", "trekk_seg", "snakk_om_det")
TJENESTER = ("vaer", "prisindeks", "ferje")
UTLOSERE = ("tilfeldig", "stemme", "data", "apning")

# Tabellen holder på valget per dato, så kvelden ikke bytter vri under føttene på folk mens data
# oppdateres. «sesong» husker hvilke vrier som alt er brukt, så historien ikke gjentar seg.
TABELL = "vrier"
VALGT = "valgt"
SESONG = "sesong"


def filer() -> list[Path]:
    return sorted(MAPPE.glob("*.json"))


def alle() -> list[dict]:
    vrier: list[dict] = []
    for fil in filer():
        data = json.loads(fil.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            raise ValueError(f"{fil.name}: filen skal være en liste med vrier")
        for vri in data:
            vri["_fil"] = fil.name
            vrier.append(vri)
    return vrier


def _tekst_felt(vri: dict, navn: str, feil: list[str], minst: int = 1) -> None:
    verdi = vri.get(navn)
    if not isinstance(verdi, str) or len(verdi.strip()) < minst:
        feil.append(f"{navn}: mangler eller er for kort")


def valider(vri: dict, kjente: set[str] | None = None) -> list[str]:
    """Returnerer feilene i én vri. Tom liste betyr at den er brukbar."""
    feil: list[str] = []
    merke = vri.get("id", "(uten id)")

    if not isinstance(vri.get("id"), str) or not vri["id"].startswith("vri-"):
        feil.append(f"{merke}: id skal starte med «vri-»")
    if vri.get("tema") not in TEMAER:
        feil.append(f"{merke}: tema må være ett av {', '.join(TEMAER)}")
    if not isinstance(vri.get("alvor"), int) or not 1 <= vri["alvor"] <= 3:
        feil.append(f"{merke}: alvor må være 1, 2 eller 3")
    _tekst_felt(vri, "tittel", feil, 5)
    _tekst_felt(vri, "fortelling", feil, 20)
    _tekst_felt(vri, "provenans", feil, 10)

    dager = vri.get("dager")
    if not isinstance(dager, list) or not dager or not all(isinstance(d, int) and 1 <= d <= 9 for d in dager):
        feil.append(f"{merke}: dager må være en liste med tall fra 1 til 9")

    utloser = vri.get("utloser")
    if not isinstance(utloser, dict) or utloser.get("type") not in UTLOSERE:
        feil.append(f"{merke}: utloser.type må være en av {', '.join(UTLOSERE)}")
    else:
        if utloser["type"] == "tilfeldig":
            sjanse = utloser.get("sannsynlighet")
            if not isinstance(sjanse, (int, float)) or not 0 < sjanse <= 1:
                feil.append(f"{merke}: tilfeldig vri trenger sannsynlighet mellom 0 og 1")
        if utloser["type"] == "stemme" and utloser.get("retning") not in RETNINGER:
            feil.append(f"{merke}: stemmevri trenger retning, en av {', '.join(RETNINGER)}")
        if utloser["type"] == "data" and utloser.get("tjeneste") not in TJENESTER:
            feil.append(f"{merke}: datavri trenger tjeneste, en av {', '.join(TJENESTER)}")

    virkning = vri.get("virkning")
    if not isinstance(virkning, dict) or not virkning:
        feil.append(f"{merke}: virkning mangler")
    else:
        endring = virkning.get("budsjett_endring_kr")
        if endring is not None and not isinstance(endring, int):
            feil.append(f"{merke}: budsjett_endring_kr må være et heltall")
        sporsmal = virkning.get("sporsmal")
        if sporsmal is not None and (not isinstance(sporsmal, str) or len(sporsmal.strip()) < 10):
            feil.append(f"{merke}: sporsmal er for kort")
        alternativer = virkning.get("alternativer")
        if alternativer is not None:
            if not isinstance(alternativer, list) or not 2 <= len(alternativer) <= 4:
                feil.append(f"{merke}: alternativer må være 2 til 4")
            else:
                for alternativ in alternativer:
                    for navn in ("id", "tekst", "konsekvens", "retning"):
                        if not alternativ.get(navn):
                            feil.append(f"{merke}: alternativ {alternativ.get('id', '?')} mangler {navn}")
                    if alternativ.get("retning") not in RETNINGER:
                        feil.append(f"{merke}: alternativ {alternativ.get('id', '?')} har ukjent retning")
        for kobling in virkning.get("datakobling") or []:
            if kobling.get("tjeneste") not in TJENESTER:
                feil.append(f"{merke}: datakobling mot ukjent tjeneste")
            if not kobling.get("effekt"):
                feil.append(f"{merke}: datakobling mangler effekt")

    neste = vri.get("neste") or []
    if not isinstance(neste, list):
        feil.append(f"{merke}: neste må være en liste")
    elif kjente is not None:
        for peker in neste:
            if peker not in kjente:
                feil.append(f"{merke}: neste peker på ukjent vri «{peker}»")

    return feil


def _trekning(dato: date, vri_id: str) -> float:
    """Deterministisk tall mellom 0 og 1. Samme dato og samme vri gir samme tall, hver gang."""
    raa = hashlib.sha256(f"{dato.isoformat()}|{vri_id}".encode("utf-8")).digest()
    return int.from_bytes(raa[:8], "big") / 2 ** 64


def _tall(verdi) -> float | None:
    """Tall ut av en verdi som kan komme som 2.5, «2,5 mm» eller «2.5»."""
    if verdi is None or isinstance(verdi, bool):
        return None
    if isinstance(verdi, (int, float)):
        return float(verdi)
    tall = ""
    for tegn in str(verdi).replace(",", ".").strip():
        if tegn.isdigit() or tegn in ".-":
            tall += tegn
        elif tall:
            break
    try:
        return float(tall)
    except ValueError:
        return None


def _data_holder(utloser: dict, forhold: dict | None) -> bool:
    """Sann når tjenesten svarte, og verdien er på den siden av grensen vrien krever."""
    opplysning = (forhold or {}).get(utloser.get("tjeneste"))
    if opplysning is None or not getattr(opplysning, "ok", False):
        return False
    over, under = utloser.get("over"), utloser.get("under")
    if over is None and under is None:
        return True
    verdi = _tall(getattr(opplysning, "verdi", None))
    if verdi is None:
        return False
    return (over is None or verdi > over) and (under is None or verdi < under)


def aktuell(vri: dict, dato: date, dagnummer: int, forhold: dict | None = None,
            forrige_retning: str | None = None) -> bool:
    """Kan denne vrien treffe denne dagen, gitt dagen, dataene og hva kvelden før endte med?"""
    if dagnummer not in (vri.get("dager") or []):
        return False
    utloser = vri.get("utloser") or {}
    type_ = utloser.get("type")
    if type_ == "apning":
        return True
    if type_ == "tilfeldig":
        return _trekning(dato, str(vri.get("id"))) < float(utloser.get("sannsynlighet") or 0.0)
    if type_ == "stemme":
        return forrige_retning is not None and forrige_retning == utloser.get("retning")
    if type_ == "data":
        return _data_holder(utloser, forhold)
    return False


def _rekkefolge(dato: date, vri: dict) -> tuple:
    """Åpninger først, de er skrevet for dagen. Ellers avgjør trekningen, som er lik hver gang."""
    return (0 if (vri.get("utloser") or {}).get("type") == "apning" else 1,
            _trekning(dato, str(vri.get("id"))))


def _brukte(lager) -> set[str]:
    try:
        return {str(rad.get("id")) for rad in lager.skann(TABELL, SESONG) if rad.get("id")}
    except Exception:  # lagring skal aldri stoppe kvelden
        logger.warning("Kunne ikke lese brukte vrier", exc_info=True)
        return set()


def velg(dato: date, dagnummer: int, forhold: dict | None = None,
         forrige_retning: str | None = None, lager=None) -> dict | None:
    """Vrien for denne datoen, eller None hvis ingen treffer.

    Valget lagres første gang det gjøres, så siden viser det samme hele kvelden selv om været
    eller strømprisen endrer seg underveis.
    """
    alle_vrier = alle()
    if lager is not None:
        lagret = lager.hent(TABELL, dato.isoformat(), VALGT)
        if lagret and lagret.get("id"):
            funnet = next((v for v in alle_vrier if v.get("id") == lagret["id"]), None)
            if funnet:
                return funnet

    brukte = _brukte(lager) if lager is not None else set()
    kandidater = [v for v in alle_vrier
                  if v.get("id") not in brukte and aktuell(v, dato, dagnummer, forhold, forrige_retning)]
    if not kandidater:
        return None
    valgt = sorted(kandidater, key=lambda v: _rekkefolge(dato, v))[0]

    if lager is not None:
        try:
            lager.sett(TABELL, dato.isoformat(), VALGT, {"id": valgt["id"], "tittel": valgt.get("tittel", "")})
            lager.sett(TABELL, SESONG, str(valgt["id"]), {"id": valgt["id"], "dato": dato.isoformat()})
        except Exception:  # lagring skal aldri stoppe kvelden
            logger.warning("Kunne ikke lagre vrien for %s", dato.isoformat(), exc_info=True)
    return valgt


def som_json(vri: dict) -> dict:
    """Vrien slik siden og API-et ser den. Husreglene røres ikke: de kjøres som før."""
    virkning = vri.get("virkning") or {}
    return {
        "id": vri.get("id"),
        "tittel": vri.get("tittel"),
        "tema": vri.get("tema"),
        "alvor": vri.get("alvor"),
        "fortelling": vri.get("fortelling"),
        "provenans": vri.get("provenans"),
        "sporsmal": virkning.get("sporsmal"),
        "alternativer": virkning.get("alternativer") or [],
        "datakobling": virkning.get("datakobling") or [],
        "utloser": vri.get("utloser") or {},
    }
