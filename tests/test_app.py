"""Vérifie que chaque écran s'affiche sans erreur, avec des données fictives et sans réseau."""
from datetime import date

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from portefeuille import market, news, storage

FAKE = {"AAPL": 200.0, "MC.PA": 600.0, "IUSD.DE": 7.0}


def fake_history(ticker, start="2005-01-01", adjusted=True):
    idx = pd.bdate_range("2025-01-01", date.today())
    base = {"EURUSD=X": 1.1}.get(ticker, FAKE.get(ticker, 100.0))
    return pd.Series(base * (1 + 0.0003 * np.arange(len(idx))), index=idx)


@pytest.fixture
def app(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path/'t.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("APP_PASSWORD", "test")
    monkeypatch.setattr(market, "history", fake_history)
    monkeypatch.setattr(market, "last_prices", lambda ts: {t: FAKE.get(t, 100.0) for t in ts})
    monkeypatch.setattr(news, "headlines", lambda t, n=6: [news.Item("Apple beats estimates", "Reuters", pd.Timestamp.now(tz="UTC"), "https://x.y")])
    monkeypatch.setattr(news, "google_news", lambda q, n=100: [
        news.Item(f"Article {k} en baisse" if k % 3 == 0 else f"Article {k} en hausse", "Les Échos",
                  pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=k), "https://x.y") for k in range(60)])
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(market, "eur_rates", lambda: {"EUR": 1.0, "USD": 1.1, "GBP": 0.85})
    eng = storage.get_engine(url)
    storage.upsert_security(eng, "US0378331005", name="APPLE", ticker="AAPL", currency="USD", market="US", sector="Tech")
    storage.upsert_security(eng, "FR0000121014", name="LVMH", ticker="MC.PA", currency="EUR", market="EURONEXT", sector="Luxe")
    storage.add(eng, storage.trades, isin="US0378331005", day=date(2025, 3, 3), side="achat", quantity=10,
                price_local=180, eur_rate=1.08, fees_eur=8.95)
    storage.add(eng, storage.trades, isin="FR0000121014", day=date(2025, 4, 1), side="achat", quantity=2,
                price_local=650, eur_rate=1.0, fees_eur=7.8)
    storage.add(eng, storage.sharia_status, isin="US0378331005", source="Zoya", checked_on=date.today(),
                compliant=True, purification_pct=0.01)
    storage.add(eng, storage.dividends, isin="US0378331005", day=date(2025, 8, 1), gross_eur=2.2, withholding_pct=0.3)
    storage.add(eng, storage.journal, day=date(2025, 4, 1), isin="FR0000121014", signal="acheter",
                decision="suivi", reason="test", price_eur=650)
    return url


PAGES = ["page_today", "page_portfolio", "page_projection", "page_signals", "page_news", "page_duel", "page_journal", "page_settings"]


@pytest.mark.parametrize("page", PAGES)
def test_page(app, page):
    at = AppTest.from_string(f"from portefeuille import ui\nui.style()\nui.{page}()", default_timeout=30)
    at.run()
    assert not at.exception, at.exception
    texts = " ".join(m.value for m in at.markdown) + " ".join(t.value for t in at.title)
    assert texts.strip()


def test_accueil_affiche_valeur_et_ecart(app):
    at = AppTest.from_string("from portefeuille import ui\nui.page_today()", default_timeout=30).run()
    html = " ".join(m.value for m in at.markdown)
    assert "€" in html and "Écart avec l'ETF" in html


def test_mot_de_passe_obligatoire(app):
    at = AppTest.from_file("../streamlit_app.py").run()
    assert at.text_input[0].label == "Mot de passe"


def test_accueil_affiche_signaux_et_projection(app):
    at = AppTest.from_string("from portefeuille import ui\nui.page_today()", default_timeout=30).run()
    html = " ".join(m.value for m in at.markdown)
    assert "Dans 10 ans" in html and "Arrivent avec la V2" not in " ".join(c.value for c in at.caption)


def test_projection_d_un_seul_titre_et_d_un_indice(app):
    at = AppTest.from_string("from portefeuille import ui\nui.page_projection()", default_timeout=30).run()
    for opt in ["APPLE (détenu)", "S&P 500 (États-Unis)"]:
        at.selectbox[0].set_value(opt).run()
        assert not at.exception, at.exception
        assert "Dans 10 ans" in " ".join(m.value for m in at.markdown)


@pytest.mark.parametrize("vue", ["Semaine", "Mois", "Année"])
def test_planning_actualite(app, vue):
    at = AppTest.from_string("from portefeuille import ui\nui.page_news()", default_timeout=30).run()
    at.button_group[0].set_value(vue).run()
    assert not at.exception, at.exception
    html = " ".join(m.value for m in at.markdown)
    assert "class='cal" in html and "🟢" in html
