"""Cours et taux de change gratuits (Yahoo Finance via yfinance). Aucun montant personnel n'est envoyé."""
from __future__ import annotations

import pandas as pd
import yfinance as yf


def history(ticker: str, start: str = "2005-01-01", adjusted: bool = True) -> pd.Series:
    """Clôtures quotidiennes (dividendes réinvestis si adjusted)."""
    df = yf.download(ticker, start=start, auto_adjust=adjusted, progress=False, multi_level_index=False)
    if df.empty:
        return pd.Series(dtype=float)
    s = df["Close"].dropna()
    s.index = pd.to_datetime(s.index).tz_localize(None)
    return s


def last_prices(tickers: list[str]) -> dict[str, float]:
    out = {}
    for t in tickers:
        s = history(t, start=(pd.Timestamp.today() - pd.Timedelta(days=10)).strftime("%Y-%m-%d"), adjusted=False)
        if not s.empty:
            out[t] = float(s.iloc[-1])
    return out


def eur_rates() -> dict[str, float]:
    """Unités de devise pour 1 € (ex. USD: 1.08)."""
    rates = {"EUR": 1.0}
    for cur in ("USD", "GBP", "CHF"):
        s = history(f"EUR{cur}=X", start=(pd.Timestamp.today() - pd.Timedelta(days=10)).strftime("%Y-%m-%d"), adjusted=False)
        if not s.empty:
            rates[cur] = float(s.iloc[-1])
    if "USD" in rates:  # le dirham est arrimé au dollar
        from .config import AED_PER_USD
        rates["AED"] = rates["USD"] * AED_PER_USD
    return rates


def guess_security(isin: str) -> dict:
    """Retrouve le code Yahoo, la devise et le secteur à partir de l'ISIN (à vérifier par Sophie)."""
    try:
        quotes = yf.Search(isin, max_results=5).quotes
    except Exception:
        return {}
    if not quotes:
        return {}
    q = quotes[0]
    info = {"ticker": q.get("symbol"), "sector": q.get("sectorDisp") or q.get("sector")}
    try:
        fi = yf.Ticker(info["ticker"]).fast_info
        info["currency"] = fi.get("currency")
    except Exception:
        pass
    exch = (q.get("exchange") or "").upper()
    info["market"] = ("US" if exch in {"NMS", "NYQ", "NGM", "NCM", "ASE", "PCX", "BTS"}
                      else "EURONEXT" if exch in {"PAR", "AMS", "BRU", "LIS"}
                      else "XETRA" if exch in {"GER", "XETRA"} else exch or None)
    return info


def balance_sheet_ratios(ticker: str) -> tuple[float | None, float | None, float | None]:
    """(capitalisation, dette totale, liquidités et placements) pour le contrôle AAOIFI approximatif."""
    try:
        t = yf.Ticker(ticker)
        cap = t.fast_info.get("marketCap")
        bs = t.quarterly_balance_sheet
        col = bs.columns[0]
        debt = bs.loc["Total Debt", col] if "Total Debt" in bs.index else None
        cash_key = next((k for k in ("Cash Cash Equivalents And Short Term Investments", "Cash And Cash Equivalents")
                         if k in bs.index), None)
        cash = bs.loc[cash_key, col] if cash_key else None
        return cap, (float(debt) if debt is not None else None), (float(cash) if cash is not None else None)
    except Exception:
        return None, None, None
