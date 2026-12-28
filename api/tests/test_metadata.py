"""Metadata: kortet som vises når lenken deles, og det en agent trenger uten nettleser.

Samme slag som test_nettside.py: kontrakter på filene, ikke rendering. Det de vokter er at
og:bildet finnes og har de målene som står i taggen, at manifest, sitemap, robots og llms.txt
peker på samme adresse som canonical, og at JSON-LD-en beskriver det siden faktisk er.
"""

import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from test_spraak import NYNORSK, ORD

NETT = Path(__file__).resolve().parents[2] / "web"
BASE = "https://middagskos.no/"
OG_BILDE = NETT / "bilder" / "og-bilde.jpg"
MANUELL = "og:bildet og ikonene legges inn manuelt; testen hopper over til de finnes"
DAGER = ["2027-03-%02d" % n for n in range(21, 30)]


def _krever_bildene():
    """Binære filer får ikke plass i en patch, så de legges inn for hånd etter at PR-en er merget."""
    if not OG_BILDE.is_file():
        pytest.skip(MANUELL)


def _les(navn: str) -> str:
    return (NETT / navn).read_text(encoding="utf-8")


def _meta(html: str, attributt: str, navn: str):
    m = re.search(r'<meta\s+%s="%s"\s+content="([^"]*)"' % (attributt, re.escape(navn)), html)
    return m.group(1) if m else None


def _lenke(html: str, rel: str):
    m = re.search(r'<link[^>]*\brel="%s"[^>]*>' % re.escape(rel), html)
    if not m:
        return None
    href = re.search(r'href="([^"]*)"', m.group(0))
    return href.group(1) if href else None


def _jpeg_mal(data: bytes):
    """Bredde og høyde rett fra JPEG-hodet, uten bildebibliotek."""
    i = 2
    while i < len(data) - 9:
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            return int.from_bytes(data[i + 7:i + 9], "big"), int.from_bytes(data[i + 5:i + 7], "big")
        i += 2 + int.from_bytes(data[i + 2:i + 4], "big")
    return None


def _png_mal(data: bytes):
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "ikke en PNG"
    return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")


def test_canonical_og_og_sprak_peker_samme_sted():
    html = _les("index.html")
    assert _lenke(html, "canonical") == BASE
    assert _meta(html, "property", "og:url") == BASE
    assert _meta(html, "property", "og:locale") == "nb_NO"
    assert 'lang="nb"' in html
    assert _lenke(html, "alternate") == BASE, "hreflang skal peke på samme adresse"


def test_og_bildet_er_absolutt_og_finnes_i_riktig_storrelse():
    _krever_bildene()
    html = _les("index.html")
    bilde = _meta(html, "property", "og:image")
    assert bilde and bilde.startswith("https://"), "og:image må være en full adresse"
    assert bilde == BASE + "bilder/og-bilde.jpg"
    assert _meta(html, "property", "og:image:width") == "1200"
    assert _meta(html, "property", "og:image:height") == "630"
    assert _meta(html, "property", "og:image:alt")
    fil = NETT / bilde[len(BASE):]
    assert fil.is_file(), "og:bildet mangler i repoet"
    assert _jpeg_mal(fil.read_bytes()) == (1200, 630), "bildet har ikke målene taggen lover"
    assert fil.stat().st_size < 400_000


def test_twitterkortet_bruker_samme_bilde():
    html = _les("index.html")
    assert _meta(html, "name", "twitter:card") == "summary_large_image"
    assert _meta(html, "name", "twitter:image") == _meta(html, "property", "og:image")
    assert _meta(html, "name", "twitter:title") == _meta(html, "property", "og:title")
    assert _meta(html, "name", "twitter:description") == _meta(html, "property", "og:description")


def test_manifestet_er_gyldig_og_ikonene_finnes():
    _krever_bildene()
    manifest = json.loads(_les("manifest.json"))
    assert manifest["lang"] == "nb"
    assert manifest["start_url"] == "/"
    assert manifest["name"] and manifest["short_name"]
    storrelser = {i["sizes"] for i in manifest["icons"]}
    assert "192x192" in storrelser and "512x512" in storrelser
    assert any(i.get("purpose") == "maskable" for i in manifest["icons"]), "mangler maskerbart ikon"
    for ikon in manifest["icons"]:
        fil = NETT / ikon["src"]
        assert fil.is_file(), f"ikonet {ikon['src']} mangler"
        if fil.suffix == ".png":
            assert "%dx%d" % _png_mal(fil.read_bytes()) == ikon["sizes"], f"{ikon['src']} har feil mål"
    assert _lenke(_les("index.html"), "manifest") == "manifest.json"


def test_faviconene_finnes():
    _krever_bildene()
    html = _les("index.html")
    for navn in ("bilder/favicon.svg", "bilder/favicon.ico", "bilder/apple-touch-icon.png"):
        assert navn in html, f"{navn} er ikke lenket"
        assert (NETT / navn).is_file(), f"{navn} mangler"
    assert (NETT / "bilder/favicon.ico").read_bytes()[:4] == b"\x00\x00\x01\x00"


def test_sitemap_og_robots_peker_pa_samme_adresse():
    rot = ET.fromstring(_les("sitemap.xml"))
    ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    steder = [u.find("s:loc", ns).text for u in rot.findall("s:url", ns)]
    assert steder == [BASE]
    robots = _les("robots.txt")
    assert "Sitemap: " + BASE + "sitemap.xml" in robots
    assert "Disallow: /admin.html" in robots, "bakrommet skal ikke indekseres"


def test_llms_txt_forklarer_siden_uten_nettleser():
    tekst = _les("llms.txt")
    assert tekst.startswith("# middagskos")
    assert "/api/dag" in tekst and "/api/stemme" in tekst
    for dato in DAGER:
        assert dato in tekst, f"kvelden {dato} mangler i llms.txt"
    assert "bokmål" in tekst


def test_jsonld_beskriver_serien():
    html = _les("index.html")
    m = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
    assert m, "mangler JSON-LD"
    data = json.loads(m.group(1))
    typer = {node.get("@type"): node for node in data["@graph"]}
    assert {"WebSite", "WebPage", "CreativeWorkSeries", "WebAPI"} <= set(typer)
    serie = typer["CreativeWorkSeries"]
    assert len(serie["hasPart"]) == 9
    assert serie["startDate"] == "2027-03-21" and serie["endDate"] == "2027-03-29"
    assert [del_["position"] for del_ in serie["hasPart"]] == list(range(1, 10))
    for node in data["@graph"]:
        for nokkel in ("@id", "url", "documentation"):
            verdi = node.get(nokkel)
            if verdi:
                assert verdi.startswith(BASE), f"{nokkel} i JSON-LD peker ut av siden: {verdi}"


def test_teksten_i_metadataene_er_bokmaal():
    """Ordlista er den samme som i test_spraak.py, så det er én kilde til sannhet."""
    filer = {"index.html": _les("index.html"), "manifest.json": _les("manifest.json"), "llms.txt": _les("llms.txt")}
    feil = []
    for navn, tekst in filer.items():
        # Adresser, språkkoder og landkoder er ikke tekst noen leser: «middagskos.no» er ikke
        # ordet «no», og «nb-NO» er en kode.
        tekst = re.sub(r"[a-z]+://\S+", " ", tekst.lower())
        tekst = re.sub(r"\b[a-z]{2}[-_][a-z]{2}\b", " ", tekst)
        tekst = re.sub(r'"addresscountry":\s*"[a-z]{2}"', " ", tekst)
        ord_ = [o for o in ORD.findall(tekst) if o in NYNORSK]
        if ord_:
            feil.append(f"{navn}: {', '.join(sorted(set(ord_)))}")
    assert not feil, "Nynorsk i metadataene:\n" + "\n".join(feil)


def test_fargen_pa_nettleserens_ramme_er_satt():
    html = _les("index.html")
    assert _meta(html, "name", "theme-color") in ("#fbf7ef", "#16140f")
    assert _meta(html, "name", "color-scheme") == "light dark"
    assert 'property="og:image"' in html
