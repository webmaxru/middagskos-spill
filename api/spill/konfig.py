"""Konfigurasjon, lest fra miljøvariabler på serveren.

Ingen hemmelighet og ingen adresse skal finnes i nettleserkoden. Modellen kalles bare herfra,
med administrert identitet naar den er tilgjengelig.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

TIDSSONE = ZoneInfo("Europe/Oslo")


@dataclass(frozen=True)
class Konfig:
    ki_leverandor: str = "mock"          # azure | mock
    foundry_endepunkt: str = ""
    foundry_deployment: str = "dep-decision-1"
    foundry_nokkel: str = ""
    lagringskonto: str = ""
    kontakt: str = "salnikov@gmail.com"
    stemmer_telles: str = "18:30"           # da telles stemmene, og vinduet for neste kveld aapner
    vri_klokke: str = "18:00"               # da slaar kveldens vri inn, og vises for foerste gang
    simulerte_stemmer: str = "skjul"     # skjul | tell
    tidsavbrudd_s: float = 8.0
    maks_modellkall_per_dogn: int = 400
    pris_inn_per_1000: float = 0.0       # 0 = ikke satt; admin sier det i stedet for å gjette
    pris_ut_per_1000: float = 0.0
    pris_valuta: str = "USD"
    admin_nokkel: str = ""               # tom = panelet er av
    epost_endepunkt: str = ""            # ACS-endepunktet, fra malen
    epost_avsender: str = ""             # verifisert avsenderadresse
    epost_hemmelighet: str = ""          # brukes til aa utlede bekreft- og avmeldingslenker
    epost_paminnelse: str = "18:45"      # naar brevet om kvelden gaar ut, etter tellingen klokka 18:30
    epost_maks_dag: int = 200
    epost_maks_time: int = 30
    nettsted: str = "https://middagskos.no"
    api_rot: str = ""                    # adressen API-et svarer paa, med /api: den lenkene peker paa

    @property
    def kan_sende_epost(self) -> bool:
        """Aapen bare naar alt som trengs finnes, ogsaa adressen lenkene skal peke paa.

        Uten den adressen ville bekreftelsen gaa ut med en lenke ingen faar brukt, og en paamelding
        som ikke kan bekreftes er verre enn en paamelding som ikke er aapen.
        """
        return bool(self.epost_endepunkt and self.epost_avsender and self.epost_hemmelighet
                    and self.api_rot)

    @property
    def bruker_modell(self) -> bool:
        return self.ki_leverandor == "azure" and bool(self.foundry_endepunkt)


def _desimal(verdi: str | None, standard: float) -> float:
    try:
        return float(verdi) if verdi not in (None, "") else standard
    except (TypeError, ValueError):
        return standard


def _tall(verdi: str, standard: int) -> int:
    try:
        return int(verdi)
    except (TypeError, ValueError):
        return standard


def _api_rot() -> str:
    """Adressen API-et svarer paa, slik den skal staa i lenkene i e-posten.

    Uten konfigurasjon er det funksjonsappens eget vertsnavn: WEBSITE_HOSTNAME finnes i Azure og
    settes ogsaa av Functions Core Tools lokalt, saa standarden virker begge steder uten en
    innstilling. SPILL_API_BASE overstyrer den, for et eget domene som api.middagskos.no.
    """
    egen = (os.environ.get("SPILL_API_BASE") or "").strip()
    if egen:
        return egen.rstrip("/")
    vert = (os.environ.get("WEBSITE_HOSTNAME") or "").strip().strip("/")
    return f"https://{vert}/api" if vert else ""


def fra_miljo() -> Konfig:
    return Konfig(
        ki_leverandor=(os.environ.get("SPILL_KI_LEVERANDOR") or "mock").strip().lower(),
        foundry_endepunkt=(os.environ.get("SPILL_FOUNDRY_ENDPOINT") or "").rstrip("/"),
        foundry_deployment=(os.environ.get("SPILL_FOUNDRY_DEPLOYMENT") or "dep-decision-1").strip(),
        foundry_nokkel=os.environ.get("SPILL_FOUNDRY_NOKKEL") or "",
        lagringskonto=(os.environ.get("SPILL_LAGRING_KONTO") or "").strip(),
        kontakt=(os.environ.get("SPILL_KONTAKT") or "salnikov@gmail.com").strip(),
        stemmer_telles=os.environ.get("SPILL_STEMMER_TELLES") or "18:30",
        vri_klokke=(os.environ.get("SPILL_VRI_KLOKKE") or "18:00").strip(),
        simulerte_stemmer=(os.environ.get("SPILL_SIMULERTE_STEMMER") or "skjul").strip().lower(),
        tidsavbrudd_s=float(_tall(os.environ.get("SPILL_TIDSAVBRUDD", "8"), 8)),
        maks_modellkall_per_dogn=_tall(os.environ.get("SPILL_MAKS_MODELLKALL", "400"), 400),
        pris_inn_per_1000=_desimal(os.environ.get("SPILL_PRIS_INN_PER_1000"), 0.0),
        pris_ut_per_1000=_desimal(os.environ.get("SPILL_PRIS_UT_PER_1000"), 0.0),
        pris_valuta=(os.environ.get("SPILL_PRIS_VALUTA") or "USD").strip().upper(),
        admin_nokkel=os.environ.get("SPILL_ADMIN_NOKKEL") or "",
        epost_endepunkt=(os.environ.get("SPILL_EPOST_ENDPOINT") or "").rstrip("/"),
        epost_avsender=(os.environ.get("SPILL_EPOST_AVSENDER") or "").strip(),
        epost_hemmelighet=os.environ.get("SPILL_EPOST_HEMMELIGHET") or "",
        epost_paminnelse=(os.environ.get("SPILL_EPOST_PAMINNELSE") or "18:45").strip(),
        epost_maks_dag=_tall(os.environ.get("SPILL_EPOST_MAKS_DAG", "200"), 200),
        epost_maks_time=_tall(os.environ.get("SPILL_EPOST_MAKS_TIME", "30"), 30),
        nettsted=(os.environ.get("SPILL_NETTSTED") or "https://middagskos.no").rstrip("/"),
        api_rot=_api_rot(),
    )


def naa() -> datetime:
    return datetime.now(TIDSSONE)


def klokke(dato: date, tid: str) -> datetime:
    """«18:30» paa en gitt dato, i norsk tid. Haandterer sommer- og vintertid selv."""
    timer, minutter = (int(del_) for del_ in tid.split(":"))
    return datetime.combine(dato, time(timer, minutter), tzinfo=TIDSSONE)
