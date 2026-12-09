from datetime import date

import pandas as pd
import pytest

from portefeuille import duel, fees, fx, journal, portfolio, sharia
from portefeuille.csv_import import parse_number, read_positions
from portefeuille.portfolio import Trade


# ---------- Frais ----------
def test_frais_us_forfait_puis_pourcentage():
    assert fees.order_fee(1000, "US") == 6.95
    assert fees.order_fee(6000, "US") == 6.95
    assert fees.order_fee(10000, "US") == 12.0  # 0,12 %


def test_frais_change_seulement_hors_euro():
    assert fees.fx_fee(1000, "USD") == 2.0
    assert fees.fx_fee(1000, "EUR") == 0.0
    assert fees.total_cost(1000, "US", "USD") == 8.95


def test_frais_modifiables():
    assert fees.order_fee(1000, "US", {"us_fee_fixed_eur": 5.0}) == 5.0


# ---------- Change ----------
def test_conversion_eur_et_aed():
    rates = {"USD": 1.10, "GBP": 0.85}
    assert fx.to_eur(110, "USD", rates) == pytest.approx(100)
    assert fx.to_eur(8500, "GBX", rates) == pytest.approx(100)
    assert fx.eur_to_aed(100, 1.10) == pytest.approx(100 * 1.10 * 3.6725)


# ---------- Plus-values ----------
def test_prix_moyen_et_plus_values():
    t = [
        Trade("US0378331005", date(2026, 1, 5), "achat", 10, 110, eur_rate=1.10, fees_eur=8.95),  # 1000 €
        Trade("US0378331005", date(2026, 2, 5), "achat", 10, 132, eur_rate=1.10, fees_eur=9.35),  # 1200 €
    ]
    p = portfolio.build_positions(t)["US0378331005"]
    assert p.quantity == 20
    assert p.cost_eur == pytest.approx(2218.30)
    gain, pct = portfolio.unrealized(p, 120)  # 20 x 120 = 2400
    assert gain == pytest.approx(181.70)
    assert pct == pytest.approx(181.70 / 2218.30)


def test_vente_partielle_plus_value_realisee():
    t = [
        Trade("FR0000120271", date(2026, 1, 5), "achat", 100, 50, fees_eur=2.0),   # coût 5002
        Trade("FR0000120271", date(2026, 3, 5), "vente", 40, 60, fees_eur=2.0),    # 2400 - 2
    ]
    p = portfolio.build_positions(t)["FR0000120271"]
    assert p.quantity == 60
    assert p.realized_eur == pytest.approx(2398 - 40 * 50.02)
    assert p.cost_eur == pytest.approx(60 * 50.02)


def test_vente_superieure_au_stock_refusee():
    with pytest.raises(ValueError):
        portfolio.build_positions([Trade("X", date(2026, 1, 1), "vente", 1, 10)])


def test_poids_lignes_et_secteurs():
    v = {"A": 600, "B": 300, "C": 100}
    assert portfolio.weights(v)["A"] == pytest.approx(0.6)
    s = portfolio.sector_weights(v, {"A": "Tech", "B": "Tech", "C": "Santé"})
    assert s == {"Tech": pytest.approx(0.9), "Santé": pytest.approx(0.1)}


# ---------- Dividendes et purification ----------
def test_dividende_net_retenue_us():
    assert portfolio.net_dividend(100, 0.30) == 70.0


def test_purification_par_dividende_et_annuelle():
    assert portfolio.purification(100, 0.035) == 3.5
    divs = [(date(2026, 3, 1), 100, 0.035), (date(2026, 9, 1), 200, 0.02), (date(2025, 9, 1), 999, 0.5)]
    assert portfolio.yearly_purification(divs, 2026) == 7.5


def test_compteur_ordres_du_mois():
    t = [Trade("A", date(2026, 5, d), "achat", 1, 1) for d in (1, 2, 3, 4, 5)]
    assert portfolio.orders_in_month(t, 2026, 5) == 5


# ---------- Charia ----------
TODAY = date(2026, 12, 9)


def test_charia_inconnu_bloque_achat():
    v = sharia.evaluate("X", [], TODAY)
    assert v.state == sharia.INCONNU and not v.buy_allowed


def test_charia_conforme_recent():
    v = sharia.evaluate("X", [sharia.Status("X", "Zoya", date(2026, 11, 1), True, 0.02)], TODAY)
    assert v.buy_allowed and v.purification_pct == 0.02


def test_charia_perime_plus_de_3_mois():
    v = sharia.evaluate("X", [sharia.Status("X", "Zoya", date(2026, 8, 1), True)], TODAY)
    assert v.state == sharia.PERIME and not v.buy_allowed


def test_charia_sources_divergentes():
    st = [sharia.Status("X", "Zoya", date(2026, 12, 1), True), sharia.Status("X", "Musaffa", date(2026, 12, 1), False)]
    assert sharia.evaluate("X", st, TODAY).state == sharia.DIVERGENT


def test_charia_seul_le_dernier_statut_par_source_compte():
    st = [sharia.Status("X", "Zoya", date(2026, 6, 1), False), sharia.Status("X", "Zoya", date(2026, 12, 1), True)]
    assert sharia.evaluate("X", st, TODAY).buy_allowed


def test_alerte_sortie_titre_detenu_non_conforme():
    v = sharia.evaluate("X", [sharia.Status("X", "Zoya", date(2026, 12, 1), False)], TODAY)
    assert sharia.exit_alert(True, v)
    assert not sharia.exit_alert(False, v)


def test_aaoifi():
    assert sharia.aaoifi_check(1000, 200, 100)[0] is True
    assert sharia.aaoifi_check(1000, 350, 100)[0] is False
    assert sharia.aaoifi_check(1000, 100, 300)[0] is False
    assert sharia.aaoifi_check(None, 1, 1)[0] is None


# ---------- CSV BoursoBank ----------
def test_nombres_a_la_francaise():
    assert parse_number("1 234,56 €") == 1234.56
    assert parse_number("1.234,56") == 1234.56
    assert parse_number("-3,2 %") == -3.2
    assert parse_number("") is None


def test_lecture_csv_windows_1252_point_virgule():
    text = ("Libellé;ISIN;Quantité;PRU;Cours;Valorisation\n"
            "APPLE;US0378331005;10;150,25;180,10;1 801,00\n"
            "TURBO CALL CAC40;FR0014000XXX;5;1,00;1,20;6,00\n")
    df = read_positions(text.encode("cp1252"))
    assert list(df["isin"]) == ["US0378331005", "FR0014000XXX"]
    assert df.loc[0, "quantity"] == 10 and df.loc[0, "buying_price"] == 150.25
    assert df.loc[0, "amount"] == 1801.0
    assert not df.loc[0, "forbidden"] and df.loc[1, "forbidden"]


def test_lecture_csv_entetes_anglais_utf8():
    text = "name;isin;quantity;buyingPrice;lastPrice;amount\nMICROSOFT;US5949181045;3;300,5;400;1200\n"
    df = read_positions(("﻿" + text).encode("utf-8"))
    assert df.loc[0, "name"] == "MICROSOFT" and df.loc[0, "last_price"] == 400


def test_csv_colonnes_manquantes():
    with pytest.raises(ValueError):
        read_positions(b"foo;bar\n1;2\n")


# ---------- Duel ETF ----------
PRICES = pd.Series([10.0, 11.0, 12.0, 15.0],
                   index=pd.to_datetime(["2026-01-02", "2026-02-02", "2026-03-02", "2026-12-01"]))


def test_prix_etf_jamais_dans_le_futur():
    assert duel.price_on(PRICES, date(2026, 1, 31)) == 10.0  # samedi -> veille
    with pytest.raises(ValueError):
        duel.price_on(PRICES, date(2025, 12, 31))


def test_duel_memes_versements():
    t = [Trade("A", date(2026, 1, 2), "achat", 10, 100, fees_eur=0)]  # 1000 €
    hist = duel.simulate_etf(t, PRICES, {"other_eu_fee_fixed_eur": 10.0})
    assert hist["etf_units"].iloc[-1] == pytest.approx(99.0)  # (1000 - 10) / 10
    assert duel.etf_value(t, PRICES, date(2026, 12, 9), {"other_eu_fee_fixed_eur": 10.0}) == pytest.approx(1485.0)
    assert duel.gap(1600, 20, 1485) == 135.0


# ---------- Journal ----------
def test_bilan_journal():
    e = journal.Entry(date(2026, 1, 2), "A", "acheter", "suivi", "tendance", 10.0)
    r = journal.review(e, PRICES, date(2026, 6, 1))
    assert r["3 mois"] == pytest.approx(0.2) and r["6 mois"] is None
    assert journal.verdict(r["3 mois"], "suivi") == "bonne décision"
    v = journal.Entry(date(2026, 1, 2), "A", "vendre", "ignoré", "", 10.0)
    assert journal.review(v, PRICES, date(2026, 6, 1))["3 mois"] == pytest.approx(-0.2)


# ---------- Liste de surveillance ----------
from portefeuille import watchlist


def test_codes_surveillance():
    assert watchlist.check_code("nvda")[:2] == ("ticker", "NVDA")
    assert watchlist.check_code("FR0010112524")[0] == "isin"
    assert watchlist.check_code("BTC-EUR")[0] is None
    assert watchlist.check_code("DOGE-EUR")[0] is None
    assert watchlist.market_warning("DUBAI") and not watchlist.market_warning("US")


def test_aed_en_euros():
    assert fx.to_eur(36.725, "AED", {"AED": 1.1 * 3.6725}) == pytest.approx(36.725 / (1.1 * 3.6725))


def test_fusion_code_yahoo_et_isin(tmp_path):
    from portefeuille import storage
    eng = storage.get_engine(f"sqlite:///{tmp_path/'m.db'}")
    storage.upsert_security(eng, "NXI.PA", name="Nexity", ticker="NXI.PA", sector="Immobilier", watchlist=True)
    storage.add(eng, storage.sharia_status, isin="NXI.PA", source="Zoya", checked_on=date(2026, 12, 1), compliant=False)
    storage.upsert_security(eng, "FR0010112524", name="NEXITY")
    storage.merge_ticker_into_isin(eng, "FR0010112524", "NXI.PA")
    secs = storage.read(eng, storage.securities)
    assert list(secs["isin"]) == ["FR0010112524"] and secs.loc[0, "sector"] == "Immobilier"
    assert list(storage.read(eng, storage.sharia_status)["isin"]) == ["FR0010112524"]


def test_tarif_euronext_de_sophie_et_boursomarkets():
    assert fees.order_fee(500, "EURONEXT") == 1.99
    assert fees.order_fee(1000, "EURONEXT") == 6.0   # 0,60 %
    assert fees.order_fee(1000, "BOURSOMARKETS") == 0.0


def test_statuts_releves(tmp_path):
    from portefeuille import sharia_seed, storage
    eng = storage.get_engine(f"sqlite:///{tmp_path/'s.db'}")
    storage.upsert_security(eng, "FR001400J770", name="AIR FRANCE-KLM", ticker="AF.PA")
    assert sharia_seed.load_into(eng) == len(sharia_seed.FOUND)
    assert sharia_seed.load_into(eng) == 0  # pas de doublon
    st_ = [sharia.Status(r.isin, r.source, storage.to_date(r.checked_on), bool(r.compliant))
           for r in storage.read(eng, storage.sharia_status).itertuples()]
    assert sharia.evaluate("FR001400J770", st_, TODAY).state == sharia.NON_CONFORME
    assert sharia.evaluate("NTSK", st_, TODAY).buy_allowed
    assert sharia.evaluate("SPCX", st_, TODAY).state == sharia.NON_CONFORME


def test_adresse_supabase_normalisee():
    from portefeuille.storage import normalize_url
    assert normalize_url("postgresql://u:p@h:5432/postgres").startswith("postgresql+psycopg2://")
    assert normalize_url("postgres://u:p@h/db").startswith("postgresql+psycopg2://")
    assert normalize_url("sqlite:///x.db") == "sqlite:///x.db"


def test_csv_issu_de_captures_sans_isin():
    text = "Nom;Code;Quantité;PRU;Cours\nNEXITY;NXI.PA;20;9,21;4,50\nNETSKOPE;NTSK;5;22,48;34,31\n"
    df = read_positions(text.encode("utf-8"))
    assert list(df["isin"]) == ["NXI.PA", "NTSK"] and list(df["ticker"]) == ["NXI.PA", "NTSK"]
    assert df.loc[0, "buying_price"] == 9.21


# ---------- Projections ----------
import numpy as np

from portefeuille import projection, signals


def _prices(growth_per_day=0.0003, days=3000, start="2010-01-01"):
    idx = pd.bdate_range(start, periods=days)
    return pd.Series(100 * (1 + growth_per_day) ** np.arange(days), index=idx)


def test_hypothese_ramenee_vers_le_long_terme_et_bornee():
    r = projection.monthly_returns(_prices(0.002))          # historique délirant (~65 %/an)
    a = projection.assumptions(r)
    assert a.annual_return == projection.MAX_RETURN
    assert projection.assumptions(pd.Series([0.01] * 5)).annual_return == projection.LONG_RUN_RETURN


def test_simulation_sans_risque_suit_le_calcul_a_la_main():
    a = projection.Assumptions(0.06, 1e-9, None, 0)
    df = projection.simulate(1000, 100, 2, a, order_fee=1.99)
    g = 1.06 ** (1 / 12)
    v = 1000.0
    for _ in range(24):
        v = v * g + 98.01
    assert df.iloc[-1]["central"] == pytest.approx(v, rel=1e-6)
    assert df.iloc[-1]["versé"] == 1000 + 24 * 100
    last = df.iloc[-1]
    assert last["prudent"] <= last["central"] <= last["favorable"]


def test_impot_seulement_sur_la_plus_value():
    assert projection.after_tax(1500, 1000, 0.314) == pytest.approx(1500 - 500 * 0.314)
    assert projection.after_tax(800, 1000, 0.314) == 800


def test_choc_dollar_baisse_la_valeur():
    a = projection.Assumptions(0.06, 1e-9, None, 0)
    base = projection.simulate(1000, 0, 5, a).iloc[-1]["central"]
    choc = projection.simulate(1000, 0, 5, a, fx_shock=-0.10, usd_share=1.0).iloc[-1]["central"]
    assert choc == pytest.approx(base * 0.9, rel=1e-6)


def test_titre_sans_historique_remplace_par_l_etf():
    etf = _prices(0.0003)
    r = projection.portfolio_returns({"A": pd.Series(dtype=float)}, {"A": 1.0}, etf)
    assert r.equals(projection.monthly_returns(etf).tail(180))


# ---------- Signaux ----------
def test_situation_et_historique_comparable():
    p = _prices(0.0004)
    st = signals.state(p)
    assert st.above_trend and st.drawdown == pytest.approx(0)
    an = signals.analogues(p)
    six = next(a for a in an if a.horizon == "6 mois")
    assert six.count > 5 and six.median > 0 and six.share_up == 1.0


def test_titre_a_sortir_est_toujours_sortir():
    p = _prices(0.0004)
    st, an = signals.state(p), signals.analogues(p)
    action, why = signals.decide(st, an, sharia_ok=True, sharia_state="conforme", to_exit=True, weight=0.1, max_weight=0.2)
    assert action == signals.SORTIR and "2 ordres" in why


def test_poids_trop_lourd_alleger_et_charia_a_revoir():
    assert signals.decide(None, [], sharia_ok=True, sharia_state="conforme", to_exit=False,
                          weight=0.5, max_weight=0.2)[0] == signals.ALLEGER
    assert signals.decide(None, [], sharia_ok=False, sharia_state="inconnu", to_exit=False,
                          weight=0.1, max_weight=0.2)[0] == signals.REVOIR



# ---------- Planning de l'actualité ----------
from portefeuille import news


def test_pastille_globale():
    assert news.overall(6, 2) == "🟢" and news.overall(2, 6) == "🔴"
    assert news.overall(4, 3) == "⚪" and news.overall(0, 0) == "⚪"


def test_ton_des_titres_fr_et_en():
    assert news.score("Air France-KLM chute après un avertissement") == -1
    assert news.score("Nvidia beats estimates, shares surge") == 1
    assert news.score("Assemblée générale le 12 mai") == 0


def test_regroupement_par_jour_et_par_mois():
    df = pd.DataFrame({"day": [date(2026, 3, 2)] * 3 + [date(2026, 5, 1)], "tone": [1, 1, -1, -1]})
    dd = news.daily(df)
    assert dd.loc[pd.Timestamp("2026-03-02"), "dot"] == "🟢"
    bm = news.by_month(df, 2026)
    assert bm.loc[2, "total"] == 3 and bm.loc[4, "dot"] == "🔴" and bm.loc[0, "total"] == 0


def test_nom_court_pour_la_recherche():
    assert news.search_name("AIR FRANCE-KLM SA") == "Air France-Klm"
