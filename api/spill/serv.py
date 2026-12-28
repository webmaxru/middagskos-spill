"""Liten lokal server for utvikling: API-et og nettsiden uten Azure.

    cd api && python3 -m spill.serv        # http://localhost:8000

Bruker minnelager og mock-modellen, så ingenting koster noe og ingenting lagres.
"""

from __future__ import annotations

import json
import os
from datetime import date, datetime, time as dtime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import konfig as konfig_modul, stemmer, tjeneste
from .lager import MinneLager

WEB = Path(__file__).resolve().parent.parent.parent / "web"
KONF = konfig_modul.fra_miljo()
LAGER = MinneLager()
def naa():
    """Klokka serveren bruker. SPILL_KLOKKE=17:00 lar deg se og stemme utenfor vinduet
    naar du jobber lokalt. Den finnes bare her, aldri i funksjonsappen i Azure."""
    tekst = os.environ.get("SPILL_KLOKKE")
    if tekst:
        timer, minutter = (int(del_) for del_ in tekst.split(":"))
        return datetime.combine(date.today(), dtime(timer, minutter), tzinfo=konfig_modul.TIDSSONE)
    return konfig_modul.naa()


TYPER = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png"}


class Handler(BaseHTTPRequestHandler):
    def _svar(self, status: int, kropp: bytes, type_: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", type_)
        self.send_header("Content-Length", str(len(kropp)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(kropp)

    def _json(self, data, status: int = 200) -> None:
        self._svar(status, json.dumps(data, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    def do_GET(self) -> None:  # noqa: N802
        del_ = urlparse(self.path)
        if del_.path == "/api/helse":
            return self._json({"status": "ok", "versjon": "lokal", "motor": {"leverandor": "mock"}})
        if del_.path == "/api/dag":
            dato = (parse_qs(del_.query).get("dato") or [naa().date().isoformat()])[0]
            return self._json(tjeneste.lag_dagen(date.fromisoformat(dato), KONF, lager=LAGER, naa=naa()))
        if del_.path == "/api/telling":
            return self._json({"status": "skjult" if not stemmer.er_talt(KONF, naa().date(), naa()) else "talt"})
        sti = WEB / (del_.path.lstrip("/") or "index.html")
        if not sti.is_file():
            sti = WEB / "index.html"
        return self._svar(200, sti.read_bytes(), TYPER.get(sti.suffix, "application/octet-stream"))

    def do_POST(self) -> None:  # noqa: N802
        lengde = int(self.headers.get("Content-Length") or 0)
        kropp = json.loads(self.rfile.read(lengde) or b"{}")
        if urlparse(self.path).path != "/api/stemme":
            return self._json({"feil": "Ukjent sti"}, 404)
        dato = date.fromisoformat(kropp.get("dato") or naa().date().isoformat())
        dag = tjeneste.dager_modul.dagens(dato)
        beslutning = next((b for b in dag.innhold.get("beslutninger") or []
                           if b["id"] == kropp.get("beslutning")), None)
        if not beslutning:
            return self._json({"feil": "Vi kjenner ikke igjen det valget."}, 404)
        godkjente, _ = tjeneste.husregler.vurder(beslutning.get("alternativer") or [],
                                                 dag.innhold.get("husstand") or {})
        try:
            kvittering = stemmer.stem(LAGER, KONF, dato, beslutning["id"], kropp.get("alternativ", ""),
                                      kropp.get("klient", ""), kropp.get("nonce", ""),
                                      [a["id"] for a in godkjente], naa=naa())
        except stemmer.StemmeFeil as feil:
            return self._json({"feil": str(feil)}, feil.status)
        return self._json(kvittering, 201)


def main() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 8000), Handler)
    print("middagskos-spill på http://localhost:8000 (mock-modell, minnelager)")
    server.serve_forever()


if __name__ == "__main__":
    main()
