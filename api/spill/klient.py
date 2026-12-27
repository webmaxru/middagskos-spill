"""Klient for Microsoft-Decision-1.1 i Foundry, med en deterministisk mock.

Forespoerselsesformen er den samme som verktøyet allerede bruker i produksjon:

    POST <endepunkt>/providers/microsoft/v1/systemone
    {"model": "<deployment>", "state": ..., "questions": {"<navn>": {"type": ..., ...}}}

og svaret har ``answers`` med ``noul``, ``score`` eller ``choice`` per spoersmaal.
``model`` er deploymentnavnet, ikke modellnavnet.
"""

from __future__ import annotations

import hashlib
import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

SCOPE = "https://cognitiveservices.azure.com/.default"


class ModellFeil(RuntimeError):
    """Modellen svarte ikke, eller svarte noe vi ikke kan bruke."""


@dataclass
class Svar:
    sannsynligheter: dict[str, float]
    modell: str
    input_tokens: int = 0
    output_tokens: int = 0
    varighet_s: float = 0.0
    raa: dict = field(default_factory=dict)
    foresporsel: dict = field(default_factory=dict)


class Beslutningsklient:
    navn = "ukjent"
    modell = ""

    def vurder(self, tilstand, sporsmal: dict[str, dict]) -> Svar:
        raise NotImplementedError


def _les_svar(data: dict, standard_modell: str, foresporsel: dict, varighet: float) -> Svar:
    sannsynligheter: dict[str, float] = {}
    for navn, svar in (data.get("answers") or {}).items():
        if not isinstance(svar, dict):
            continue
        if "noul" in svar:
            sannsynligheter[navn] = float(svar["noul"])
        elif "score" in svar:
            sannsynligheter[navn] = float(svar["score"])
        elif "choice" in svar:
            valgt = svar["choice"]
            if isinstance(valgt, dict):
                sannsynligheter[navn] = float(valgt.get("probability", 0.0))
    if not sannsynligheter:
        raise ModellFeil("Svaret inneholdt ingen brukbare svar.")
    bruk = data.get("usage") or {}
    return Svar(
        sannsynligheter=sannsynligheter,
        modell=str(data.get("model") or standard_modell),
        input_tokens=int(bruk.get("input_tokens", 0) or 0),
        output_tokens=int(bruk.get("output_tokens", 0) or 0),
        varighet_s=varighet,
        raa=data,
        foresporsel=foresporsel,
    )


class SystemOneKlient(Beslutningsklient):
    """System One over HTTP, med Entra-token eller api-noekkel."""

    def __init__(self, endepunkt: str, deployment: str, nokkel: str = "",
                 tidsavbrudd: float = 8.0, navn: str = "foundry"):
        self.url = endepunkt.rstrip("/") + "/providers/microsoft/v1/systemone"
        self.modell = deployment
        self.navn = navn
        self.tidsavbrudd = tidsavbrudd
        self._nokkel = nokkel
        self._token = ""
        self._token_utloper = 0.0

    def __repr__(self) -> str:
        return f"SystemOneKlient(navn={self.navn!r}, modell={self.modell!r})"

    def _autorisation(self) -> str:
        if self._nokkel:
            return self._nokkel
        if self._token and time.time() < self._token_utloper - 60:
            return "Bearer " + self._token
        from azure.identity import DefaultAzureCredential  # bare paa serveren

        token = DefaultAzureCredential().get_token(SCOPE)
        self._token = token.token
        self._token_utloper = token.expires_on
        return "Bearer " + self._token

    def vurder(self, tilstand, sporsmal: dict[str, dict]) -> Svar:
        sendt = {"model": self.modell, "state": tilstand, "questions": sporsmal}
        kropp = json.dumps(sendt, ensure_ascii=False).encode("utf-8")
        if len(kropp) > 64 * 1024:
            raise ModellFeil("Forespoerselen er over 64 kB.")
        if len(sporsmal) > 32:
            raise ModellFeil("Mer enn 32 spoersmaal i en forespoersel.")
        autorisation = self._autorisation()
        hoder = {"Content-Type": "application/json", "Accept": "application/json",
                 "User-Agent": "middagskos-spill/0.1"}
        if autorisation.startswith("Bearer "):
            hoder["Authorization"] = autorisation
        else:
            hoder["api-key"] = autorisation
        start = time.monotonic()
        siste: Exception | None = None
        for forsok in range(3):
            foresporsel = urllib.request.Request(self.url, data=kropp, method="POST", headers=hoder)
            try:
                with urllib.request.urlopen(foresporsel, timeout=self.tidsavbrudd) as svar:
                    data = json.loads(svar.read().decode("utf-8"))
                return _les_svar(data, self.modell, sendt, time.monotonic() - start)
            except urllib.error.HTTPError as feil:
                siste = feil
                if feil.code in (429, 502, 503, 529) and forsok < 2:
                    time.sleep(2 ** (forsok + 1))
                    continue
                raise ModellFeil(f"{self.navn} svarte HTTP {feil.code}") from feil
            except (urllib.error.URLError, TimeoutError, ModellFeil) as feil:
                siste = feil
                if forsok < 2:
                    time.sleep(2 ** (forsok + 1))
                    continue
                raise ModellFeil(f"Fikk ikke brukbart svar fra {self.navn}: {feil}") from feil
        raise ModellFeil(f"Fikk ikke svar fra {self.navn}: {siste}")


class MockKlient(Beslutningsklient):
    """Deterministisk klient uten nett. Ulike alternativer faar ulike svar, slik at
    provenanskortet kan testes og kalibreringen kan maales uten Azure."""

    navn = "mock"
    modell = "mock-1"

    def vurder(self, tilstand, sporsmal: dict[str, dict]) -> Svar:
        tekst = json.dumps(tilstand, ensure_ascii=False, sort_keys=True)
        sannsynligheter: dict[str, float] = {}
        for navn, spm in sporsmal.items():
            froe = hashlib.sha256((navn + "|" + tekst).encode("utf-8")).hexdigest()
            tall = int(froe[:8], 16) / 0xFFFFFFFF
            if spm.get("type") == "score":
                antall = max(2, len(spm.get("criteria") or [1, 2, 3, 4]))
                sannsynligheter[navn] = round(1 + tall * (antall - 1), 3)
            else:
                sannsynligheter[navn] = round(0.05 + 0.9 * tall, 3)
        tokens = len(tekst) // 4
        return Svar(sannsynligheter, self.modell, tokens, len(sporsmal) * 2, 0.0, {},
                    {"model": self.modell, "state": tilstand, "questions": sporsmal})


def lag_klient(konfig) -> Beslutningsklient:
    if konfig.bruker_modell:
        return SystemOneKlient(konfig.foundry_endepunkt, konfig.foundry_deployment,
                               konfig.foundry_nokkel, konfig.tidsavbrudd_s)
    return MockKlient()
