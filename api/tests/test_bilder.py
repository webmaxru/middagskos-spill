"""Bildene: ett per kveld, lette nok til at siden laster, og med prompten i repoet."""

from pathlib import Path

import pytest

NETT = Path(__file__).resolve().parents[2] / "web"
BILDER = NETT / "bilder"


def _finnes(nummer: int) -> bool:
    return (BILDER / f"kveld-{nummer}.webp").is_file()


def test_ett_bilde_per_kveld():
    """Bildene legges inn manuelt, siden de ikke faar plass i en patch. Enten alle eller ingen."""
    mangler = [n for n in range(1, 10) if not _finnes(n)]
    if len(mangler) == 9:
        pytest.skip("kveldsbildene legges inn manuelt, se web/bilder/PROMPT.md")
    assert not mangler, "halvferdig sett, mangler kveld-" + ", kveld-".join(map(str, mangler))
    for nummer in range(1, 10):
        assert (BILDER / f"kveld-{nummer}.webp").stat().st_size < 130_000, f"kveld-{nummer}.webp er for tung"


def test_hele_settet_er_lett_nok():
    if not any(_finnes(n) for n in range(1, 10)):
        pytest.skip("kveldsbildene legges inn manuelt")
    totalt = sum((BILDER / f"kveld-{n}.webp").stat().st_size for n in range(1, 10))
    assert totalt < 700_000, f"sette er {totalt} byte; bare ett bilde lastes per kveld"


def test_promptene_staar_i_repoet():
    prompt = (BILDER / "PROMPT.md").read_text(encoding="utf-8")
    for nummer in range(1, 10):
        assert f"kveld-{nummer}.webp" in prompt, f"prompten for kveld-{nummer} mangler"
    assert "Cinematic 35mm photograph" in prompt, "den felles stilen skal stå ordrett"


def test_siden_henter_kveldsbildet():
    js = (NETT / "app.js").read_text(encoding="utf-8")
    assert "bilder/kveld-" in js
    html = (NETT / "index.html").read_text(encoding="utf-8")
    assert 'id="kveldsbilde"' in html
    assert 'width="1200"' in html and 'height="800"' in html, "målene hindrer hopping i layouten"
    assert "hero-ramme" in html and "hero-ramme" in js, "det faste bildet er reserve"
    assert "hero.hidden = true" in js, "bare ett bilde per kveld"
    assert "bilde.onerror" in js, "mangler bildet, skal det faste bildet staa i stedet"
