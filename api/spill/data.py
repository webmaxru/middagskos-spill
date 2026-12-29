"""Datahenting fra norske åpne tjenester, med bufring og en skrevet fallback per tjeneste.

Hver henting returnerer et Forhold. Er tjenesten nede, er svaret «Ukjent» uten verdi og uten
tidsstempel, og provenanskortet viser da at verdien mangler i stedet for å finne på en.
Ingen kall gjøres fra nettleseren, og alle kall har en User-Agent med kontaktadresse.
"""

from __future__ import annotations

import json
import time
import urllib.request
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path

from . import bruk

BUFFER_SEKUNDER = 3600
SNAPSHOT = Path(__file__).parent / "data" / "matvaretabellen-utdrag.json"


@dataclass
class Forhold:
    navn: str
    tjeneste: str
    verdi: str = "Ukjent"
    enhet: str = ""
    sett: str = ""
    ok: bool = False
    raa: dict = field(default_factory=dict)

    def som_json(self) -> dict:
        return {"navn": self.navn, "verdi": self.verdi, "enhet": self.enhet,
                "tjeneste": self.tjeneste, "sett": self.sett, "ok": self.ok}


_buffer: dict[str, tuple[float, Forhold]] = {}


def _naa_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _hent_json(url: str, kontakt: str, tidsavbrudd: float, data: bytes | None = None,
               hoder: dict | None = None, maal=None) -> dict:
    """Ett nett-kall. `maal` faar vite at kallet skjedde, hvor lenge det tok og om det feilet."""
    alle_hoder = {"User-Agent": f"middagskos-spill/0.1 {kontakt}", "Accept": "application/json"}
    if data is not None:
        alle_hoder["Content-Type"] = "application/json"
    alle_hoder.update(hoder or {})
    foresporsel = urllib.request.Request(url, data=data, headers=alle_hoder,
                                         method="POST" if data is not None else "GET")
    start = time.monotonic()
    try:
        with urllib.request.urlopen(foresporsel, timeout=tidsavbrudd) as svar:
            innhold = json.loads(svar.read().decode("utf-8"))
    except Exception as feil:
        if maal is not None:
            maal(False, int((time.monotonic() - start) * 1000), type(feil).__name__)
        raise
    if maal is not None:
        maal(True, int((time.monotonic() - start) * 1000))
    return innhold


def _bufret(noekkel: str, bygg) -> Forhold:
    naa = time.monotonic()
    treff = _buffer.get(noekkel)
    if treff and naa - treff[0] < BUFFER_SEKUNDER:
        return treff[1]
    forhold = bygg()
    _buffer[noekkel] = (naa, forhold)
    return forhold


def vaer(sted: dict, konfig, maal=None) -> Forhold:
    """MET Locationforecast, kompakt. Vind, temperatur og nedbør neste time."""

    def bygg() -> Forhold:
        lat = round(float(sted["lat"]), 4)
        lon = round(float(sted["lon"]), 4)
        url = f"https://api.met.no/weatherapi/locationforecast/2.0/compact?lat={lat}&lon={lon}"
        try:
            data = _hent_json(url, konfig.kontakt, konfig.tidsavbrudd_s, maal=maal)
            serie = (data.get("properties") or {}).get("timeseries") or []
            foerste = serie[0]
            detaljer = foerste["data"]["instant"]["details"]
            nedbor = ((foerste["data"].get("next_1_hours") or {}).get("details") or {}).get("precipitation_amount")
            vind = detaljer.get("wind_speed")
            temp = detaljer.get("air_temperature")
            deler = []
            if vind is not None:
                deler.append(f"{vind:.1f} m/s".replace(".", ","))
            if temp is not None:
                deler.append(f"{temp:.1f} grader".replace(".", ","))
            if nedbor is not None:
                deler.append(f"{nedbor:.1f} mm neste time".replace(".", ","))
            return Forhold("vaer", "met", ", ".join(deler) or "Ukjent", "", _naa_iso(), bool(deler),
                           {"tid": foerste.get("time")})
        except Exception:
            return Forhold("vaer", "met")

    return _bufret("vaer:" + json.dumps(sted, sort_keys=True), bygg)


def prisindeks(konfig, maal=None) -> Forhold:
    """SSB, tabell 03013: tolvmånedersendring for matvarer og alkoholfrie drikkevarer."""

    def bygg() -> Forhold:
        url = "https://data.ssb.no/api/v0/no/table/03013"
        spoersmaal = {
            "query": [
                {"code": "Konsumgrp", "selection": {"filter": "item", "values": ["01"]}},
                {"code": "ContentsCode", "selection": {"filter": "item", "values": ["Tolvmanedersendring"]}},
                {"code": "Tid", "selection": {"filter": "top", "values": ["1"]}},
            ],
            "response": {"format": "json-stat2"},
        }
        try:
            data = _hent_json(url, konfig.kontakt, konfig.tidsavbrudd_s, maal=maal,
                              data=json.dumps(spoersmaal).encode("utf-8"))
            verdier = data.get("value") or []
            if not verdier or verdier[0] is None:
                return Forhold("prisindeks", "ssb")
            tid = ((data.get("dimension") or {}).get("Tid") or {}).get("category") or {}
            etiketter = tid.get("label") or {}
            maaned = next(iter(etiketter.values()), "")
            return Forhold("prisindeks", "ssb", f"{float(verdier[0]):+.1f} prosent".replace(".", ","),
                           f"siste tolv måneder, {maaned}", _naa_iso(), True, {"maaned": maaned})
        except Exception:
            return Forhold("prisindeks", "ssb")

    return _bufret("prisindeks", bygg)


def ferje(reise: dict, konfig, maal=None) -> Forhold:
    """Entur Journey Planner: kommer gjesten fram, og når.

    Entur har ikke noe «cancelled»-felt på Leg i v3. En avgang som er innstilt kommer tilbake
    uten forventet avgangstid, mens planlagt tid står der, og det er det vi leser.
    """

    def bygg() -> Forhold:
        url = "https://api.entur.io/journey-planner/v3/graphql"
        spoersmaal = """
        query Reise($fra: Location!, $til: Location!, $naar: DateTime) {
          trip(from: $fra, to: $til, dateTime: $naar, numTripPatterns: 1) {
            tripPatterns {
              expectedStartTime
              legs { mode aimedStartTime expectedStartTime realtime line { publicCode } }
            }
          }
        }
        """
        variabler = {"fra": {"coordinates": reise["fra"]}, "til": {"coordinates": reise["til"]},
                     "naar": reise.get("naar")}
        kropp = json.dumps({"query": spoersmaal, "variables": variabler}).encode("utf-8")
        try:
            data = _hent_json(url, konfig.kontakt, konfig.tidsavbrudd_s, data=kropp, maal=maal,
                              hoder={"ET-Client-Name": "webmaxru-middagskos-spill"})
            if data.get("errors"):
                return Forhold("ferje", "entur")
            monstre = (((data.get("data") or {}).get("trip") or {}).get("tripPatterns") or [])
            if not monstre:
                return Forhold("ferje", "entur")
            bein = monstre[0].get("legs") or []
            innstilt = any(b.get("aimedStartTime") and not b.get("expectedStartTime") for b in bein)
            start = monstre[0].get("expectedStartTime") or ""
            klokke = start[11:16] if len(start) >= 16 else ""
            if innstilt:
                return Forhold("ferje", "entur", "innstilt eller ukjent", "", _naa_iso(), True,
                               {"bein": len(bein)})
            if not klokke:
                return Forhold("ferje", "entur")
            return Forhold("ferje", "entur", f"{klokke} går", "", _naa_iso(), True, {"bein": len(bein)})
        except Exception:
            return Forhold("ferje", "entur")

    return _bufret("ferje:" + json.dumps(reise, sort_keys=True), bygg)


def matvaretabellen() -> dict:
    """Lokalt utdrag av Matvaretabellen. Hele datasettet hentes i en senere slice."""
    return json.loads(SNAPSHOT.read_text(encoding="utf-8"))


def allergen_kilde(allergen: str) -> Forhold:
    """Slår opp hvilke matvarer i utdraget som inneholder allergenet, med kilden og tiden."""
    try:
        snap = matvaretabellen()
    except Exception:
        return Forhold("allergen", "matvaretabellen")
    treff = sorted({v["navn"] for v in snap.get("matvarer", {}).values()
                    if allergen.lower() in {a.lower() for a in v.get("allergener") or []}})
    if not treff:
        return Forhold("allergen", "matvaretabellen")
    return Forhold("allergen", "matvaretabellen", f"{allergen} i {', '.join(treff[:3])}", "",
                   snap.get("hentet", ""), True, {"kreditering": snap.get("kreditering", "")})


def tjenester(dag: dict) -> list[str]:
    """Tjenestene denne dagen ber om, utledet av `data`-blokken og i den rekkefølgen de hentes.

    Én kilde for spørsmålet «hva henter denne kvelden?». Både hentingen og testen som holder
    innholdet i ørene bruker den: en kobling mot en tjeneste dagen ikke ber om, blir aldri hentet,
    og da står kortet med «kilden svarte ikke» om noe ingen har spurt.
    """
    data = dag.get("data") or {}
    ut: list[str] = []
    if data.get("sted"):
        ut.append("vaer")
    if data.get("prisindeks"):
        ut.append("prisindeks")
    if data.get("reise"):
        ut.append("ferje")
    return ut


def hent_forhold(dag: dict, konfig, lager=None, dato: date | None = None) -> dict[str, Forhold]:
    """Henter de tjenestene dagen ber om, og noterer hvert nett-kall som faktisk ble gjort.

    Bufrede svar noteres ikke: de er ingen kall til MET, SSB eller Entur, og skal ikke telles som en.
    """
    ut: dict[str, Forhold] = {}
    data = dag.get("data") or {}
    for tjeneste in tjenester(dag):
        if tjeneste == "vaer":
            ut["vaer"] = vaer(data["sted"], konfig, maal=bruk.maaler(lager, dato, "vaer"))
        elif tjeneste == "prisindeks":
            ut["prisindeks"] = prisindeks(konfig, maal=bruk.maaler(lager, dato, "prisindeks"))
        elif tjeneste == "ferje":
            ut["ferje"] = ferje(data["reise"], konfig, maal=bruk.maaler(lager, dato, "ferje"))
    return ut
