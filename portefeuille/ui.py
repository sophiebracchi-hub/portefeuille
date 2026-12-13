"""Écrans de l'application. Une idée par écran, un bouton principal, zéro jargon."""
from __future__ import annotations

from datetime import date

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import os

from . import (duel, fees, fx, journal, market, news, portfolio, projection, sharia, sharia_seed, signals,
               storage, watchlist)
from .config import BENCHMARK, DEFAULTS
from .csv_import import read_positions
from .portfolio import Trade

# ---------------------------------------------------------------- style

def style():
    st.markdown("""
    <style>
      html, body, [class*="css"] {font-family: -apple-system, "SF Pro Display", "Helvetica Neue", Inter, sans-serif;}
      h1 {font-weight: 700; letter-spacing: -0.02em;}
      .big {font-size: 2.6rem; font-weight: 700; letter-spacing: -0.03em; line-height: 1.1;}
      .sub {color: #86868B; font-size: 0.95rem;}
      .pos {color: #30D158;} .neg {color: #FF453A;}
      .card {border-radius: 16px; padding: 14px 18px; background: rgba(128,128,128,0.10); margin: 8px 0;}
      .alert {border-left: 4px solid #FF453A;}
      .cal {display: grid; gap: 6px; margin: 8px 0 4px;}
      .cal7 {grid-template-columns: repeat(7, 1fr);} .cal4 {grid-template-columns: repeat(4, 1fr);}
      .cell {border-radius: 12px; padding: 8px 4px; text-align: center; background: rgba(128,128,128,0.08); min-height: 58px;}
      .cell.off {opacity: 0.3;} .cell.today {outline: 2px solid #0A84FF;}
      .cell .d {font-size: 0.75rem; color: #86868B;} .cell .dot {font-size: 1.25rem; line-height: 1.6;}
      .cell .n {font-size: 0.7rem; color: #86868B;} .head {font-size: 0.7rem; color: #86868B; text-align: center;}
      .foot {color: #86868B; font-size: 0.75rem; text-align: center; margin-top: 48px;}
    </style>""", unsafe_allow_html=True)


def eur(x: float, sign: bool = False) -> str:
    s = f"{x:+,.0f} €" if sign else f"{x:,.0f} €"
    return s.replace(",", " ")


def card(text: str, alert: bool = False):
    st.markdown(f"<div class='card{' alert' if alert else ''}'>{text}</div>", unsafe_allow_html=True)


# ---------------------------------------------------------------- données

@st.cache_resource
def engine():
    return storage.get_engine()


@st.cache_data(ttl=900, show_spinner=False)
def live_prices(tickers: tuple[str, ...]) -> dict[str, float]:
    return market.last_prices(list(tickers))


@st.cache_data(ttl=900, show_spinner=False)
def live_rates() -> dict[str, float]:
    return market.eur_rates()


@st.cache_data(ttl=3600, show_spinner=False)
def hist(ticker: str, start: str, adjusted: bool = False) -> pd.Series:
    return market.history(ticker, start=start, adjusted=adjusted)


def load():
    eng = engine()
    if not st.session_state.get("seeded"):
        storage.meta.create_all(eng)  # tables ajoutées après le démarrage du serveur (ex. news)
        try:
            sharia_seed.load_into(eng, create=False)
        except Exception:
            pass
        st.session_state["seeded"] = True
    d = {name: storage.read(eng, t) for name, t in {
        "securities": storage.securities, "trades": storage.trades, "sharia": storage.sharia_status,
        "dividends": storage.dividends, "journal": storage.journal}.items()}
    d["settings"] = storage.load_settings(eng)
    return eng, d


def trades_list(df: pd.DataFrame) -> list[Trade]:
    return [Trade(r.isin, storage.to_date(r.day), r.side, r.quantity, r.price_local, r.eur_rate or 1.0, r.fees_eur or 0.0)
            for r in df.itertuples()]


def statuses_list(df: pd.DataFrame) -> list[sharia.Status]:
    return [sharia.Status(r.isin, r.source, storage.to_date(r.checked_on), bool(r.compliant), r.purification_pct or 0.0)
            for r in df.itertuples()]


def price_eur(sec: pd.Series, prices: dict, rates: dict) -> float | None:
    p = prices.get(sec.ticker) if isinstance(sec.ticker, str) else None
    if p is None:
        return None
    try:
        return fx.to_eur(p, sec.currency or "EUR", rates)
    except KeyError:
        return None


def snapshot(d) -> pd.DataFrame:
    """Une ligne par titre détenu, avec valeur, plus-value, poids et statut charia."""
    pos = portfolio.build_positions(trades_list(d["trades"]))
    secs = d["securities"].set_index("isin") if not d["securities"].empty else pd.DataFrame()
    tickers = tuple(sorted({t for t in d["securities"]["ticker"].dropna() if t}))
    prices, rates = (live_prices(tickers), live_rates()) if tickers else ({}, {"EUR": 1.0})
    stats = statuses_list(d["sharia"])
    rows = []
    for isin, p in pos.items():
        if p.quantity <= 1e-9:
            continue
        sec = secs.loc[isin] if isin in secs.index else pd.Series({"name": isin, "ticker": None, "currency": "EUR", "sector": None})
        px = price_eur(sec, prices, rates)
        value = p.quantity * px if px is not None else p.cost_eur
        gain, pct = portfolio.unrealized(p, px) if px is not None else (0.0, 0.0)
        v = sharia.evaluate(isin, stats, date.today(), d["settings"]["sharia_status_max_age_days"])
        rows.append({"isin": isin, "Titre": sec.get("name") or isin, "Secteur": sec.get("sector") or "Inconnu",
                     "Quantité": p.quantity, "Prix de revient": p.cost_eur, "Cours €": px, "Valeur": value,
                     "Plus-value": gain, "Plus-value %": pct, "Charia": v.state, "Achat permis": v.buy_allowed,
                     "Charia détail": v.reason, "Dernier achat": p.last_buy, "Prix manquant": px is None,
                     "Code": sec.get("ticker") if isinstance(sec.get("ticker"), str) and sec.get("ticker") else None,
                     "Devise": (sec.get("currency") or "EUR"),
                     "À sortir": to_exit(isin, sec.get("ticker"), sec.get("name"), d["settings"])})
    df = pd.DataFrame(rows)
    if not df.empty:
        df["Poids"] = df["Valeur"] / df["Valeur"].sum()
    return df


def alerts(d, snap: pd.DataFrame) -> list[str]:
    s, out = d["settings"], []
    if snap.empty:
        return out
    for _, r in snap.iterrows():
        if r["À sortir"] and r["Charia"] != sharia.NON_CONFORME:
            out.insert(0, f"🔴 <b>À sortir</b> : {r['Titre']} (ta décision).")
            continue
        if r["Charia"] == sharia.NON_CONFORME:
            out.insert(0, f"🔴 <b>Sortie prioritaire</b> : {r['Titre']} n'est plus conforme.")
        elif r["Charia"] in (sharia.PERIME, sharia.DIVERGENT, sharia.INCONNU):
            out.append(f"🟠 {r['Titre']} : statut charia {r['Charia']}. {r['Charia détail']}")
        if r["Poids"] > s["max_weight_line"]:
            out.append(f"🟠 {r['Titre']} pèse {r['Poids']:.0%} (maximum {s['max_weight_line']:.0%}).")
        if r["Prix manquant"]:
            out.append(f"⚪ Pas de cours en direct pour {r['Titre']} : vérifie son code dans Réglages.")
    for sec, w in portfolio.sector_weights(dict(zip(snap["isin"], snap.Valeur)), dict(zip(snap["isin"], snap.Secteur))).items():
        if w > s["max_weight_sector"]:
            out.append(f"🟠 Secteur {sec} : {w:.0%} (maximum {s['max_weight_sector']:.0%}).")
    n = len(snap)
    if not s["min_lines"] <= n <= s["max_lines"]:
        out.append(f"⚪ {n} lignes : ton profil vise {s['min_lines']} à {s['max_lines']}.")
    today = date.today()
    k = portfolio.orders_in_month(trades_list(d["trades"]), today.year, today.month)
    if k > s["max_orders_per_month"]:
        out.append(f"🟠 {k} ordres ce mois-ci (repère : {s['max_orders_per_month']} maximum).")
    return out


def net_dividends_total(d) -> float:
    return float(sum(portfolio.net_dividend(r.gross_eur, r.withholding_pct or 0) for r in d["dividends"].itertuples()))


def etf_gap(d, snap: pd.DataFrame) -> tuple[float | None, float | None]:
    t = trades_list(d["trades"])
    if not t or snap.empty:
        return None, None
    start = min(x.day for x in t).strftime("%Y-%m-%d")
    etf = hist(BENCHMARK["ticker_eur"], start, adjusted=True)
    if etf.empty:
        return None, None
    ev = duel.etf_value(t, etf, date.today(), d["settings"])
    return duel.gap(float(snap["Valeur"].sum()), net_dividends_total(d), ev), ev


def to_exit(isin, ticker, name, settings) -> bool:
    """Titre dans la liste « à sortir » (par ISIN, code Yahoo ou début du nom)."""
    name_u = (name or "").upper()
    for code in settings.get("exit_list") or []:
        c = str(code).strip().upper()
        if c and (c == (isin or "").upper() or c == (ticker or "").upper() or name_u.startswith(c)):
            return True
    return False


def eur_history(ticker: str | None, currency: str | None, start: str = "2005-01-01", adjusted: bool = True) -> pd.Series:
    """Cours en euros (le change est inclus : c'est ce que tu vis vraiment)."""
    if not ticker:
        return pd.Series(dtype=float)
    s = hist(ticker, start, adjusted)
    cur = (currency or "EUR").upper()
    if s.empty or cur == "EUR":
        return s
    rate = hist(f"EUR{'GBP' if cur == 'GBX' else cur}=X", start)
    if rate.empty:
        return pd.Series(dtype=float)
    return (s / rate.reindex(s.index, method="ffill") / (100 if cur == "GBX" else 1)).dropna()


def usd_exposed(row) -> bool:
    """Part exposée au dollar : titres en dollars et ETF monde (sous-jacent surtout américain)."""
    return str(row["Devise"]).upper() == "USD" or "ETF" in str(row["Secteur"]).upper() or "WORLD" in str(row["Titre"]).upper()


def analyse(d, snap: pd.DataFrame) -> pd.DataFrame:
    """Une ligne par titre détenu : situation, historique comparable, signal et raison."""
    rows = []
    for _, r in snap.iterrows():
        p = hist(r["Code"], "2005-01-01", False) if r["Code"] else pd.Series(dtype=float)
        stt = signals.state(p) if not p.empty else None
        an = signals.analogues(p) if stt else []
        action, why = signals.decide(stt, an, sharia_ok=bool(r["Achat permis"]), sharia_state=r["Charia"],
                                     to_exit=bool(r["À sortir"]), weight=float(r["Poids"]),
                                     max_weight=d["settings"]["max_weight_line"])
        rows.append({"isin": r["isin"], "Titre": r["Titre"], "Code": r["Code"], "Signal": action, "Raison": why,
                     "Situation": signals.situation(stt), "Historique": signals.history_sentence(an, stt),
                     "analogues": an})
    order = {signals.SORTIR: 0, signals.ALLEGER: 1, signals.REVOIR: 2, signals.RENFORCER: 3, signals.GARDER: 4}
    df = pd.DataFrame(rows)
    return df.sort_values("Signal", key=lambda c: c.map(order)) if not df.empty else df


def run_projection(d, snap: pd.DataFrame, years: int, monthly: float, swap_exits: bool, fx_shock: float):
    """Simulation sur les poids d'aujourd'hui ; si swap_exits, les titres « à sortir » passent dans l'ETF."""
    s = d["settings"]
    etf = eur_history(BENCHMARK["ticker_eur"], "EUR")
    weights, series = {}, {}
    for _, r in snap.iterrows():
        key = "ETF" if (swap_exits and (r["À sortir"] or r["Charia"] == sharia.NON_CONFORME)) else r["isin"]
        weights[key] = weights.get(key, 0.0) + float(r["Poids"])
        if key != "ETF":
            series[key] = eur_history(r["Code"], r["Devise"])
    series["ETF"] = etf
    rets = projection.portfolio_returns(series, weights, etf)
    a = projection.assumptions(rets)
    usd = sum(float(r["Poids"]) for _, r in snap.iterrows() if usd_exposed(r) or (swap_exits and r["À sortir"]))
    fee = fees.total_cost(monthly, "EURONEXT", "EUR", s) if monthly > 0 else 0.0
    start = float(snap["Valeur"].sum())
    df = projection.simulate(start, monthly, years, a, order_fee=fee, fx_shock=fx_shock, usd_share=min(1.0, usd))
    summ = projection.summary(df, float(snap["Prix de revient"].sum()), monthly, float(s["exit_tax_pct"]))
    return df, summ, a, fee


INDICES = {  # repères utiles, cotés en euros ou en dollars sur Yahoo
    "MSCI World Islamic (ETF iShares)": (BENCHMARK["ticker_eur"], "EUR"),
    "S&P 500 (États-Unis)": ("^GSPC", "USD"),
    "Nasdaq 100 (tech US)": ("^NDX", "USD"),
    "CAC 40 (France)": ("^FCHI", "EUR"),
    "Euro Stoxx 50 (Europe)": ("^STOXX50E", "EUR"),
}


def run_single(d, ticker: str, currency: str, start: float, cost: float, years: int, monthly: float,
               fx_shock: float, market_code: str = "EURONEXT"):
    """Même simulation, sur un seul titre ou indice (versements placés dans ce titre)."""
    s = d["settings"]
    a = projection.assumptions(projection.monthly_returns(eur_history(ticker, currency)))
    usd = 1.0 if (currency or "").upper() == "USD" or ticker == BENCHMARK["ticker_eur"] or "WORLD" in ticker.upper() else 0.0
    fee = fees.total_cost(monthly, market_code or "EURONEXT", currency or "EUR", s) if monthly > 0 else 0.0
    df = projection.simulate(start, monthly, years, a, order_fee=fee, fx_shock=fx_shock, usd_share=usd)
    summ = projection.summary(df, cost, monthly, float(s["exit_tax_pct"]))
    return df, summ, a, fee


# ---------------------------------------------------------------- écrans

def page_today():
    eng, d = load()
    snap = snapshot(d)
    st.markdown("<div class='sub'>Valeur du portefeuille</div>", unsafe_allow_html=True)
    if snap.empty:
        st.markdown("<div class='big'>—</div>", unsafe_allow_html=True)
        st.info("Commence par importer ton CSV dans Portefeuille, puis saisis tes dates d'achat.")
        return
    total = float(snap["Valeur"].sum())
    usd = live_rates().get("USD")
    aed = f" · {fx.eur_to_aed(total, usd):,.0f} AED".replace(",", " ") if usd else ""
    st.markdown(f"<div class='big'>{eur(total)}</div><div class='sub'>{aed.strip(' ·')}</div>", unsafe_allow_html=True)

    g, _ = etf_gap(d, snap)
    st.markdown("<br><div class='sub'>Écart avec l'ETF islamique</div>", unsafe_allow_html=True)
    if g is None:
        st.markdown("<div class='big'>—</div>", unsafe_allow_html=True)
    else:
        cls = "pos" if g >= 0 else "neg"
        st.markdown(f"<div class='big {cls}'>{eur(g, sign=True)}</div>"
                    f"<div class='sub'>{'Tu fais mieux que l’ETF' if g >= 0 else 'L’ETF fait mieux que toi'}</div>",
                    unsafe_allow_html=True)

    st.subheader("À regarder")
    al = alerts(d, snap)
    for a in al[:3]:
        card(a, alert=a.startswith("🔴"))
    if not al:
        card("Rien d'urgent aujourd'hui.")
    st.subheader("Signaux")
    an = analyse(d, snap)
    todo = an[an["Signal"] != signals.GARDER] if not an.empty else an
    for r in todo.head(3).itertuples():
        card(f"<b>{r.Signal}</b> · {r.Titre}<br><span class='sub'>{r.Raison}</span>", alert=r.Signal == signals.SORTIR)
    if todo.empty:
        card("Tout est à garder aujourd'hui.")

    st.subheader("Projection")
    yrs, m = int(d["settings"]["projection_years"]), float(d["settings"]["monthly_contribution_eur"])
    _, summ, _, _ = run_projection(d, snap, yrs, m, swap_exits=True, fx_shock=0.0)
    card(f"Dans {yrs} ans, avec {eur(m)} par mois : <b>{eur(summ['central'])}</b> net d'impôt<br>"
         f"<span class='sub'>Prudent {eur(summ['prudent'])} · favorable {eur(summ['favorable'])}</span>")


def page_portfolio():
    eng, d = load()
    st.title("Portefeuille")

    with st.expander("Importer le CSV BoursoBank", expanded=d["securities"].empty):
        st.caption("BoursoBank > Positions > Exporter en CSV. Le fichier reste dans ta base privée.")
        f = st.file_uploader("Fichier export-positions-comptables", type=["csv"])
        if f is not None:
            try:
                pos = read_positions(f.getvalue())
            except ValueError as e:
                st.error(str(e))
                pos = None
            if pos is not None:
                st.dataframe(pos[["name", "isin", "quantity"]], hide_index=True, use_container_width=True)
                bad = pos[pos["forbidden"]]
                if not bad.empty:
                    st.error("Produits interdits détectés (levier, turbo, warrant…) : " + ", ".join(bad["name"]))
                st.caption("Le fichier n'a pas de dates d'achat. Tu peux partir du prix de revient affiché "
                           "par BoursoBank comme achat de départ, et corriger les dates plus tard.")
                start_day = st.date_input("Date de départ approximative", value=date.today(), format="DD/MM/YYYY")
                as_start = st.checkbox("Créer un achat de départ au prix de revient", value=d["trades"].empty)
                if st.button("Enregistrer ces titres", type="primary"):
                    known = set(d["securities"]["isin"]) if not d["securities"].empty else set()
                    for r in pos.itertuples():
                        extra = {"ticker": r.ticker} if r.ticker else {}
                        storage.upsert_security(eng, r.isin, name=r.name, **extra)
                        if not r.ticker and r.isin not in known:
                            guess = market.guess_security(r.isin)
                            if guess:
                                storage.upsert_security(eng, r.isin, **{k: v for k, v in guess.items() if v})
                                storage.merge_ticker_into_isin(eng, r.isin, guess.get("ticker"))
                        elif r.ticker and r.ticker != r.isin:
                            storage.merge_ticker_into_isin(eng, r.isin, r.ticker)
                        elif r.ticker and r.isin not in known:
                            starter = {c[0]: c for c in watchlist.STARTER}.get(r.ticker)
                            info = (dict(currency=starter[2], market=starter[3], sector=starter[4]) if starter
                                    else {k: v for k, v in market.guess_security(r.ticker).items() if v and k != "ticker"})
                            if info:
                                storage.upsert_security(eng, r.isin, **info)
                        pru = getattr(r, "buying_price", None)
                        if as_start and r.quantity and pru:
                            # prix de revient BoursoBank : déjà en euros, frais et change compris
                            storage.add(eng, storage.trades, isin=r.isin, day=start_day, side="achat",
                                        quantity=r.quantity, price_local=pru, eur_rate=1.0, fees_eur=0.0)
                    st.session_state["csv_qty"] = dict(zip(pos["isin"], pos.quantity))
                    st.success("Titres enregistrés. Vérifie leurs codes et secteurs dans Réglages.")
                    st.rerun()

    snap = snapshot(d)
    csv_qty = st.session_state.get("csv_qty", {})
    if csv_qty:
        held = dict(zip(snap["isin"], snap["Quantité"])) if not snap.empty else {}
        gaps = {i: q - held.get(i, 0) for i, q in csv_qty.items() if abs(q - held.get(i, 0)) > 1e-6}
        if gaps:
            names = d["securities"].set_index("isin")["name"].to_dict()
            st.warning("Saisis les achats manquants (le CSV n'a pas les dates) : " +
                       ", ".join(f"{names.get(i, i)} ({q:+g})" for i, q in gaps.items()))

    if not snap.empty:
        show = snap[["Titre", "Valeur", "Plus-value", "Plus-value %", "Poids", "Charia"]].copy()
        st.dataframe(show, hide_index=True, use_container_width=True, column_config={
            "Valeur": st.column_config.NumberColumn(format="%.0f €"),
            "Plus-value": st.column_config.NumberColumn(format="%+.0f €"),
            "Plus-value %": st.column_config.NumberColumn(format="percent"),
            "Poids": st.column_config.ProgressColumn(format="percent", min_value=0, max_value=1)})
        sw = portfolio.sector_weights(dict(zip(snap["isin"], snap.Valeur)), dict(zip(snap["isin"], snap.Secteur)))
        st.caption("Par secteur : " + " · ".join(f"{k} {v:.0%}" for k, v in sorted(sw.items(), key=lambda x: -x[1])))

    st.subheader("Ajouter un ordre")
    secs = d["securities"]
    if secs.empty:
        st.caption("Importe d'abord le CSV.")
    else:
        labels = {f"{r.name} ({r.isin})": r for r in secs.itertuples()}
        with st.form("ordre", clear_on_submit=True):
            choice = st.selectbox("Titre", list(labels))
            c1, c2 = st.columns(2)
            side = c1.radio("Sens", ["achat", "vente"], horizontal=True)
            day = c2.date_input("Date", value=date.today(), format="DD/MM/YYYY")
            c3, c4 = st.columns(2)
            qty = c3.number_input("Quantité", min_value=0.0, step=1.0)
            price = c4.number_input("Cours (devise du titre)", min_value=0.0, step=0.01, format="%.4f")
            sec = labels[choice]
            cur = (sec.currency or "EUR").upper()
            rate = 1.0
            if cur != "EUR":
                fx_cur = "GBP" if cur == "GBX" else cur
                rate = st.number_input(f"Taux ce jour-là : 1 € = ? {fx_cur}", min_value=0.0001, value=live_rates().get(fx_cur, 1.0),
                                       format="%.4f")
            auto = st.checkbox("Calculer les frais automatiquement", value=True)
            manual = st.number_input("Frais réels (€), si décoché", min_value=0.0, step=0.01)
            if st.form_submit_button("Enregistrer l'ordre", type="primary") and qty > 0 and price > 0:
                price_main = price / 100 if cur == "GBX" else price  # pence -> livres
                gross = qty * price_main / rate
                fee = fees.total_cost(gross, sec.market or "", cur, d["settings"]) if auto else manual
                storage.add(eng, storage.trades, isin=sec.isin, day=day, side=side, quantity=qty,
                            price_local=price_main, eur_rate=rate, fees_eur=fee)
                st.success(f"Ordre enregistré. Frais : {fee:.2f} €.")
                st.rerun()

    st.subheader("Dividendes et purification")
    if not secs.empty:
        with st.form("div", clear_on_submit=True):
            choice = st.selectbox("Titre", [f"{r.name} ({r.isin})" for r in secs.itertuples()], key="divsel")
            c1, c2 = st.columns(2)
            dday = c1.date_input("Date de versement", value=date.today(), format="DD/MM/YYYY")
            gross = c2.number_input("Dividende brut (€)", min_value=0.0, step=0.01)
            isin = choice.split("(")[-1].rstrip(")")
            default_wh = d["settings"]["us_withholding_pct"] if isin.startswith("US") else 0.0
            wh = st.number_input("Retenue à la source", min_value=0.0, max_value=1.0, value=float(default_wh), format="%.2f")
            if st.form_submit_button("Ajouter le dividende") and gross > 0:
                storage.add(eng, storage.dividends, isin=isin, day=dday, gross_eur=gross, withholding_pct=wh)
                st.rerun()
    if not d["dividends"].empty:
        verdicts = {i: sharia.evaluate(i, statuses_list(d["sharia"]), date.today()).purification_pct
                    for i in d["dividends"]["isin"].unique()}
        dv = d["dividends"].copy()
        dv["Net"] = [portfolio.net_dividend(g, w or 0) for g, w in zip(dv.gross_eur, dv.withholding_pct)]
        dv["À donner"] = [portfolio.purification(g, verdicts.get(i, 0)) for g, i in zip(dv.gross_eur, dv["isin"])]
        year = date.today().year
        total = portfolio.yearly_purification(
            [(storage.to_date(r.day), r.gross_eur, verdicts.get(r.isin, 0)) for r in dv.itertuples()], year)
        card(f"Purification {year} : <b>{total:.2f} €</b> à donner · dividendes nets reçus : "
             f"{dv[pd.to_datetime(dv.day).dt.year == year]['Net'].sum():.2f} €")
        st.dataframe(dv[["day", "isin", "gross_eur", "Net", "À donner"]].rename(
            columns={"day": "Date", "isin": "ISIN", "gross_eur": "Brut"}), hide_index=True, use_container_width=True)

    if not d["trades"].empty:
        with st.expander("Historique des ordres"):
            st.dataframe(d["trades"], hide_index=True, use_container_width=True)
            rid = st.number_input("Supprimer l'ordre n°", min_value=0, step=1)
            if st.button("Supprimer") and rid:
                storage.remove(eng, storage.trades, int(rid))
                st.rerun()


def page_projection():
    eng, d = load()
    s = d["settings"]
    st.title("Projections")
    snap = snapshot(d)
    if snap.empty:
        st.info("Importe d'abord ton portefeuille.")
        return
    years = st.slider("Horizon (années)", 1, 25, int(s["projection_years"]))
    c1, c2 = st.columns(2)
    monthly = c1.number_input("Versement par mois (€)", min_value=0.0, step=25.0, value=float(s["monthly_contribution_eur"]))
    fx_shock = c2.select_slider("Dollar contre euro sur la période", options=[-0.2, -0.1, 0.0, 0.1, 0.2], value=0.0,
                                format_func=lambda x: "inchangé" if x == 0 else f"{x:+.0%}")
    held = {f"{r['Titre']} (détenu)": r for _, r in snap.iterrows() if r["Code"]}
    choice = st.selectbox("Projeter", ["Tout mon portefeuille", *held, *INDICES, "Autre code Yahoo…"])
    if choice == "Tout mon portefeuille":
        swap = st.toggle("Titres « à sortir » vendus et replacés dans l'ETF islamique", value=True)
        df, summ, a, fee = run_projection(d, snap, years, monthly, swap, fx_shock)
    else:
        if choice in held:
            r = held[choice]
            ticker, cur, mkt = r["Code"], r["Devise"], None
            secs = d["securities"].set_index("isin")
            mkt = secs.loc[r["isin"], "market"] if r["isin"] in secs.index else None
            start = st.number_input("Montant de départ (€)", min_value=0.0, step=100.0, value=round(float(r["Valeur"]), 0),
                                    help="Par défaut : ce que vaut ta ligne aujourd'hui.")
            cost = float(r["Prix de revient"]) * (start / float(r["Valeur"])) if float(r["Valeur"]) else start
            if r["À sortir"] or r["Charia"] == sharia.NON_CONFORME:
                st.caption("⚠️ Titre à sortir ou non conforme : projection pour information seulement.")
        else:
            if choice in INDICES:
                ticker, cur = INDICES[choice]
            else:
                c1, c2 = st.columns([2, 1])
                ticker = c1.text_input("Code Yahoo (ex. NVDA, MC.PA, ^GSPC)").strip().upper()
                cur = c2.selectbox("Devise", ["EUR", "USD", "GBP", "CHF"])
                if not ticker:
                    st.caption("Tape un code pour lancer la projection.")
                    return
            mkt = "US" if cur == "USD" else "EURONEXT"
            start = st.number_input("Montant de départ (€)", min_value=0.0, step=100.0, value=1000.0)
            cost = start
            if choice not in INDICES or choice.startswith(("S&P", "Nasdaq", "CAC", "Euro Stoxx")):
                st.caption("Indice ou titre sans filtre charia : repère de comparaison, pas un achat validé.")
        df, summ, a, fee = run_single(d, ticker, cur, start, cost, years, monthly, fx_shock, mkt or "EURONEXT")
        if a.months < 12:
            st.warning("Pas d'historique trouvé pour ce code : la projection utilise le repère de 6 %/an.")

    st.markdown(f"<div class='sub'>Dans {years} ans, scénario central, après impôt</div>"
                f"<div class='big'>{eur(summ['central'])}</div>"
                f"<div class='sub'>Prudent {eur(summ['prudent'])} · favorable {eur(summ['favorable'])} · "
                f"tu auras mis {eur(summ['base'])}</div>", unsafe_allow_html=True)

    x = df["mois"] / 12
    fig = go.Figure()
    fig.add_scatter(x=x, y=df["favorable"], line=dict(width=0), showlegend=False, hoverinfo="skip")
    fig.add_scatter(x=x, y=df["prudent"], fill="tonexty", fillcolor="rgba(10,132,255,0.12)", line=dict(width=0),
                    name="Prudent – favorable")
    fig.add_scatter(x=x, y=df["central"], name="Central", line=dict(color="#0A84FF", width=2.5))
    fig.add_scatter(x=x, y=df["versé"], name="Départ + versements", line=dict(color="#86868B", width=1.5, dash="dot"))
    fig.update_layout(margin=dict(l=0, r=0, t=10, b=0), height=320, legend=dict(orientation="h"),
                      xaxis_title="années", plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)")
    st.plotly_chart(fig, use_container_width=True)

    marks = sorted({1, 5, years} & set(range(1, years + 1)))
    tab = pd.DataFrame([{"Dans": f"{y} an{'s' if y > 1 else ''}",
                         "Prudent": eur(df.loc[y * 12 - 1, "prudent"]), "Central": eur(df.loc[y * 12 - 1, "central"]),
                         "Favorable": eur(df.loc[y * 12 - 1, "favorable"])} for y in marks])
    st.dataframe(tab, hide_index=True, use_container_width=True)
    hist_txt = f"historique {a.hist_return:+.1%}/an sur {a.months // 12} ans" if a.hist_return is not None else "historique trop court"
    st.caption(f"Hypothèse : {a.annual_return:+.1%}/an ({hist_txt}, ramené vers 6 %/an), volatilité {a.annual_vol:.0%}. "
               f"Frais par versement : {fee:.2f} €. Impôt à la sortie : {s['exit_tax_pct']:.1%} de la plus-value. "
               "Prudent = 1 chance sur 10 de faire moins ; favorable = 1 chance sur 10 de faire mieux. "
               "Les frais de gestion des ETF sont déjà dans leurs cours.")


def page_signals():
    eng, d = load()
    st.title("Signaux")
    snap = snapshot(d)
    if snap.empty:
        st.info("Importe d'abord ton portefeuille.")
        return
    an = analyse(d, snap)
    for r in an.itertuples():
        card(f"<b>{r.Signal}</b> · {r.Titre}<br>{r.Raison}<br>"
             f"<span class='sub'>{r.Situation} {r.Historique}</span>", alert=r.Signal == signals.SORTIR)
        rows = [{"Après": a.horizon, "Médiane": f"{a.median:+.0%}" if a.median is not None else "—",
                 "En hausse": f"{round(a.share_up * 10)} fois sur 10" if a.share_up is not None else "—",
                 "Cas": a.count} for a in r.analogues]
        if rows:
            with st.expander(f"Historique détaillé · {r.Titre}"):
                st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
    st.caption("Historique = les jours passés où le titre était dans la même situation (tendance et recul), "
               "et ce qu'il a fait ensuite. Le passé ne garantit rien.")


def _api_key() -> str | None:
    try:
        return st.secrets.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_API_KEY")
    except Exception:
        return os.environ.get("ANTHROPIC_API_KEY")


@st.cache_data(ttl=1800, show_spinner=False)
def cached_headlines(ticker: str) -> list:
    return news.headlines(ticker)


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def cached_reading(name, titles, situation, history, action, key) -> str:
    items = [news.Item(t, "", None, None) for t in titles]
    return news.ai_reading(name, items, situation, history, action, key)


JOURS = ["lun", "mar", "mer", "jeu", "ven", "sam", "dim"]
MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]


@st.cache_data(ttl=3600, show_spinner=False)
def collect(ticker: str, name: str) -> list[dict]:
    """Articles Yahoo + Google Actualités d'un titre (rafraîchis au plus une fois par heure)."""
    items = news.headlines(ticker, n=50) + news.google_news(news.search_name(name))
    return news.to_rows(ticker, items)


def _cell(label: str, dot: str, n: int, off: bool = False, today: bool = False) -> str:
    cls = "cell" + (" off" if off else "") + (" today" if today else "")
    return (f"<div class='{cls}'><div class='d'>{label}</div><div class='dot'>{dot if n else '·'}</div>"
            f"<div class='n'>{n or ''}</div></div>")


def planning(df: pd.DataFrame, view: str, ref: date) -> tuple[str, pd.DataFrame]:
    """HTML du planning et articles de la période."""
    dd = news.daily(df)
    get = lambda day: dd.loc[pd.Timestamp(day)] if pd.Timestamp(day) in dd.index else None  # noqa: E731
    today = date.today()
    if view == "Année":
        bm = news.by_month(df, ref.year)
        cells = "".join(_cell(MOIS[r.mois - 1], r.dot, r.total, today=(ref.year, r.mois) == (today.year, today.month))
                        for r in bm.itertuples())
        html = f"<div class='cal cal4'>{cells}</div>"
        start, end = date(ref.year, 1, 1), date(ref.year, 12, 31)
    else:
        if view == "Semaine":
            start = ref - pd.Timedelta(days=ref.weekday())
            days = [start + pd.Timedelta(days=i) for i in range(7)]
            end = days[-1]
        else:
            first = ref.replace(day=1)
            end = (pd.Timestamp(first) + pd.offsets.MonthEnd(0)).date()
            start = first
            grid0 = first - pd.Timedelta(days=first.weekday())
            ndays = ((end - grid0).days // 7 + 1) * 7
            days = [grid0 + pd.Timedelta(days=i) for i in range(ndays)]
        head = "".join(f"<div class='head'>{j}</div>" for j in JOURS)
        cells = ""
        for day in days:
            r = get(day)
            label = f"{day.day}" if view == "Mois" else f"{day.day:02d}/{day.month:02d}"
            cells += _cell(label, r["dot"] if r is not None else "", int(r["total"]) if r is not None else 0,
                           off=view == "Mois" and day.month != ref.month, today=day == today)
        html = f"<div class='cal cal7'>{head}{cells}</div>"
    period = df[(pd.to_datetime(df["day"]) >= pd.Timestamp(start)) & (pd.to_datetime(df["day"]) <= pd.Timestamp(end))] \
        if not df.empty else df
    return html, period


def page_news():
    eng, d = load()
    st.title("Actualité")
    snap = snapshot(d)
    if snap.empty:
        st.info("Importe d'abord ton portefeuille.")
        return
    codes = {r["Titre"]: r["Code"] for _, r in snap.iterrows() if r["Code"]}
    with st.spinner("Récupération des actualités…"):
        for name, code in codes.items():
            storage.save_news(eng, collect(code, name))
    stored = storage.read(eng, storage.news_t)

    c1, c2, c3 = st.columns([2, 2, 1.4])
    view = c1.segmented_control("Vue", ["Semaine", "Mois", "Année"], default="Mois", label_visibility="collapsed") or "Mois"
    who = c2.selectbox("Titre", ["Tous mes titres", *codes], label_visibility="collapsed")
    ref = c3.date_input("Autour du", value=date.today(), format="DD/MM/YYYY", label_visibility="collapsed")
    df = stored[stored["ticker"].isin(codes.values() if who == "Tous mes titres" else [codes[who]])]

    html, period = planning(df, view, ref)
    p, n, z = int((period["tone"] > 0).sum()), int((period["tone"] < 0).sum()), int((period["tone"] == 0).sum())
    verdict = {news.DOT[1]: "Plutôt positif", news.DOT[-1]: "Plutôt négatif", news.DOT[0]: "Mitigé"}[news.overall(p, n)]
    label = {"Semaine": f"Semaine du {(ref - pd.Timedelta(days=ref.weekday())):%d/%m/%Y}", "Mois": f"{MOIS[ref.month - 1]} {ref.year}".capitalize(),
             "Année": str(ref.year)}[view]
    st.markdown(f"<div class='sub'>{label}</div><div class='big'>{news.overall(p, n) if p + n + z else '·'} "
                f"{verdict if p + n + z else 'Aucune actualité'}</div>"
                f"<div class='sub'>{p} 🟢 · {n} 🔴 · {z} ⚪</div>", unsafe_allow_html=True)
    st.markdown(html, unsafe_allow_html=True)

    names = {v: k for k, v in codes.items()}
    if not period.empty:
        with st.expander(f"Les {min(len(period), 40)} dernières nouvelles de la période"):
            for r in period.sort_values("day", ascending=False).head(40).itertuples():
                link = f"<a href='{r.url}' target='_blank'>{r.title}</a>" if r.url else r.title
                st.markdown(f"{news.DOT[int(r.tone)]} {link} <span class='sub'>· {names.get(r.ticker, r.ticker)} · "
                            f"{pd.Timestamp(r.day):%d/%m} · {r.source}</span>", unsafe_allow_html=True)
    st.caption("🟢 plutôt positif · 🔴 plutôt négatif · ⚪ mitigé ou neutre · « · » pas d'article. "
               "Repérage par mots-clés dans les titres. Les mois passés se remplissent au fil des jours : "
               "chaque article trouvé est gardé dans ta base.")

    st.subheader("Par titre")
    key = _api_key()
    an = analyse(d, snap)
    read = bool(key) and st.toggle("Lecture par Claude (ce qui se passe, effet possible, à surveiller)", value=True)
    for r in an.itertuples():
        items = cached_headlines(r.Code) if r.Code else []
        with st.expander(f"{r.Titre}"):
            if read:
                with st.spinner("Lecture…"):
                    card(cached_reading(r.Titre, tuple(i.title for i in items), r.Situation, r.Historique,
                                        f"{r.Signal} : {r.Raison}", key).replace("\n", "<br>"))
            if not items:
                st.caption("Pas d'actualité récente trouvée.")
            for i in items:
                when = i.day.tz_convert("Asia/Dubai").strftime("%d/%m %H:%M") if i.day is not None else ""
                link = f"<a href='{i.url}' target='_blank'>{i.title}</a>" if i.url else i.title
                st.markdown(f"{news.tone(i.title)} {link} <span class='sub'>· {i.source} · {when}</span>",
                            unsafe_allow_html=True)
    if not key:
        st.caption("Pour la lecture par Claude : ajoute ANTHROPIC_API_KEY dans les secrets Streamlit. "
                   "Seuls les noms des titres et les titres d'articles sont envoyés, jamais tes montants.")


def page_duel():
    eng, d = load()
    st.title("Duel")
    st.caption(f"{BENCHMARK['name']} · mêmes versements, aux mêmes dates.")
    snap = snapshot(d)
    g, ev = etf_gap(d, snap)
    if g is None:
        st.info("Il faut au moins un achat daté pour lancer le duel.")
        return
    mine = float(snap["Valeur"].sum()) + net_dividends_total(d)
    cls = "pos" if g >= 0 else "neg"
    st.markdown(f"<div class='big {cls}'>{eur(g, sign=True)}</div>", unsafe_allow_html=True)
    c1, c2 = st.columns(2)
    c1.metric("Toi", eur(mine))
    c2.metric("L'ETF", eur(ev))

    # Courbe : valeur jour par jour des deux côtés
    t = trades_list(d["trades"])
    start = min(x.day for x in t).strftime("%Y-%m-%d")
    etf = hist(BENCHMARK["ticker_eur"], start, adjusted=True)
    secs = d["securities"].set_index("isin")
    curves = {}
    for isin in {x.isin for x in t}:
        if isin in secs.index and secs.loc[isin, "ticker"]:
            s = hist(secs.loc[isin, "ticker"], start)
            cur = (secs.loc[isin, "currency"] or "EUR").upper()
            if cur != "EUR" and not s.empty:
                rate = hist(f"EUR{'GBP' if cur == 'GBX' else cur}=X", start)
                s = s / rate.reindex(s.index, method="ffill") / (100 if cur == "GBX" else 1)
            curves[isin] = s
    days = etf.index
    mine_curve = pd.Series(0.0, index=days)
    for isin, s in curves.items():
        if s.empty:
            continue
        held = pd.Series(0.0, index=days)
        for x in t:
            if x.isin == isin:
                held[days >= pd.Timestamp(x.day)] += x.quantity if x.side == "achat" else -x.quantity
        mine_curve += held * s.reindex(days, method="ffill").fillna(0)
    hist_etf = duel.simulate_etf(t, etf, d["settings"])
    units = pd.Series(0.0, index=days)
    for r in hist_etf.itertuples():
        units[days >= pd.Timestamp(r.date)] = r.etf_units
    fig = go.Figure()
    fig.add_scatter(x=days, y=mine_curve, name="Toi", line=dict(color="#0A84FF", width=2.5))
    fig.add_scatter(x=days, y=units * etf, name="ETF", line=dict(color="#86868B", width=2))
    fig.update_layout(margin=dict(l=0, r=0, t=10, b=0), height=320, legend=dict(orientation="h"),
                      plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)")
    st.plotly_chart(fig, use_container_width=True)
    st.caption("Dividendes de l'ETF réinvestis ; tes dividendes nets sont ajoutés à ton total, pas à la courbe.")


def page_journal():
    eng, d = load()
    st.title("Journal")
    secs = d["securities"]
    if not secs.empty:
        with st.form("journal", clear_on_submit=True):
            choice = st.selectbox("Titre", [f"{r.name} ({r.isin})" for r in secs.itertuples()])
            c1, c2 = st.columns(2)
            signal = c1.selectbox("Signal", ["acheter", "renforcer", "alléger", "revoir", "vendre"])
            decision = c2.radio("Ma décision", list(journal.DECISIONS), horizontal=True)
            reason = st.text_input("Ma raison, en une phrase")
            price = st.number_input("Cours ce jour-là (€)", min_value=0.0, step=0.01)
            if st.form_submit_button("Noter", type="primary") and price > 0:
                storage.add(eng, storage.journal, day=date.today(), isin=choice.split("(")[-1].rstrip(")"),
                            signal=signal, decision=decision, reason=reason, price_eur=price)
                st.rerun()
    if d["journal"].empty:
        st.caption("Aucune décision notée pour l'instant.")
        return
    names = secs.set_index("isin")["name"].to_dict() if not secs.empty else {}
    tick = secs.set_index("isin")["ticker"].to_dict() if not secs.empty else {}
    rows = []
    for r in d["journal"].sort_values("day", ascending=False).itertuples():
        e = journal.Entry(storage.to_date(r.day), r.isin, r.signal, r.decision, r.reason, r.price_eur)
        rev = {}
        if tick.get(r.isin):
            s = hist(tick[r.isin], e.day.strftime("%Y-%m-%d"))
            if not s.empty:
                rev = journal.review(e, s, date.today())
        row = {"Date": e.day, "Titre": names.get(r.isin, r.isin), "Signal": r.signal, "Décision": r.decision,
               "Raison": r.reason}
        for h in journal.HORIZONS:
            v = rev.get(h)
            row[h] = "—" if v is None else f"{v:+.0%} · {journal.verdict(v, r.decision)}"
        rows.append(row)
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
    st.caption("« Ne rien faire » = 0 %. Les cours sont en devise du titre.")


def page_settings():
    eng, d = load()
    s = d["settings"]
    st.title("Réglages")

    st.subheader("Statuts charia")
    if st.button("Charger les statuts relevés par Claude (9 et 13 déc. 2026)"):
        n = sharia_seed.load_into(eng)
        st.success(f"{n} statuts ajoutés. Pense à saisir le % de purification depuis l'app Zoya ou Musaffa.")
        st.rerun()
    secs = d["securities"]
    if not secs.empty:
        with st.form("charia", clear_on_submit=True):
            choice = st.selectbox("Titre", [f"{r.name} ({r.isin})" for r in secs.itertuples()])
            c1, c2 = st.columns(2)
            source = c1.selectbox("Source", ["Zoya", "Musaffa", "Autre"])
            checked = c2.date_input("Vérifié le", value=date.today(), format="DD/MM/YYYY")
            c3, c4 = st.columns(2)
            ok = c3.radio("Statut", ["conforme", "non conforme"], horizontal=True) == "conforme"
            purif = c4.number_input("Purification (%)", min_value=0.0, max_value=100.0, step=0.01)
            if st.form_submit_button("Enregistrer le statut", type="primary"):
                storage.add(eng, storage.sharia_status, isin=choice.split("(")[-1].rstrip(")"), source=source,
                            checked_on=checked, compliant=ok, purification_pct=purif / 100)
                st.rerun()
        stats = statuses_list(d["sharia"])
        rows = []
        for r in secs.itertuples():
            v = sharia.evaluate(r.isin, stats, date.today(), s["sharia_status_max_age_days"])
            rows.append({"Titre": r.name, "Statut": v.state, "Achat permis": "oui" if v.buy_allowed else "non",
                         "Détail": v.reason, "Purification": f"{v.purification_pct:.2%}"})
        st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
        if st.button("Contrôle rapide des ratios (AAOIFI, approximatif)"):
            for r in secs.itertuples():
                if r.ticker:
                    ok, msg = sharia.aaoifi_check(*market.balance_sheet_ratios(r.ticker), s["aaoifi_max_ratio"])
                    (st.warning if ok is False else st.caption)(f"{r.name} : {msg}")
            st.caption("La dette totale sert d'approximation de la dette à intérêt. Ce contrôle ne remplace pas Zoya ou Musaffa.")

    st.subheader("Titres et liste de surveillance")
    with st.form("watch", clear_on_submit=True):
        c1, c2 = st.columns([2, 1])
        code = c1.text_input("ISIN ou code Yahoo (ex. NVDA, AF.PA)")
        if c2.form_submit_button("Ajouter"):
            kind, norm, msg = watchlist.check_code(code)
            if kind is None:
                st.error(msg)
            else:
                info = market.guess_security(norm)
                if kind == "ticker":
                    info["ticker"] = norm
                storage.upsert_security(eng, norm, watchlist=True, name=info.pop("name", None) or norm,
                                        **{k: v for k, v in info.items() if v})
                st.rerun()
    if st.button("Ajouter ma liste de départ"):
        for code, name, cur, mkt, sector in watchlist.STARTER:
            if secs.empty or code not in set(secs["isin"]) and code not in set(secs["ticker"].dropna()):
                storage.upsert_security(eng, code, name=name, ticker=code, currency=cur, market=mkt,
                                        sector=sector, watchlist=True)
        st.rerun()
    for r in secs.itertuples():
        w = watchlist.market_warning(r.market)
        if w:
            st.caption(f"{r.name} : {w}")
    if not secs.empty:
        edited = st.data_editor(secs, hide_index=True, use_container_width=True, disabled=["isin"], key="secs")
        if st.button("Enregistrer les titres"):
            for r in edited.itertuples():
                storage.upsert_security(eng, r.isin, name=r.name, ticker=r.ticker, currency=r.currency,
                                        market=r.market, sector=r.sector, watchlist=bool(r.watchlist))
            st.success("Enregistré.")
        st.caption("Code = code Yahoo Finance (ex. AAPL, MC.PA, IUSD.DE). Marché : US, EURONEXT, XETRA…")

    st.subheader("Projections et titres à sortir")
    with st.form("proj"):
        c1, c2, c3 = st.columns(3)
        m = c1.number_input("Versement mensuel (€)", min_value=0.0, step=25.0, value=float(s["monthly_contribution_eur"]))
        y = c2.number_input("Horizon par défaut (ans)", min_value=1, max_value=25, value=int(s["projection_years"]))
        t = c3.number_input("Impôt à la sortie (%)", min_value=0.0, max_value=60.0, value=float(s["exit_tax_pct"]) * 100,
                            help="31,4 % = flat tax 2026 pour une résidente en France.")
        ex = st.text_input("À sortir (codes ou noms, séparés par des virgules)", value=", ".join(s["exit_list"]))
        if st.form_submit_button("Enregistrer", type="primary"):
            storage.save_setting(eng, "monthly_contribution_eur", m)
            storage.save_setting(eng, "projection_years", int(y))
            storage.save_setting(eng, "exit_tax_pct", t / 100)
            storage.save_setting(eng, "exit_list", [c.strip() for c in ex.split(",") if c.strip()])
            st.success("Enregistré.")
            st.rerun()

    st.subheader("Frais et fiscalité")
    with st.form("frais"):
        vals = {}
        labels = {
            "euronext_forfait": "Forfait BoursoBank",
            "us_fee_fixed_eur": "Actions US : frais fixes (€)", "us_fee_threshold_eur": "Actions US : seuil (€)",
            "us_fee_pct": "Actions US : % au-delà", "fx_fee_pct": "Change : %",
            "euronext_fee_fixed_eur": "Euronext : frais fixes (€)", "euronext_fee_threshold_eur": "Euronext : seuil (€)",
            "euronext_fee_pct": "Euronext : % au-delà",
            "other_eu_fee_fixed_eur": "Autres places : frais fixes (€)", "other_eu_fee_threshold_eur": "Autres places : seuil (€)",
            "other_eu_fee_pct": "Autres places : % au-delà",
            "us_withholding_pct": "Retenue à la source US", "max_weight_line": "Poids max par action",
            "max_weight_sector": "Poids max par secteur", "max_orders_per_month": "Ordres max par mois",
        }
        for k, lab in labels.items():
            v = s[k]
            vals[k] = st.text_input(lab, value=v) if isinstance(v, str) else st.number_input(lab, value=float(v), format="%.4f")
        if st.form_submit_button("Enregistrer", type="primary"):
            for k, v in vals.items():
                storage.save_setting(eng, k, v)
            st.success("Réglages enregistrés.")
    st.caption("Marché « BOURSOMARKETS » dans la liste des titres = 0 € de courtage.")
    if s["euronext_forfait"] == "à confirmer":
        st.warning("Frais Euronext provisoires : indique ton forfait BoursoBank.")
