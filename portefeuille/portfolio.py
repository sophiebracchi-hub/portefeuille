"""Calculs du portefeuille : prix de revient, plus-values, poids, dividendes, purification.

Les achats et ventes sont des « lots » saisis par Sophie (le CSV n'a pas de dates).
Montants en euros ; le cours d'achat est en devise du titre, converti avec le taux du jour d'achat.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date


@dataclass
class Trade:
    isin: str
    day: date
    side: str            # "achat" ou "vente"
    quantity: float
    price_local: float   # cours en devise du titre
    eur_rate: float = 1.0  # unités de devise pour 1 € ce jour-là (1 si EUR)
    fees_eur: float = 0.0  # courtage + change

    @property
    def gross_eur(self) -> float:
        return self.quantity * self.price_local / self.eur_rate


@dataclass
class Position:
    isin: str
    quantity: float = 0.0
    cost_eur: float = 0.0        # prix de revient total, frais d'achat inclus
    realized_eur: float = 0.0    # plus-values réalisées, frais de vente déduits
    fees_eur: float = 0.0
    first_buy: date | None = None
    last_buy: date | None = None
    trades: list[Trade] = field(default_factory=list)

    @property
    def avg_cost_eur(self) -> float:
        return self.cost_eur / self.quantity if self.quantity else 0.0


def build_positions(trades: list[Trade]) -> dict[str, Position]:
    """Méthode du prix moyen pondéré (celle utilisée en France pour le compte-titres)."""
    pos: dict[str, Position] = {}
    for t in sorted(trades, key=lambda t: t.day):
        p = pos.setdefault(t.isin, Position(t.isin))
        p.trades.append(t)
        p.fees_eur += t.fees_eur
        if t.side == "achat":
            p.quantity += t.quantity
            p.cost_eur += t.gross_eur + t.fees_eur
            p.first_buy = p.first_buy or t.day
            p.last_buy = t.day
        elif t.side == "vente":
            if t.quantity > p.quantity + 1e-9:
                raise ValueError(f"Vente de {t.quantity} {t.isin} mais seulement {p.quantity} détenus")
            cost_out = p.avg_cost_eur * t.quantity
            p.realized_eur += t.gross_eur - t.fees_eur - cost_out
            p.cost_eur -= cost_out
            p.quantity -= t.quantity
        else:
            raise ValueError(f"Sens inconnu : {t.side}")
    return pos


def unrealized(p: Position, price_eur: float) -> tuple[float, float]:
    """(plus-value latente en €, en %)."""
    value = p.quantity * price_eur
    gain = value - p.cost_eur
    return gain, (gain / p.cost_eur if p.cost_eur else 0.0)


def weights(values: dict[str, float]) -> dict[str, float]:
    total = sum(values.values())
    return {k: (v / total if total else 0.0) for k, v in values.items()}


def sector_weights(values: dict[str, float], sectors: dict[str, str]) -> dict[str, float]:
    agg: dict[str, float] = {}
    for isin, v in values.items():
        s = sectors.get(isin) or "Inconnu"
        agg[s] = agg.get(s, 0.0) + v
    return weights(agg)


def net_dividend(gross_eur: float, withholding_pct: float) -> float:
    """Dividende après retenue à la source."""
    return round(gross_eur * (1 - withholding_pct), 2)


def purification(gross_dividend_eur: float, purification_pct: float) -> float:
    """Somme à donner : dividende brut × pourcentage de purification."""
    return round(gross_dividend_eur * purification_pct, 2)


def yearly_purification(dividends: list[tuple[date, float, float]], year: int) -> float:
    """dividends = [(date, dividende brut €, % purification)]."""
    return round(sum(purification(g, pct) for d, g, pct in dividends if d.year == year), 2)


def orders_in_month(trades: list[Trade], year: int, month: int) -> int:
    return sum(1 for t in trades if t.day.year == year and t.day.month == month)
