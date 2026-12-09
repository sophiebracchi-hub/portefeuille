"""Duel avec l'ETF islamique : mêmes versements, aux mêmes dates, simulés dans l'ETF."""
from __future__ import annotations

from datetime import date

import pandas as pd

from .fees import order_fee
from .portfolio import Trade


def price_on(prices: pd.Series, day: date) -> float:
    """Cours de clôture du jour, ou du dernier jour de bourse avant (jamais après)."""
    s = prices[prices.index <= pd.Timestamp(day)]
    if s.empty:
        raise ValueError(f"Pas de cours de l'ETF avant le {day}")
    return float(s.iloc[-1])


def simulate_etf(trades: list[Trade], etf_prices_eur: pd.Series, settings: dict | None = None,
                 market: str = "XETRA") -> pd.DataFrame:
    """Chaque achat : on investit le même montant (frais compris) dans l'ETF.
    Chaque vente : on retire de l'ETF le même montant net encaissé.

    etf_prices_eur : cours en euros indexés par date (idéalement dividendes réinvestis).
    Renvoie l'historique des parts détenues dans l'ETF.
    """
    units, rows = 0.0, []
    for t in sorted(trades, key=lambda t: t.day):
        px = price_on(etf_prices_eur, t.day)
        if t.side == "achat":
            cash = t.gross_eur + t.fees_eur  # ce que Sophie a vraiment dépensé
            fee = order_fee(cash, market, settings)
            units += (cash - fee) / px
        else:
            cash = t.gross_eur - t.fees_eur  # ce que Sophie a vraiment encaissé
            fee = order_fee(cash, market, settings)
            units -= min(units, (cash + fee) / px)
        rows.append({"date": t.day, "cash_eur": cash, "etf_fee_eur": fee, "etf_units": units})
    return pd.DataFrame(rows)


def etf_value(trades: list[Trade], etf_prices_eur: pd.Series, on: date, settings: dict | None = None) -> float:
    hist = simulate_etf([t for t in trades if t.day <= on], etf_prices_eur, settings)
    if hist.empty:
        return 0.0
    return float(hist["etf_units"].iloc[-1]) * price_on(etf_prices_eur, on)


def gap(portfolio_value_eur: float, net_dividends_eur: float, etf_value_eur: float) -> float:
    """Écart cumulé en € : (valeur des titres + dividendes nets reçus) − valeur de l'ETF équivalent.

    L'argent des ventes est le même des deux côtés (retiré du portefeuille et de l'ETF),
    il s'annule. Les dividendes de l'ETF sont inclus via des cours « dividendes réinvestis ».
    Positif = Sophie bat l'ETF.
    """
    return round(portfolio_value_eur + net_dividends_eur - etf_value_eur, 2)
