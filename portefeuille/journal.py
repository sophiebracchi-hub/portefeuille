"""Journal de décisions et bilan à 3, 6 et 12 mois comparé à « ne rien faire »."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import pandas as pd

from .duel import price_on

DECISIONS = ("suivi", "ignoré", "autre")
HORIZONS = {"3 mois": 91, "6 mois": 182, "12 mois": 365}


@dataclass
class Entry:
    day: date
    isin: str
    signal: str      # acheter, renforcer, alléger, revoir, vendre
    decision: str    # suivi, ignoré, autre
    reason: str
    price_eur: float  # cours au moment de la décision


def review(entry: Entry, prices_eur: pd.Series, today: date) -> dict[str, float | None]:
    """Variation du cours après la décision, pour chaque horizon déjà atteint.

    Pour un signal d'achat suivi, c'est le gain obtenu ; « ne rien faire » = 0 %.
    Pour une vente suivie, le gain est l'inverse (baisse évitée).
    """
    out: dict[str, float | None] = {}
    for label, days in HORIZONS.items():
        target = pd.Timestamp(entry.day) + pd.Timedelta(days=days)
        if target.date() > today:
            out[label] = None
            continue
        change = price_on(prices_eur, target.date()) / entry.price_eur - 1
        if entry.signal in ("alléger", "vendre"):
            change = -change
        out[label] = change
    return out


def verdict(change: float | None, decision: str) -> str:
    if change is None:
        return "pas encore"
    if decision == "suivi":
        return "bonne décision" if change > 0 else "moins bien que ne rien faire"
    if decision == "ignoré":
        return "bien d'avoir ignoré" if change <= 0 else "occasion manquée"
    return "—"
