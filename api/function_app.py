"""HTTP-API og timer for middagskos-spillet (Azure Functions, Python v2).

    GET  /api/helse     status, versjon og hvilken motor som svarer
    GET  /api/dag       dagens scene, tre beslutninger og provenansen (?dato=2027-03-22)
    POST /api/stemme    {"beslutning": "...", "alternativ": "...", "klient": "...", "nonce": "..."}
    GET  /api/telling   fordelingen, bare etter at den er talt (?dato=...)

Tidsutløseren ``forbered_dagen`` går hvert halve døgn mellom 13 og 16 UTC og gjør arbeidet
bare naar klokka er 15:30 i norsk tid, slik at kortene er ferdig scoret før de åpner 16:00.
Den er idempotent: er dagen alt scoret, koster kjøringen ingenting.
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime

import azure.functions as func

from spill import VERSJON, admin as admin_modul, konfig as konfig_modul, kontroll as kontroll_modul
from spill import stemmer, tjeneste
from spill.lager import lag_lager

app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)


def _svar(data, status: int = 200, maks_alder: int = 0) -> func.HttpResponse:
    kropp = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    hoder = {
        "Content-Type": "application/json; charset=utf-8",
        "Cache-Control": f"public, max-age={maks_alder}" if maks_alder else "no-store",
    }
    return func.HttpResponse(kropp, status_code=status, headers=hoder)


def _dato(req: func.HttpRequest) -> date:
    tekst = req.params.get("dato")
    if tekst:
        return date.fromisoformat(tekst)
    return konfig_modul.naa().date()


@app.route(route="helse", methods=["GET"])
def helse(req: func.HttpRequest) -> func.HttpResponse:
    konf = konfig_modul.fra_miljo()
    # Bare det som trengs for aa se at appen lever. Leverandoer og deployment er ikke offentlig.
    return _svar({
        "status": "ok",
        "versjon": VERSJON,
        "lagring": "tabell" if konf.lagringskonto else "minne",
    })


@app.route(route="dag", methods=["GET"])
def dag(req: func.HttpRequest) -> func.HttpResponse:
    try:
        dato = _dato(req)
    except ValueError:
        return _svar({"feil": "Datoen må være på formen 2027-03-21."}, 400)
    try:
        return _svar(tjeneste.lag_dagen(dato), 200, maks_alder=60)
    except Exception:
        logging.exception("Klarte ikke å bygge dagen")
        return _svar({"feil": "Bordet kunne ikke dekkes akkurat nå. Prøv igjen om litt."}, 500)


@app.route(route="stemme", methods=["POST"])
def stemme(req: func.HttpRequest) -> func.HttpResponse:
    konf = konfig_modul.fra_miljo()
    try:
        kropp = req.get_json()
    except ValueError:
        return _svar({"feil": "Forespørselen må være gyldig JSON."}, 400)
    if not isinstance(kropp, dict):
        return _svar({"feil": "Forespørselen må være et JSON-objekt."}, 400)
    try:
        dato = date.fromisoformat(kropp.get("dato") or konfig_modul.naa().date().isoformat())
    except ValueError:
        return _svar({"feil": "Ugyldig dato."}, 400)
    dag = tjeneste.dager_modul.dagens(dato)
    beslutning = next((b for b in dag.innhold.get("beslutninger") or []
                       if b["id"] == kropp.get("beslutning")), None)
    if not beslutning:
        return _svar({"feil": "Ukjent beslutning."}, 404)
    godkjente, _avviste = tjeneste.husregler.vurder(beslutning.get("alternativer") or [],
                                                    dag.innhold.get("husstand") or {})
    try:
        kvittering = stemmer.stem(lag_lager(konf), konf, dato, beslutning["id"],
                                  kropp.get("alternativ", ""), kropp.get("klient", ""),
                                  kropp.get("nonce", ""), [a["id"] for a in godkjente])
    except stemmer.StemmeFeil as feil:
        return _svar({"feil": str(feil)}, feil.status)
    return _svar(kvittering, 201)


@app.route(route="telling", methods=["GET"])
def telling(req: func.HttpRequest) -> func.HttpResponse:
    konf = konfig_modul.fra_miljo()
    try:
        dato = _dato(req)
    except ValueError:
        return _svar({"feil": "Ugyldig dato."}, 400)
    if not stemmer.er_talt(konf, dato):
        return _svar({"status": "skjult", "talt_kl": konf.stemmer_telles}, 200)
    lager = lag_lager(konf)
    dag = tjeneste.dager_modul.dagens(dato)
    ut = {}
    for beslutning in dag.innhold.get("beslutninger") or []:
        resultat = stemmer.telling(lager, dato, beslutning["id"], beslutning.get("alternativer") or [], konf)
        ut[beslutning["id"]] = stemmer.offentlig(resultat)
        if resultat.get("vinner_retning"):
            lager.sett(stemmer.DAGSSTATUS, dato.isoformat(), "vinner",
                       {"retning": resultat["vinner_retning"], "antall": resultat["antall"]})
    return _svar({"status": "talt", "dato": dato.isoformat(), "beslutninger": ut}, 200, maks_alder=30)


@app.route(route="bakrom", methods=["GET", "POST"])
def bakrom(req: func.HttpRequest) -> func.HttpResponse:
    """Tallene og kontrollene bak spillet. Krever nøkkelen i SPILL_ADMIN_NOKKEL, ellers 401.

    Stien heter «bakrom» fordi Azure Functions bruker /admin selv, og en funksjon på den ruten
    blir skygget av vertens egen administrasjon.
    """
    konf = konfig_modul.fra_miljo()
    try:
        dato = _dato(req)
    except ValueError:
        return _svar({"feil": "Ugyldig dato."}, 400)
    lager = lag_lager(konf)
    nokkel = req.headers.get("x-admin-nokkel")

    if req.method == "POST":
        try:
            kropp = req.get_json()
        except ValueError:
            kropp = None
        if not isinstance(kropp, dict):
            return _svar({"feil": "Ugyldig JSON."}, 400)
        kode, svar = kontroll_modul.utfor(lager, konf, dato, nokkel, kropp)
        return _svar(svar, kode)

    kode, kropp = admin_modul.svar(lager, konf, dato, nokkel)
    return _svar(kropp, kode)


@app.timer_trigger(schedule="0 0,30 13-16 * * *", arg_name="timer", run_on_startup=False)
def forbered_dagen(timer: func.TimerRequest) -> None:
    konf = konfig_modul.fra_miljo()
    naa = konfig_modul.naa()
    if not (naa.hour == 15 and 25 <= naa.minute <= 55):
        return
    lager = lag_lager(konf)
    dato = naa.date()
    if lager.hent(stemmer.DAGSSTATUS, dato.isoformat(), "forberedt"):
        return
    tjeneste.lag_dagen(dato, konf, lager=lager, naa=naa)
    lager.sett(stemmer.DAGSSTATUS, dato.isoformat(), "forberedt",
               {"klokke": datetime.now().isoformat(timespec="seconds")})
    logging.info("Dagen %s er forberedt", dato)
