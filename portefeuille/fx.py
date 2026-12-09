"""Conversions de devises."""
from __future__ import annotations

from .config import AED_PER_USD


def to_eur(amount: float, currency: str, eur_rates: dict[str, float]) -> float:
    """eur_rates[c] = combien d'unités de la devise c pour 1 euro (ex. USD: 1.08)."""
    c = (currency or "EUR").upper()
    if c == "EUR":
        return amount
    if c == "GBX":  # pence londoniens
        return amount / 100 / eur_rates["GBP"]
    return amount / eur_rates[c]


def eur_to_aed(amount_eur: float, usd_per_eur: float) -> float:
    """L'AED est arrimé au dollar, donc EUR -> USD -> AED."""
    return amount_eur * usd_per_eur * AED_PER_USD
