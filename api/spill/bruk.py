"""Bruk: hva kvelden kostet i kall, tokens og tid. Én rad per kall, aldri en teller som skrives opp.

Tabellen er append-only med spilldatoen som partisjon. Det er valgt med vilje: en teller som skrives
opp hundre ganger om dagen mister oppdateringer når to kall kommer samtidig, og samler all skriving på
samme rad. En tapt rad her koster én regnskapslinje, ikke kvelden.

Skrivingen er best-effort. Feiler den, logges det og kallet går videre: regnskap skal aldri kunne ta
ned en middag.
"""

from __future__ import annotations

import logging
import time
import uuid
from datetime import date

logger = logging.getLogger(__name__)

TABELL = "bruk"
TYPER = ("modell", "vaer", "prisindeks", "ferje", "epost")


def registrer(lager, dato: date | None, type_: str, *, ok: bool = True, varighet_ms: int = 0,
              inn_tokens: int = 0, ut_tokens: int = 0, modell: str = "", feil: str = "",
              beslutning: str = "") -> None:
    """Noterer ett kall. Gjør ingenting uten lagring, og kaster aldri videre feil."""
    if lager is None or type_ not in TYPER:
        return
    pk = (dato or date.today()).isoformat()
    naa = time.time()
    rk = f"{type_}-{int(naa * 1000)}-{uuid.uuid4().hex[:6]}"
    rad = {"type": type_, "ok": bool(ok), "varighet_ms": int(varighet_ms),
           "inn_tokens": int(inn_tokens), "ut_tokens": int(ut_tokens), "modell": modell,
           "feil": feil, "beslutning": beslutning,
           "kl": time.strftime("%H:%M:%S", time.localtime(naa))}
    try:
        # Skrivingen lager tabellen selv om den mangler, så regnskapet trenger ingen egen sikring.
        lager.sett(TABELL, pk, rk, rad)
    except Exception:  # regnskap skal aldri stoppe en middag
        logger.warning("Kunne ikke skrive bruksrad for %s", pk, exc_info=True)


def maaler(lager, dato: date | None, type_: str):
    """En liten funksjon data-laget kan kalle etter hvert nett-kall, uten aa kjenne lagringen."""
    def noter(ok: bool, varighet_ms: int = 0, feil: str = "") -> None:
        registrer(lager, dato, type_, ok=ok, varighet_ms=varighet_ms, feil=feil)
    return noter


def _tom(type_: str) -> dict:
    return {"type": type_, "kall": 0, "feil": 0, "inn_tokens": 0, "ut_tokens": 0,
            "varighet_ms": 0, "varighet_ms_maks": 0}


def oppsummer(lager, dato: date) -> dict:
    """Dagens tall, summert fra radene. Billig: en dags partisjon er noen hundre rader."""
    try:
        rader = lager.skann(TABELL, dato.isoformat()) if lager is not None else []
    except Exception:  # regnskap skal aldri stoppe en middag
        logger.warning("Kunne ikke lese bruk for %s", dato.isoformat(), exc_info=True)
        rader = []

    per_type = {type_: _tom(type_) for type_ in TYPER}
    for rad in rader:
        type_ = rad.get("type")
        if type_ not in per_type:
            continue
        tall = per_type[type_]
        tall["kall"] += 1
        if not rad.get("ok", True):
            tall["feil"] += 1
        tall["inn_tokens"] += int(rad.get("inn_tokens") or 0)
        tall["ut_tokens"] += int(rad.get("ut_tokens") or 0)
        varighet = int(rad.get("varighet_ms") or 0)
        tall["varighet_ms"] += varighet
        tall["varighet_ms_maks"] = max(tall["varighet_ms_maks"], varighet)

    for tall in per_type.values():
        tall["varighet_ms_snitt"] = round(tall["varighet_ms"] / tall["kall"]) if tall["kall"] else 0

    return {
        "dato": dato.isoformat(),
        "kall": sum(t["kall"] for t in per_type.values()),
        "feil": sum(t["feil"] for t in per_type.values()),
        "inn_tokens": sum(t["inn_tokens"] for t in per_type.values()),
        "ut_tokens": sum(t["ut_tokens"] for t in per_type.values()),
        "per_type": per_type,
    }


def kostnad(oppsummert: dict, konf) -> dict:
    """Hva tokens koster, hvis prisen er satt. Er den ikke satt, sier svaret det i stedet for å gjette."""
    inn = float(getattr(konf, "pris_inn_per_1000", 0.0) or 0.0)
    ut = float(getattr(konf, "pris_ut_per_1000", 0.0) or 0.0)
    if inn <= 0 and ut <= 0:
        return {"satt": False, "belop": None, "valuta": getattr(konf, "pris_valuta", "USD"),
                "merknad": "Pris per 1000 tokens er ikke satt, så kostnaden er ikke regnet ut."}
    belop = (oppsummert.get("inn_tokens", 0) / 1000) * inn + (oppsummert.get("ut_tokens", 0) / 1000) * ut
    return {"satt": True, "belop": round(belop, 4), "valuta": getattr(konf, "pris_valuta", "USD"),
            "merknad": ""}
