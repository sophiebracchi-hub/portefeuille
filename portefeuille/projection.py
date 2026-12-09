"""Projections : combien pourrait valoir le portefeuille dans N années.

Méthode, volontairement simple et explicable :
1. On reconstruit les rendements mensuels passés du portefeuille actuel (poids d'aujourd'hui, en euros,
   donc l'effet euro/dollar est inclus). Un titre sans assez d'historique prend celui de l'ETF.
2. Le rendement retenu = moitié historique, moitié repère long terme (6 %/an pour les actions monde),
   borné entre -5 % et 12 %/an : un historique court ou exceptionnel ne doit pas faire rêver.
3. On simule 2 000 trajectoires mois par mois, avec les versements mensuels et leurs frais d'ordre.
4. On lit trois issues : prudente (1 chance sur 10 de faire moins), centrale, favorable (1 sur 10 de faire mieux).
5. À la sortie : impôt sur la plus-value (flat tax), réglable.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

LONG_RUN_RETURN = 0.06   # repère : actions monde, long terme, par an
MIN_RETURN, MAX_RETURN = -0.05, 0.12
MIN_MONTHS = 36          # en dessous, l'historique d'un titre n'est pas utilisé


@dataclass
class Assumptions:
    annual_return: float      # rendement retenu, par an
    annual_vol: float         # volatilité, par an
    hist_return: float | None # rendement historique brut, par an
    months: int               # mois d'historique utilisés


def monthly_returns(prices: pd.Series) -> pd.Series:
    if prices is None or prices.empty:
        return pd.Series(dtype=float)
    m = prices.resample("ME").last().dropna()
    return m.pct_change().dropna()


def portfolio_returns(series: dict[str, pd.Series], weights: dict[str, float], fallback: pd.Series,
                      max_years: int = 15) -> pd.Series:
    """Rendements mensuels du portefeuille avec les poids d'aujourd'hui."""
    fb = monthly_returns(fallback)
    cols = {}
    for k, w in weights.items():
        if w <= 0:
            continue
        r = monthly_returns(series.get(k))
        cols[k] = r if len(r) >= MIN_MONTHS else fb
    if not cols:
        return fb.tail(max_years * 12)
    df = pd.DataFrame(cols)
    df = df.apply(lambda c: c.fillna(fb.reindex(df.index)))  # trous comblés par l'ETF
    df = df.dropna().tail(max_years * 12)
    total = sum(weights[k] for k in df.columns)
    return sum(df[k] * weights[k] / total for k in df.columns)


def assumptions(returns: pd.Series) -> Assumptions:
    if returns is None or len(returns) < 12:
        return Assumptions(LONG_RUN_RETURN, 0.16, None, 0 if returns is None else len(returns))
    hist = float((1 + returns).prod() ** (12 / len(returns)) - 1)
    vol = float(returns.std() * np.sqrt(12))
    used = min(MAX_RETURN, max(MIN_RETURN, 0.5 * hist + 0.5 * LONG_RUN_RETURN))
    return Assumptions(used, max(vol, 0.05), hist, len(returns))


def simulate(start_value: float, monthly: float, years: int, a: Assumptions, order_fee: float = 0.0,
             fx_shock: float = 0.0, usd_share: float = 0.0, n_paths: int = 2000, seed: int = 7) -> pd.DataFrame:
    """Trajectoires mensuelles. Renvoie, pour chaque mois : versé, prudent (p10), central (p50), favorable (p90).

    fx_shock : variation du dollar contre l'euro sur toute la durée (ex. -0.10), appliquée à la part en dollars.
    """
    months = max(1, int(years * 12))
    rng = np.random.default_rng(seed)
    mu_m = np.log(1 + a.annual_return) / 12
    sig_m = a.annual_vol / np.sqrt(12)
    # dérive corrigée pour que la médiane suive le rendement retenu
    shocks = rng.normal(mu_m, sig_m, size=(n_paths, months))
    fx_m = np.log(1 + fx_shock * usd_share) / months if fx_shock else 0.0
    growth = np.exp(shocks + fx_m)
    value = np.full(n_paths, float(start_value))
    invested = float(start_value)
    rows = []
    net_monthly = max(0.0, monthly - order_fee) if monthly > 0 else 0.0
    for m in range(months):
        value = value * growth[:, m] + net_monthly
        invested += monthly
        p10, p50, p90 = np.percentile(value, [10, 50, 90])
        rows.append({"mois": m + 1, "versé": invested, "prudent": p10, "central": p50, "favorable": p90})
    return pd.DataFrame(rows)


def after_tax(value: float, cost_basis: float, tax_rate: float) -> float:
    """Ce qui reste après la flat tax sur la plus-value (rien à payer en cas de perte)."""
    return round(value - max(0.0, value - cost_basis) * tax_rate, 2)


def summary(df: pd.DataFrame, cost_basis_now: float, monthly: float, tax_rate: float) -> dict:
    last = df.iloc[-1]
    basis = cost_basis_now + monthly * int(last["mois"])
    return {k: after_tax(float(last[k]), basis, tax_rate) for k in ("prudent", "central", "favorable")} | {
        "versé": float(last["versé"]), "base": basis}
