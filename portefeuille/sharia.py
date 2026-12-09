"""Filtre charia strict.

Chaque titre porte un ou plusieurs statuts saisis par Sophie (une ligne par source).
Règles :
- statut inconnu, vieux de plus de 3 mois, ou sources en désaccord -> aucun achat ;
- titre détenu devenu non conforme -> alerte prioritaire de sortie ;
- contrôle approximatif AAOIFI entre deux mises à jour -> alerte précoce.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .config import DEFAULTS

OK, NON_CONFORME, INCONNU, PERIME, DIVERGENT = "conforme", "non conforme", "inconnu", "périmé", "divergent"


@dataclass
class Status:
    isin: str
    source: str           # Zoya, Musaffa…
    checked_on: date
    compliant: bool
    purification_pct: float = 0.0


@dataclass
class Verdict:
    state: str
    buy_allowed: bool
    reason: str
    purification_pct: float = 0.0


def evaluate(isin: str, statuses: list[Status], today: date, max_age_days: int | None = None) -> Verdict:
    max_age = max_age_days or DEFAULTS["sharia_status_max_age_days"]
    mine = [s for s in statuses if s.isin == isin]
    if not mine:
        return Verdict(INCONNU, False, "Aucun statut charia saisi.")
    # On garde le statut le plus récent de chaque source
    latest: dict[str, Status] = {}
    for s in mine:
        k = s.source.strip().lower()
        if k not in latest or s.checked_on > latest[k].checked_on:
            latest[k] = s
    current = list(latest.values())
    purif = max(s.purification_pct for s in current)
    if len({s.compliant for s in current}) > 1:
        detail = ", ".join(f"{s.source} : {'oui' if s.compliant else 'non'}" for s in current)
        return Verdict(DIVERGENT, False, f"Les sources ne sont pas d'accord ({detail}).", purif)
    if not current[0].compliant:
        return Verdict(NON_CONFORME, False, "Titre déclaré non conforme.", purif)
    newest = max(s.checked_on for s in current)
    age = (today - newest).days
    if age > max_age:
        return Verdict(PERIME, False, f"Dernière vérification il y a {age} jours (plus de 3 mois).", purif)
    return Verdict(OK, True, f"Conforme, vérifié il y a {age} jours.", purif)


def exit_alert(held: bool, verdict: Verdict) -> bool:
    """Alerte prioritaire : on détient un titre qui n'est plus conforme."""
    return held and verdict.state == NON_CONFORME


def aaoifi_check(market_cap: float | None, interest_debt: float | None, interest_cash: float | None,
                 max_ratio: float | None = None) -> tuple[bool | None, str]:
    """Contrôle approximatif : dette à intérêt et liquidités à intérêt, chacune < 30 % de la capitalisation.

    Renvoie (True/False/None si données manquantes, explication).
    """
    limit = max_ratio or DEFAULTS["aaoifi_max_ratio"]
    if not market_cap or interest_debt is None or interest_cash is None:
        return None, "Données gratuites insuffisantes pour le contrôle."
    d, c = interest_debt / market_cap, interest_cash / market_cap
    ok = d < limit and c < limit
    msg = f"Dette {d:.0%} et liquidités {c:.0%} de la capitalisation (limite {limit:.0%})."
    return ok, msg if ok else "Alerte précoce : " + msg
