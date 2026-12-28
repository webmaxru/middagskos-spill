"""Admin: tallene bak spillet, for den som har nøkkelen.

Siden er ikke for besøkende. Nøkkelen ligger i en app-innstilling, aldri i repoet, og sammenlignes
i konstant tid. Er nøkkelen ikke satt, er panelet av.
"""

from __future__ import annotations

import hmac
from datetime import date

from . import bruk, dager as dager_modul, stemmer


def autorisert(konf, nokkel: str | None) -> bool:
    """Sann bare når nøkkelen er satt og den som spør oppgir den samme."""
    forventet = (getattr(konf, "admin_nokkel", "") or "").strip()
    if not forventet:
        return False
    return hmac.compare_digest(forventet.encode("utf-8"), (nokkel or "").strip().encode("utf-8"))


def _stemmer(lager, konf, dato: date, innhold: dict) -> dict:
    """Stemmene per beslutning, med alternativenes tekst og ikke bare id-ene."""
    ut = {}
    for beslutning in innhold.get("beslutninger") or []:
        alternativer = beslutning.get("alternativer") or []
        telling = stemmer.telling(lager, dato, beslutning["id"], alternativer, konf)
        andel = telling.get("fordeling") or {}
        antall = telling.get("fordeling_antall") or {}
        ut[beslutning["id"]] = {
            "tittel": beslutning.get("tittel", beslutning["id"]),
            "antall": telling.get("antall", 0),
            "simulert_antall": telling.get("simulert_antall", 0),
            "simulerte_skjult": telling.get("simulerte_skjult", 0),
            "talt": stemmer.er_talt(konf, dato),
            "fordeling": [
                {"id": alternativ["id"], "tekst": alternativ.get("tekst", alternativ["id"]),
                 "andel": round(andel.get(alternativ["id"], 0.0), 4),
                 "antall": antall.get(alternativ["id"], 0)}
                for alternativ in alternativer
            ],
        }
    return ut


def _vrier(lager, dato: date) -> dict:
    try:
        valgt = lager.hent("vrier", dato.isoformat(), "valgt")
    except Exception:
        valgt = None
    try:
        brukte = [rad.get("id") for rad in lager.skann("vrier", "sesong") if rad.get("id")]
    except Exception:
        brukte = []
    return {"valgt": valgt, "brukt": sorted(brukte)}


def svar(lager, konf, dato: date, nokkel: str | None) -> tuple[int, dict]:
    """Svarene panelet trenger, eller 401 når nøkkelen mangler eller er feil."""
    if not autorisert(konf, nokkel):
        return 401, {"feil": "Feil eller manglende nøkkel."}

    dag = dager_modul.dagens(dato)
    tall = bruk.oppsummer(lager, dato)
    return 200, {
        "dato": dato.isoformat(),
        "dag": {"nr": dag.nr, "navn": dag.navn, "tittel": dag.tittel},
        "motor": {"leverandor": konf.ki_leverandor, "deployment": konf.foundry_deployment,
                  "modell": "Microsoft-Decision-1.1"},
        "bruk": {**tall, "kostnad": bruk.kostnad(tall, konf)},
        "stemmer": _stemmer(lager, konf, dato, dag.innhold),
        "vrier": _vrier(lager, dato),
        "pris": {"inn_per_1000": getattr(konf, "pris_inn_per_1000", 0.0),
                 "ut_per_1000": getattr(konf, "pris_ut_per_1000", 0.0),
                 "valuta": getattr(konf, "pris_valuta", "USD")},
    }
