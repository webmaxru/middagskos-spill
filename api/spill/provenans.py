"""Provenans: hvorfor et alternativ staar der det staar.

Reglene er harde, fordi kortet er produktet:

* en datakilde uten verdi, tidsstempel og tjenestenavn vises ikke,
* en modellarsak viser spoersmaalet ordrett og sannsynligheten, aldri en parafrase,
* en folkearsak vises bare naar stemmene faktisk er talt,
* krediteringen kommer fra tjenesteregisteret, ikke fra teksten.
"""

from __future__ import annotations

KREDITERING = {
    "met": "Data fra MET Norway (NLOD og CC BY 4.0)",
    "entur": "Data fra Entur (NLOD)",
    "ssb": "Kilde: SSB (CC BY 4.0)",
    "matvaretabellen": "Matvaretabellen 2026. Mattilsynet. (CC BY 4.0)",
    "vegvesen": "Data fra Statens vegvesen (NLOD)",
    "nve": "Varsler fra NVE og varsom.no",
    "kartverket": "© Kartverket (CC BY 4.0)",
}

BAND = ((0.70, "høy"), (0.40, "middels"), (0.0, "lav"))


def band(sannsynlighet: float, skala: int = 1) -> str:
    andel = sannsynlighet / skala if skala > 1 else sannsynlighet
    for grense, navn in BAND:
        if andel >= grense:
            return navn
    return "lav"


def datakilde(tjeneste: str, verdi, enhet: str, sett: str, effekt: str, regel: str | None = None) -> dict | None:
    if verdi in (None, "", "Ukjent") or not sett:
        return None
    aarsak = {
        "kind": "data",
        "service": tjeneste,
        "value": verdi,
        "unit": enhet,
        "observed_at": sett,
        "effect": effekt,
        "credit": KREDITERING.get(tjeneste, ""),
    }
    if regel:
        aarsak["rule"] = regel
    return aarsak


def modellarsak(sporsmal: str, type_: str, sannsynlighet: float, deployment: str,
                kriterier: list[str] | None = None) -> dict:
    skala = len(kriterier) if kriterier else 1
    # «deployment» står bevisst ikke her: dette er offentlig JSON, og hvilken motor som svarte
    # er bare admin sitt bevis. Spørsmålet, svaret og båndet er det besøkende skal kunne se.
    aarsak = {
        "kind": "model",
        "question": sporsmal,
        "type": type_,
        "probability": round(float(sannsynlighet), 3),
        "band": band(float(sannsynlighet), skala),
    }
    if kriterier:
        aarsak["scale"] = len(kriterier)
    return aarsak


def folkearsak(antall: int, andel: float, dybde: int | None = None) -> dict:
    aarsak = {"kind": "crowd", "votes": antall, "share": round(float(andel), 3)}
    if dybde is not None:
        aarsak["depth"] = dybde
    return aarsak


def record(beslutning: str, alternativ: str, aarsaker: list[dict | None],
           merknad: str | None = None) -> dict:
    rene = [a for a in aarsaker if a]
    krediteringer = sorted({a["credit"] for a in rene if a.get("credit")})
    data = {
        "decision_id": beslutning,
        "option_id": alternativ,
        "causes": rene,
        "credits": krediteringer,
    }
    if merknad:
        data["note"] = merknad
    return data
