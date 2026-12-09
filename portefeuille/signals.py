"""Signaux expliqués, appuyés sur l'historique de chaque titre.

Pour chaque titre on décrit la situation du jour en deux mesures simples :
- tendance : cours au-dessus ou en dessous de sa moyenne des 200 derniers jours de bourse ;
- recul : écart avec le plus haut des 12 derniers mois.
Puis on cherche dans le passé du titre les jours qui ressemblaient à aujourd'hui (même tendance,
recul à ±7 points) et on regarde ce qui s'est passé 3, 6 et 12 mois après.
Ce n'est pas une prédiction : c'est « voilà ce que ce titre a fait, les fois où il était dans cet état ».
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

HORIZONS = {"3 mois": 63, "6 mois": 126, "12 mois": 252}
BAND = 0.07  # recul comparable : ±7 points

GARDER, RENFORCER, ALLEGER, REVOIR, SORTIR = "Garder", "Renforcer", "Alléger", "Revoir", "Sortir"


@dataclass
class State:
    last: float
    above_trend: bool
    drawdown: float          # recul depuis le plus haut 12 mois (négatif)
    change_6m: float | None
    since: pd.Timestamp


@dataclass
class Analog:
    horizon: str
    count: int
    median: float | None
    share_up: float | None


def state(prices: pd.Series) -> State | None:
    p = prices.dropna()
    if len(p) < 210:
        return None
    ma = p.rolling(200).mean()
    hi = p.rolling(252, min_periods=60).max()
    ch6 = float(p.iloc[-1] / p.iloc[-127] - 1) if len(p) > 127 else None
    return State(float(p.iloc[-1]), bool(p.iloc[-1] > ma.iloc[-1]), float(p.iloc[-1] / hi.iloc[-1] - 1), ch6, p.index[0])


def analogues(prices: pd.Series, gap_days: int = 21) -> list[Analog]:
    """Jours passés semblables à aujourd'hui et ce qui a suivi. Un jour retenu tous les 21 au plus,
    pour ne pas compter 20 fois le même épisode."""
    p = prices.dropna()
    st = state(p)
    if st is None:
        return []
    ma = p.rolling(200).mean()
    dd = p / p.rolling(252, min_periods=60).max() - 1
    similar = ((p > ma) == st.above_trend) & ((dd - st.drawdown).abs() <= BAND) & ma.notna()
    out = []
    for label, h in HORIZONS.items():
        fwd = p.shift(-h) / p - 1
        idx = np.flatnonzero((similar & fwd.notna()).to_numpy())
        picked, last = [], -gap_days
        for i in idx:
            if i - last >= gap_days:
                picked.append(i)
                last = i
        vals = fwd.iloc[picked]
        out.append(Analog(label, len(vals), float(vals.median()) if len(vals) else None,
                          float((vals > 0).mean()) if len(vals) else None))
    return out


def history_sentence(an: list[Analog], st: State | None) -> str:
    six = next((a for a in an if a.horizon == "6 mois"), None)
    if st is None or six is None or six.count < 5:
        return "Pas assez d'historique pour comparer."
    return (f"Les {six.count} fois où il était dans cette situation depuis {st.since.year}, "
            f"il a fait {six.median:+.0%} en médiane 6 mois plus tard, "
            f"et il était en hausse {round(six.share_up * 10)} fois sur 10.")


def situation(st: State | None) -> str:
    if st is None:
        return "Historique trop court."
    t = "au-dessus de sa tendance" if st.above_trend else "sous sa tendance"
    return f"Cours {t}, à {st.drawdown:.0%} de son plus haut sur 12 mois."


def decide(st: State | None, an: list[Analog], *, sharia_ok: bool, sharia_state: str, to_exit: bool,
           weight: float, max_weight: float) -> tuple[str, str]:
    """(action, raison en une phrase)."""
    six = next((a for a in an if a.horizon == "6 mois" and a.count >= 5), None)
    favorable = six is not None and six.median is not None and six.median > 0 and (six.share_up or 0) >= 0.55
    unfavorable = six is not None and six.median is not None and six.median < 0 and (six.share_up or 1) <= 0.45

    if to_exit or sharia_state == "non conforme":
        why = "marqué « à sortir »" if to_exit else "non conforme à la charia"
        if favorable:
            return SORTIR, (f"Titre {why}. L'historique montre souvent un rebond dans cette situation : "
                            "pas besoin de tout vendre dans la panique, une sortie en 2 ordres limités est possible.")
        return SORTIR, f"Titre {why}. L'historique ne montre pas de rebond fréquent : attendre n'est pas justifié."
    if weight > max_weight:
        return ALLEGER, f"Il pèse {weight:.0%} du portefeuille, au-dessus de ta limite de {max_weight:.0%}."
    if not sharia_ok:
        return REVOIR, "Statut charia à revérifier avant tout nouvel achat (Zoya ou Musaffa)."
    if st is None:
        return GARDER, "Trop peu d'historique pour un signal : on le garde sous surveillance."
    if favorable and st.drawdown <= -0.10:
        return RENFORCER, "En recul, et l'historique de ce titre a souvent été favorable après des reculs semblables."
    if unfavorable:
        return REVOIR, "Dans des situations semblables, ce titre a plus souvent baissé que monté les 6 mois suivants."
    return GARDER, "Rien d'anormal : tendance et historique ne demandent pas d'action."
