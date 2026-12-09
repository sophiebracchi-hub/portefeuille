"""Frais d'ordre et de change. Toutes les sommes sont en euros."""
from __future__ import annotations

from .config import DEFAULTS


def _tiered(amount: float, fixed: float, threshold: float, pct: float) -> float:
    """Forfait fixe jusqu'au seuil, puis pourcentage du montant."""
    if amount <= 0:
        return 0.0
    return round(fixed if amount <= threshold else amount * pct, 2)


def order_fee(amount_eur: float, market: str, settings: dict | None = None) -> float:
    """Frais de courtage d'un ordre (hors change)."""
    s = {**DEFAULTS, **(settings or {})}
    m = (market or "").upper()
    if m == "BOURSOMARKETS":
        return round(s["boursomarkets_fee_eur"], 2)
    if m in {"US", "NYSE", "NASDAQ"}:
        return _tiered(amount_eur, s["us_fee_fixed_eur"], s["us_fee_threshold_eur"], s["us_fee_pct"])
    if m in {"EURONEXT", "PARIS", "AMSTERDAM", "BRUXELLES"}:
        return _tiered(amount_eur, s["euronext_fee_fixed_eur"], s["euronext_fee_threshold_eur"], s["euronext_fee_pct"])
    return _tiered(amount_eur, s["other_eu_fee_fixed_eur"], s["other_eu_fee_threshold_eur"], s["other_eu_fee_pct"])


def fx_fee(amount_eur: float, currency: str, settings: dict | None = None) -> float:
    """Frais de change : uniquement si le titre n'est pas coté en euros."""
    s = {**DEFAULTS, **(settings or {})}
    if (currency or "EUR").upper() == "EUR" or amount_eur <= 0:
        return 0.0
    return round(amount_eur * s["fx_fee_pct"], 2)


def total_cost(amount_eur: float, market: str, currency: str, settings: dict | None = None) -> float:
    """Coût total d'un ordre : courtage + change."""
    return round(order_fee(amount_eur, market, settings) + fx_fee(amount_eur, currency, settings), 2)
