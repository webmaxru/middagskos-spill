import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from spill import konfig as konfig_modul  # noqa: E402


@pytest.fixture()
def konf():
    return konfig_modul.Konfig(ki_leverandor="mock", lagringskonto="")


@pytest.fixture()
def uten_nett(monkeypatch):
    """Ingen kall til MET, SSB eller Entur i testene."""
    from spill import tjeneste

    monkeypatch.setattr(tjeneste.data_modul, "hent_forhold", lambda dag, konf, lager=None, dato=None: {})
