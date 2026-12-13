"""Statuts charia relevés par Claude le 9 déc. 2026 (complétés le 13 déc. 2026) sur les pages publiques de Musaffa et Zoya.

Les pages publiques ne donnent pas le % de purification : il reste à 0 (inconnu) tant que Sophie
ne l'a pas saisi. « Douteux » est enregistré comme non conforme (filtre strict).
Les dates sont celles affichées par la source (« décembre 2026 » -> 1er déc.), ou la date de consultation si absente.
"""
from datetime import date

# code Yahoo, nom, source, date, conforme
FOUND = [
    ("AF.PA", "Air France-KLM", "Musaffa", date(2026, 10, 1), False),
    ("NXI.PA", "Nexity", "Musaffa", date(2026, 10, 1), False),
    ("UBI.PA", "Ubisoft", "Musaffa", date(2026, 12, 1), False),
    ("ALBPK.PA", "Broadpeak", "Musaffa", date(2026, 11, 1), True),
    ("NTSK", "Netskope", "Musaffa", date(2026, 12, 1), True),
    ("NTSK", "Netskope", "Zoya", date(2026, 12, 8), True),
    ("NVDA", "NVIDIA", "Zoya", date(2026, 12, 9), True),
    ("AAPL", "Apple", "Zoya", date(2026, 12, 9), True),
    ("ANT", "Anthropic", "Musaffa", date(2026, 12, 1), False),
    ("ANT", "Anthropic", "Zoya", date(2026, 12, 9), False),
    ("SPCX", "SpaceX", "Musaffa", date(2026, 12, 1), False),   # douteux
    ("SPCX", "SpaceX", "Zoya", date(2026, 12, 8), False),      # douteux
    ("PAR.PA", "Paref", "Musaffa", date(2026, 12, 1), True),
    ("SALIK.AE", "Salik", "Musaffa", date(2026, 12, 1), True),
    ("HIWS.PA", "HSBC MSCI World Islamic Screened ETF", "Indice MSCI Islamic", date(2026, 12, 9), True),
    # 13 déc. 2026 : candidates du top 50 mondial (Musaffa affiche seulement « décembre 2026 »).
    ("NVDA", "NVIDIA", "Musaffa", date(2026, 12, 1), True),
    ("TSM", "TSMC", "Zoya", date(2026, 12, 12), True),
    ("TSM", "TSMC", "Musaffa", date(2026, 12, 1), True),
    ("AVGO", "Broadcom", "Zoya", date(2026, 12, 12), True),
    ("AVGO", "Broadcom", "Musaffa", date(2026, 12, 1), True),
    ("ASML.AS", "ASML", "Zoya", date(2026, 12, 13), True),
    ("ASML.AS", "ASML", "Musaffa", date(2026, 12, 1), True),
    ("AMD", "AMD", "Zoya", date(2026, 12, 12), True),
    ("AMD", "AMD", "Musaffa", date(2026, 12, 1), True),
    ("LLY", "Eli Lilly", "Zoya", date(2026, 12, 12), True),
    ("LLY", "Eli Lilly", "Musaffa", date(2026, 12, 1), True),
    ("JNJ", "Johnson & Johnson", "Zoya", date(2026, 12, 13), True),
    ("JNJ", "Johnson & Johnson", "Musaffa", date(2026, 12, 1), True),
    ("NOVN.SW", "Novartis", "Zoya", date(2026, 12, 13), True),
    ("NOVN.SW", "Novartis", "Musaffa", date(2026, 12, 1), True),
    ("V", "Visa", "Zoya", date(2026, 12, 12), True),
    ("V", "Visa", "Musaffa", date(2026, 12, 1), True),
    ("MA", "Mastercard", "Zoya", date(2026, 12, 13), True),
    ("MA", "Mastercard", "Musaffa", date(2026, 12, 1), True),
    ("KO", "Coca-Cola", "Zoya", date(2026, 12, 13), True),
    ("KO", "Coca-Cola", "Musaffa", date(2026, 12, 1), True),
    ("PG", "Procter & Gamble", "Zoya", date(2026, 12, 13), True),
    ("PG", "Procter & Gamble", "Musaffa", date(2026, 12, 1), True),
]


def load_into(eng, create: bool = True) -> int:
    """Ajoute les statuts aux titres correspondants (par ISIN ou code Yahoo). Renvoie le nombre ajouté.
    create=False : n'ajoute rien pour un titre absent de la base (chargement automatique)."""
    from . import storage
    secs = storage.read(eng, storage.securities)
    existing = storage.read(eng, storage.sharia_status)
    n = 0
    for code, name, source, day, ok in FOUND:
        match = secs[(secs["isin"] == code) | (secs["ticker"] == code)]
        key = match["isin"].iloc[0] if not match.empty else code
        if match.empty and not create:
            continue
        if match.empty:
            storage.upsert_security(eng, code, name=name, ticker=code)
            secs = storage.read(eng, storage.securities)
        dup = existing[(existing["isin"] == key) & (existing["source"] == source)
                       & (existing["checked_on"].astype(str) == day.isoformat())]
        if dup.empty:
            storage.add(eng, storage.sharia_status, isin=key, source=source, checked_on=day,
                        compliant=ok, purification_pct=0.0)
            n += 1
    return n
