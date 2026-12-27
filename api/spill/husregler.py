"""Harde husregler og den publiserte husvekten.

Reglene kjorer for modellen og kan avvise et alternativ helt. Husvekten er det
deterministiske reserveengine som brukes naar modellen ikke svarer, eller naar den
gir en flat fordeling. Begge er versjonerte og staar i provenanskortet.
"""

from __future__ import annotations

from dataclasses import dataclass

HUSVEKTER_VERSJON = "2027.1"


@dataclass(frozen=True)
class Avvist:
    id: str
    tekst: str
    grunn: str
    regel: str


def _allergen(alternativ: dict, husstand: dict, forhold: dict | None = None) -> str | None:
    egne = {a.lower() for a in alternativ.get("allergener") or []}
    husets = {a.lower() for a in husstand.get("allergi") or []}
    felles = sorted(egne & husets)
    if felles:
        return f"H01: inneholder {', '.join(felles)}, som huset ikke tåler"
    return None


def _budsjett(alternativ: dict, husstand: dict, forhold: dict | None = None) -> str | None:
    pris = alternativ.get("pris_kr")
    tak = husstand.get("budsjett_kr")
    if pris is not None and tak is not None and pris > tak:
        return f"H02: koster {pris} kr, over dagens tak på {tak} kr"
    return None


def _reise(alternativ: dict, husstand: dict, forhold: dict | None = None) -> str | None:
    """Reise er ikke et hardt nei. Gjesten kommer senere, og bordet maa vite det."""
    return None


REGLER = (
    ("H01", "Ingen i huset skal få noe de ikke tåler.", _allergen),
    ("H02", "Middagen skal holde seg innenfor dagens budsjett.", _budsjett),
    ("H03", "Gjesten skal kunne komme seg hjem etter middag.", _reise),
)


def vurder(alternativer: list[dict], husstand: dict, forhold: dict | None = None) -> tuple[list[dict], list[Avvist]]:
    godkjente: list[dict] = []
    avviste: list[Avvist] = []
    for alternativ in alternativer:
        grunn = None
        regel = ""
        for regel_id, _tekst, sjekk in REGLER:
            grunn = sjekk(alternativ, husstand, forhold or {})
            if grunn:
                regel = regel_id
                break
        if grunn:
            avviste.append(Avvist(alternativ["id"], alternativ.get("tekst", ""), grunn, regel))
        else:
            godkjente.append(alternativ)
    return godkjente, avviste


def husvekt(alternativ: dict, husstand: dict, forhold: dict | None = None) -> float:
    """0 til 1. Publisert og versjonert, ikke en skjult heuristikk."""
    forhold = forhold or {}
    vekt = 0.5
    if alternativ.get("reise") and forhold.get("gjest_sein"):
        vekt -= 0.15
    if alternativ.get("rester"):
        vekt += 0.10
    liker = {t.lower() for t in husstand.get("liker") or []}
    if liker & {t.lower() for t in alternativ.get("smak") or []}:
        vekt += 0.05
    if alternativ.get("pris_kr") is not None and husstand.get("budsjett_kr"):
        andel = alternativ["pris_kr"] / max(1, husstand["budsjett_kr"])
        vekt += (0.5 - min(1.0, andel)) * 0.10
    return round(min(1.0, max(0.0, vekt)), 3)
