"""HTTP-API og timer for middagskos-spillet (Azure Functions, Python v2).

    GET  /api/helse     status, versjon og hvilken motor som svarer
    GET  /api/dag       dagens scene, tre beslutninger og provenansen (?dato=2027-03-22)
    POST /api/stemme    {"beslutning": "...", "alternativ": "...", "klient": "...", "nonce": "..."}
    GET  /api/telling   fordelingen, bare etter at den er talt (?dato=...)

Tidsutløseren ``forbered_dagen`` går hvert halve døgn mellom 13 og 16 UTC og gjør arbeidet
bare naar klokka er 15:30 i norsk tid, slik at kortene er ferdig scoret før kvelden åpner.
Den er idempotent: er dagen alt scoret, koster kjøringen ingenting.
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime

import azure.functions as func

from spill import VERSJON, admin as admin_modul, konfig as konfig_modul, kontroll as kontroll_modul
from spill import epost as epost_modul, stemmer, tjeneste
from spill.lager import lag_lager

app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)


def _side(tittel: str, svar: dict, hjem: str) -> func.HttpResponse:
    """En liten side til den som trykker på en lenke i en e-post.

    «Til middagskos» må peke på nettsiden: denne siden svarer på API-ets egen vert, og en relativ
    lenke dit ville gått til funksjonsappens rot, som ikke er noe sted for en gjest.
    """
    if svar.get("ok") and tittel == "Bekreftet":
        tekst = "Adressen er bekreftet. Du får ett brev hver kveld i påskeuka, når vrien og resultatet er klart."
    elif svar.get("ok"):
        tekst = "Adressen er meldt av. Du hører ikke mer fra oss."
    else:
        tekst = svar.get("grunn") or "Lenken virket ikke."
    html = (
        '<!doctype html><html lang="nb"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{tittel} · middagskos</title></head>"
        '<body style="font-family:system-ui,sans-serif;max-width:34rem;margin:12vh auto;'
        'padding:0 1.2rem;line-height:1.6;color:#202936;background:#fbf9f4">'
        f'<h1 style="font-size:1.4rem">{tittel}</h1><p>{tekst}</p>'
        f'<p><a href="{hjem}/">Til middagskos</a></p></body></html>'
    )
    return func.HttpResponse(html, status_code=200 if svar.get("ok") else 400,
                             headers={"Content-Type": "text/html; charset=utf-8",
                                      "Cache-Control": "no-store"})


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


def _proevd_klokke(req: func.HttpRequest, konf) -> datetime | None:
    """`?naa=` lar den som har nøkkelen se kvelden på et annet klokkeslett.

    Det er slik spillet kan kjøres gjennom en hel kveld før sesongen: vrien klokka 18:00, tellingen
    klokka 18:30 og kvelden etter, uten å vente på klokka. Uten nøkkelen svarer ruten 401, så ingen
    besøkende kan se vrien før den slår inn.
    """
    tekst = req.params.get("naa")
    if not tekst:
        return None
    if not admin_modul.autorisert(konf, req.headers.get("x-admin-nokkel")):
        raise PermissionError("Feil eller manglende nøkkel.")
    naa = datetime.fromisoformat(tekst)
    return naa if naa.tzinfo else naa.replace(tzinfo=konfig_modul.TIDSSONE)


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
        return _svar({"feil": "Datoen må skrives som 2027-03-21."}, 400)
    konf = konfig_modul.fra_miljo()
    try:
        naa = _proevd_klokke(req, konf)
    except PermissionError:
        return _svar({"feil": "Feil eller manglende nøkkel."}, 401)
    except ValueError:
        return _svar({"feil": "Klokka må skrives som 2027-03-22T18:05."}, 400)
    try:
        dagen = tjeneste.lag_dagen(dato, konf, naa=naa)
        dagen["pamelding"] = {"aapen": bool(konf.kan_sende_epost),
                              "klokke": konf.epost_paminnelse}
        return _svar(dagen, 200, maks_alder=60)
    except Exception:
        # Datoen står i loggen: den er skillet mellom en kald dag og en dag som alt er scoret, og
        # uten den går ikke en 500 fra en gjest å knytte til noe i loggen. Årsaken blir i loggen.
        logging.exception("Klarte ikke å bygge dagen for %s", dato.isoformat())
        return _svar({"feil": "Vi fikk ikke dekket bordet nå. Prøv igjen om litt."}, 500)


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
        return _svar({"feil": "Vi kjenner ikke igjen det valget."}, 404)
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


@app.route(route="paamelding", methods=["POST"])
def paamelding(req: func.HttpRequest) -> func.HttpResponse:
    """Melder på e-post med samtykke. Sender én bekreftelse, ingenting annet."""
    konf = konfig_modul.fra_miljo()
    if not konf.kan_sende_epost:
        return _svar({"feil": "Påmeldingen er ikke åpen ennå."}, 404)
    try:
        kropp = req.get_json()
    except ValueError:
        kropp = None
    if not isinstance(kropp, dict):
        return _svar({"feil": "Ugyldig JSON."}, 400)
    ip = (req.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    svar = epost_modul.meld_pa(lag_lager(konf), konf, kropp.get("epost", ""),
                               kropp.get("samtykke") is True, ip)
    return _svar(svar, 200 if svar.get("ok") else 400)


@app.route(route="bekreft", methods=["GET"])
def bekreft(req: func.HttpRequest) -> func.HttpResponse:
    konf = konfig_modul.fra_miljo()
    svar = epost_modul.bekreft(lag_lager(konf), konf, req.params.get("t") or "")
    return _side("Bekreftet" if svar.get("ok") else "Lenken virket ikke", svar, konf.nettsted)


@app.route(route="avmeld", methods=["GET"])
def avmeld(req: func.HttpRequest) -> func.HttpResponse:
    konf = konfig_modul.fra_miljo()
    svar = epost_modul.avmeld(lag_lager(konf), konf, req.params.get("t") or "")
    return _side("Meldt av" if svar.get("ok") else "Lenken virket ikke", svar, konf.nettsted)


@app.timer_trigger(schedule="0 0,15,30,45 10-20 * * *", arg_name="timer", run_on_startup=False)
def send_paminnelse(timer: func.TimerRequest) -> None:
    """Sender brevet om kvelden når klokka er den som står i SPILL_EPOST_PAMINNELSE.

    Den står etter tellingen klokka 18:30, fordi brevet sier hva vrien ble og hvordan det gikk.
    """
    konf = konfig_modul.fra_miljo()
    naa = konfig_modul.naa()
    if naa.strftime("%H:%M") != konf.epost_paminnelse:
        return
    epost_modul.paminnelse(lag_lager(konf), konf, naa.date(), naa)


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
