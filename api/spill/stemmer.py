"""Stemmer: én per nettleser per beslutning, låst før telling, skjult til 18:30.

Stemmen lagres med en kommitment, en hash av nonce, beslutning, alternativ og klient, og kan
ikke endres etter at den er avgitt. Det er hele poenget med å stemme i stedet for å endre
historien direkte.
"""

from __future__ import annotations

import hashlib
from datetime import date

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


def er_aapen(konf, dato: date, naa=None) -> bool:
    naa = naa or konfig_modul.naa()
    return naa >= konfig_modul.klokke(dato, konf.stemmer_aapner)


def er_talt(konf, dato: date, naa=None) -> bool:
    naa = naa or konfig_modul.naa()
    return naa >= konfig_modul.klokke(dato, konf.stemmer_telles)


def stem(lager: Lager, konf, dato: date, beslutning: str, alternativ: str,
         klient: str, nonce: str, gyldige: list[str], naa=None) -> dict:
    if not er_aapen(konf, dato, naa):
        raise StemmeFeil("Stemmingen åpner klokka " + konf.stemmer_aapner, 409)
    if er_talt(konf, dato, naa):
        raise StemmeFeil("Stemmingen er talt", 409)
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
    lager.sett(STEMMER, pk, rk, {"alternativ": alternativ, "kommitment": kommit,
                                 "beslutning": beslutning, "klient": _hash(klient)[:32]})
    lager.sett(IDEMPOTENS, pk, kommit[:40], {"beslutning": beslutning, "alternativ": alternativ})
    return {"ok": True, "kommitment": kommit, "gjentatt": False}


def telling(lager: Lager, dato: date, beslutning: str, alternativer: list[dict]) -> dict:
    pk = dato.isoformat()
    retninger = {a["id"]: a.get("retning", a["id"]) for a in alternativer}
    antall: dict[str, int] = {a["id"]: 0 for a in alternativer}
    totalt = 0
    for rad in lager.skann(STEMMER, pk):
        if rad.get("beslutning") != beslutning:
            continue
        valg = rad.get("alternativ")
        if valg in antall:
            antall[valg] += 1
            totalt += 1
    fordeling = {k: (v / totalt if totalt else 0.0) for k, v in antall.items()}
    per_retning: dict[str, float] = {}
    for alternativ_id, retning in retninger.items():
        per_retning[retning] = per_retning.get(retning, 0.0) + fordeling.get(alternativ_id, 0.0)
    vinner = max(per_retning.items(), key=lambda par: par[1])[0] if per_retning else None
    return {"antall": totalt, "fordeling": fordeling, "retninger": per_retning,
            "vinner_retning": vinner, "fordeling_antall": antall}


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
