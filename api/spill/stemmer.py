"""Stemmer: én per nettleser per beslutning, låst før telling, skjult til 18:30.

Stemmen lagres med en kommitment, en hash av nonce, beslutning, alternativ og klient, og kan
ikke endres etter at den er avgitt. Det er hele poenget med å stemme i stedet for å endre
historien direkte.

Vinduet er alltid åpent for én kveld om gangen: det åpner når kvelden før er talt, og stenger når
kvelden selv telles. Klokka 16:00 var en åpningstid bare fordi noen måtte velge en; den er borte.
"""

from __future__ import annotations

import hashlib
from datetime import date, datetime, timedelta

from . import konfig as konfig_modul
from .lager import Lager

STEMMER = "stemmer"
IDEMPOTENS = "idempotens"
DAGSSTATUS = "dagsstatus"


class StemmeFeil(Exception):
    def __init__(self, melding: str, status: int = 400) -> None:
        super().__init__(melding)
        self.status = status


def _hash(tekst: str) -> str:
    return hashlib.sha256(tekst.encode("utf-8")).hexdigest()


def kommitment(nonce: str, beslutning: str, alternativ: str, klient: str) -> str:
    return _hash("|".join((nonce, beslutning, alternativ, klient)))


def vindu(konf, dato: date) -> tuple[datetime, datetime]:
    """Stemmevinduet for en kveld: fra kvelden før ble talt, til kvelden selv telles.

    Det er dette som gjør stemmen alltid tilgjengelig. Det finnes ikke et tidsrom der ingen kveld
    kan stemmes: i det sekundet kvelden er talt, åpner vinduet for den neste. En kveld varer fra
    18:30 dagen før til 18:30 dagen selv, og det er den eneste regelen.
    """
    return (konfig_modul.klokke(dato - timedelta(days=1), konf.stemmer_telles),
            konfig_modul.klokke(dato, konf.stemmer_telles))


def er_aapen(konf, dato: date, naa=None) -> bool:
    naa = naa or konfig_modul.naa()
    aapner, stenger = vindu(konf, dato)
    return aapner <= naa < stenger


def er_talt(konf, dato: date, naa=None) -> bool:
    naa = naa or konfig_modul.naa()
    return naa >= konfig_modul.klokke(dato, konf.stemmer_telles)


def stem(lager: Lager, konf, dato: date, beslutning: str, alternativ: str,
         klient: str, nonce: str, gyldige: list[str], naa=None, simulert: bool = False) -> dict:
    """Legger en stemme. `simulert` merker raden, så en bot aldri kan forveksles med et menneske."""
    if er_talt(konf, dato, naa):
        raise StemmeFeil("Stemmingen er talt klokka " + konf.stemmer_telles +
                         ". Stemmevinduet for neste kveld er åpent.", 409)
    if not er_aapen(konf, dato, naa):
        raise StemmeFeil("Stemmevinduet for denne kvelden åpner når kvelden før er talt, klokka "
                         + konf.stemmer_telles + ".", 409)
    from . import kontroll  # importert her, siden kontroll selv bruker stemmer

    if kontroll.stengt(lager, dato):
        raise StemmeFeil("Stemmingen er stengt for i kveld", 409)
    if alternativ not in gyldige:
        raise StemmeFeil("Ukjent alternativ", 400)
    if not klient or len(klient) < 8:
        raise StemmeFeil("Mangler klient-id", 400)
    if not nonce or len(nonce) < 8:
        raise StemmeFeil("Mangler nonce", 400)

    pk = dato.isoformat()
    rk = f"{beslutning}:{_hash(klient)[:32]}"
    finnes = lager.hent(STEMMER, pk, rk)
    if finnes:
        if finnes.get("alternativ") == alternativ:
            return {"ok": True, "kommitment": finnes.get("kommitment", ""), "gjentatt": True}
        raise StemmeFeil("Du har allerede stemt i denne beslutningen", 409)

    kommit = kommitment(nonce, beslutning, alternativ, klient)
    rad = {"alternativ": alternativ, "kommitment": kommit,
           "beslutning": beslutning, "klient": _hash(klient)[:32]}
    if simulert:
        rad["simulert"] = True
    lager.sett(STEMMER, pk, rk, rad)
    lager.sett(IDEMPOTENS, pk, kommit[:40], {"beslutning": beslutning, "alternativ": alternativ})
    return {"ok": True, "kommitment": kommit, "gjentatt": False}


# Noekler som bare hoerer hjemme i admin, aldri i det besoekende ser.
SIMULERTE_NOKLER = ("simulert_antall", "simulerte_skjult")


def offentlig(telling: dict) -> dict:
    """Tellingen uten noeklene som roeper at noe er simulert. Admin kan se dem, ikke besoekende."""
    return {n: v for n, v in telling.items() if n not in SIMULERTE_NOKLER}


def telling(lager: Lager, dato: date, beslutning: str, alternativer: list[dict], konf=None) -> dict:
    """Teller stemmene. Simulerte stemmer er merket, og holdes utenfor når konfigurasjonen sier det.

    `SPILL_SIMULERTE_STEMMER` er `skjul` som standard, så et menneske aldri ser påfunnne tall som ekte.
    Står den på `tell`, teller de med, men `simulert_antall` sier fortsatt hvor mange de er.
    """
    pk = dato.isoformat()
    skjul = getattr(konf, "simulerte_stemmer", "skjul") == "skjul"
    retninger = {a["id"]: a.get("retning", a["id"]) for a in alternativer}
    antall: dict[str, int] = {a["id"]: 0 for a in alternativer}
    totalt = 0
    simulert_i_tellingen = 0
    skjulte = 0
    for rad in lager.skann(STEMMER, pk):
        if rad.get("beslutning") != beslutning:
            continue
        valg = rad.get("alternativ")
        if valg not in antall:
            continue
        if rad.get("simulert"):
            if skjul:
                skjulte += 1
                continue
            simulert_i_tellingen += 1
        antall[valg] += 1
        totalt += 1
    fordeling = {k: (v / totalt if totalt else 0.0) for k, v in antall.items()}
    per_retning: dict[str, float] = {}
    for alternativ_id, retning in retninger.items():
        per_retning[retning] = per_retning.get(retning, 0.0) + fordeling.get(alternativ_id, 0.0)
    vinner = max(per_retning.items(), key=lambda par: par[1])[0] if per_retning else None
    return {"antall": totalt, "fordeling": fordeling, "retninger": per_retning,
            "vinner_retning": vinner, "fordeling_antall": antall,
            "simulert_antall": simulert_i_tellingen, "simulerte_skjult": skjulte}


def dybde(lager: Lager, dato: date, retning: str, dager: list[dict]) -> int:
    """Hvor mange tidligere dager denne retningen har vunnet. Regelen er publisert."""
    antall = 0
    for rad in dager:
        if rad["dato"] >= dato.isoformat():
            break
        status = lager.hent(DAGSSTATUS, rad["dato"], "vinner")
        if status and status.get("retning") == retning:
            antall += 1
    return antall
