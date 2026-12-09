"""Réglages par défaut. Tout est modifiable dans l'écran Réglages (stocké en base)."""

DEFAULTS = {
    # Frais BoursoBank
    "us_fee_fixed_eur": 6.95,          # par ordre jusqu'au seuil
    "us_fee_threshold_eur": 6000.0,
    "us_fee_pct": 0.0012,              # au-delà du seuil : 0,12 % du montant
    "fx_fee_pct": 0.002,               # change EUR/USD ~0,2 %
    # Euronext : tarif de Sophie confirmé le 9 déc. 2026 (capture BoursoBank)
    "euronext_forfait": "1,99 € jusqu'à 500 €, puis 0,60 %",
    "euronext_fee_fixed_eur": 1.99,
    "euronext_fee_threshold_eur": 500.0,
    "euronext_fee_pct": 0.006,
    # Boursomarkets : sélection de titres et ETF sans frais de courtage
    "boursomarkets_fee_eur": 0.0,
    # Autres places européennes (Xetra pour l'ETF de référence)
    "other_eu_fee_fixed_eur": 9.90,
    "other_eu_fee_threshold_eur": 2000.0,
    "other_eu_fee_pct": 0.0049,
    # Fiscalité
    "us_withholding_pct": 0.30,
    # Profil
    "max_weight_line": 0.20,
    "max_weight_sector": 0.40,
    "min_lines": 8,
    "max_lines": 15,
    "max_orders_per_month": 4,
    # Charia
    "sharia_status_max_age_days": 90,
    "aaoifi_max_ratio": 0.30,
    # Budget
    "monthly_budget_usd": 20.0,
    # Projections
    "monthly_contribution_eur": 100.0,
    "projection_years": 10,
    "exit_tax_pct": 0.314,             # flat tax 2026 (résidente en France) ; 0 si non-résidente
    # Titres que Sophie veut sortir : ISIN, code Yahoo ou début du nom
    "exit_list": ["AF.PA", "AIR FRANCE", "ALBPK.PA", "BROADPEAK"],
}

# Le dirham est arrimé au dollar : 1 USD = 3,6725 AED (taux fixe officiel).
AED_PER_USD = 3.6725

# ETF de référence pour le duel
BENCHMARK = {
    "name": "iShares MSCI World Islamic UCITS ETF",
    "isin": "IE00B27YCN58",
    "ticker_eur": "IUSD.DE",   # Xetra, en euros
    "ticker_usd": "ISDW.L",    # Londres, en dollars, historique long
    "market": "XETRA",
}

DISCLAIMER = "Aide à la décision, pas un conseil en investissement."
