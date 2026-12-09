"""Écrans de l'application. Une idée par écran, un bouton principal, zéro jargon."""
from __future__ import annotations

from datetime import date

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from . import duel, fees, fx, journal, market, portfolio, sharia, sharia_seed, storage, watchlist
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
                     "Charia détail": v.reason, "Dernier achat": p.last_buy, "Prix manquant": px is None})
    df = pd.DataFrame(rows)
    if not df.empty:
        df["Poids"] = df["Valeur"] / df["Valeur"].sum()
    return df


def alerts(d, snap: pd.DataFrame) -> list[str]:
    s, out = d["settings"], []
    if snap.empty:
        return out
    for _, r in snap.iterrows():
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
    st.caption("Arrivent avec la V2.")
    st.subheader("Actualité")
    st.caption("Arrive avec la V3.")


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


def page_signals():
    st.title("Signaux")
    st.info("Les signaux d'achat et de vente expliqués arrivent avec la V2, après le test sur l'historique.")


def page_news():
    st.title("Actualité")
    st.info("Le point du jour à 7 h (heure de Dubaï) arrive avec la V3.")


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
    if st.button("Charger les statuts relevés par Claude (9 déc. 2026)"):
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
