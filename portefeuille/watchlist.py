"""Liste de surveillance : codes acceptés et liste de départ de Sophie."""
from __future__ import annotations

import re

from .csv_import import FORBIDDEN_PATTERNS

ISIN = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")
CRYPTO = re.compile(r"^[A-Z0-9]{2,10}-(EUR|USD|USDT|USDC|BTC)$")
BOURSO_MARKETS = {"US", "EURONEXT", "XETRA", "LSE", "MILAN", "MADRID", "SUISSE"}

# Liste de surveillance de départ (9 déc. 2026). Les cryptos de sa liste sont exclues (règle charia : actions et ETF).
STARTER = [
    # code, nom, devise, marché, secteur
    ("HIWS.PA", "HSBC MSCI World Islamic Screened ETF", "EUR", "EURONEXT", "ETF monde"),
    ("NTSK", "Netskope", "USD", "US", "Technologie"),
    ("NVDA", "NVIDIA", "USD", "US", "Technologie"),
    ("NXI.PA", "Nexity", "EUR", "EURONEXT", "Immobilier"),
    ("AF.PA", "Air France-KLM", "EUR", "EURONEXT", "Transport aérien"),
    ("ANT", "Anthropic", "USD", "US", "Technologie"),
    ("SPCX", "SpaceX", "USD", "US", "Aérospatial"),
    ("PAR.PA", "Paref", "EUR", "EURONEXT", "Immobilier"),
    ("AAPL", "Apple", "USD", "US", "Technologie"),
    ("SALIK.AE", "Salik", "AED", "DUBAI", "Infrastructures"),
    # Ajouts du 13 déc. 2026 : candidates du top 50 mondial conformes chez Zoya et Musaffa.
    # Les 5 valeurs de puces sont classées « Technologie » pour respecter la limite de 40 % par secteur.
    ("TSM", "TSMC", "USD", "US", "Technologie"),
    ("AVGO", "Broadcom", "USD", "US", "Technologie"),
    ("ASML.AS", "ASML", "EUR", "EURONEXT", "Technologie"),
    ("AMD", "AMD", "USD", "US", "Technologie"),
    ("LLY", "Eli Lilly", "USD", "US", "Santé"),
    ("JNJ", "Johnson & Johnson", "USD", "US", "Santé"),
    ("NOVN.SW", "Novartis", "CHF", "SUISSE", "Santé"),
    ("V", "Visa", "USD", "US", "Paiement"),
    ("MA", "Mastercard", "USD", "US", "Paiement"),
    ("KO", "Coca-Cola", "USD", "US", "Consommation"),
    ("PG", "Procter & Gamble", "USD", "US", "Consommation"),
]


def check_code(code: str) -> tuple[str | None, str | None, str]:
    """Renvoie (type, code normalisé, message). type = 'isin', 'ticker' ou None si refusé."""
    c = (code or "").strip().upper()
    if not c:
        return None, None, "Code vide."
    if CRYPTO.match(c):
        return None, c, "Cryptomonnaie : hors de tes règles (actions et ETF au comptant uniquement)."
    if FORBIDDEN_PATTERNS.search(c):
        return None, c, "Produit à levier ou dérivé : interdit par tes règles."
    if ISIN.match(c):
        return "isin", c, "ISIN reconnu."
    if re.fullmatch(r"[A-Z0-9.\-^=]{1,12}", c):
        return "ticker", c, "Code Yahoo Finance."
    return None, c, "Code non reconnu : donne un ISIN ou un code Yahoo Finance."


def market_warning(market: str | None) -> str | None:
    if isinstance(market, str) and market and market.upper() not in BOURSO_MARKETS:
        return f"Marché {market} : probablement pas accessible depuis ton compte-titres BoursoBank. Suivi seulement."
    return None
