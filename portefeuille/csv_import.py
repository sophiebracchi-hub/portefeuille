"""Lecture du CSV BoursoBank (onglet Positions > Exporter en CSV).

Le format exact sera ajusté sur l'exemple anonymisé de Sophie. En attendant,
on accepte plusieurs noms de colonnes possibles, le séparateur « ; »,
la virgule décimale et les encodages courants (UTF-8, Windows-1252).
"""
from __future__ import annotations

import io
import re
import unicodedata

import pandas as pd

# nom interne -> noms possibles dans le fichier (comparés sans accents ni casse)
ALIASES = {
    "name": ["name", "libelle", "valeur", "nom", "titre"],
    "isin": ["isin", "code isin"],
    "ticker": ["ticker", "code", "code yahoo", "symbole"],
    "quantity": ["quantity", "quantite", "qte", "nombre"],
    "buying_price": ["buyingprice", "pru", "prix de revient", "prix revient unitaire", "cours d'achat"],
    "last_price": ["lastprice", "cours", "dernier cours", "cours actuel"],
    "amount": ["amount", "valorisation", "montant", "valeur totale"],
    "currency": ["currency", "devise"],
}

FORBIDDEN_PATTERNS = re.compile(
    r"\b(TURBO|WARRANT|CERTIFICAT|CFD|MINI\s?FUTURE|LEVERAGE|LEVIER|DAILY\s?(2|3)X|[23]X|X[23]|SHORT|BEAR|BULL|INVERSE|ULTRA)\b",
    re.IGNORECASE,
)


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    return re.sub(r"[\s_]+", " ", s).strip().lower()


def parse_number(v) -> float | None:
    """'1 234,56 €' -> 1234.56 ; gère espaces insécables et signes %."""
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).replace(" ", "").replace(" ", "").replace(" ", "")
    s = re.sub(r"[€$%A-Za-z]", "", s)
    if not s or s in {"-", "--"}:
        return None
    if "," in s and "." in s:  # 1.234,56
        s = s.replace(".", "")
    s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def _decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ValueError("Encodage du fichier non reconnu")


def read_positions(raw: bytes) -> pd.DataFrame:
    """Renvoie un tableau propre : name, isin, quantity, buying_price, last_price, amount, currency, forbidden."""
    text = _decode(raw)
    df = pd.read_csv(io.StringIO(text), sep=";", dtype=str, keep_default_na=False)
    df.columns = [_norm(c) for c in df.columns]

    out = pd.DataFrame()
    for key, names in ALIASES.items():
        col = next((c for c in df.columns if c in [_norm(n) for n in names]), None)
        if col is not None:
            out[key] = df[col]
    missing = {"name", "quantity"} - set(out.columns)
    if "isin" not in out and "ticker" not in out:
        missing.add("isin (ou code)")
    if missing:
        raise ValueError(f"Colonnes introuvables dans le CSV : {', '.join(sorted(missing))}")
    if "ticker" in out:
        out["ticker"] = out["ticker"].str.strip().str.upper()
    else:
        out["ticker"] = None
    if "isin" not in out:  # fichier fait à partir de captures : le code Yahoo sert d'identifiant
        out["isin"] = out["ticker"]
    out["isin"] = out["isin"].where(out["isin"].str.strip() != "", out["ticker"])

    out = out[out["isin"].fillna("").str.strip() != ""].copy()
    out["name"] = out["name"].str.strip()
    out["isin"] = out["isin"].str.strip().str.upper()
    for c in ("quantity", "buying_price", "last_price", "amount"):
        if c in out:
            out[c] = out[c].map(parse_number)
    if "currency" not in out:
        out["currency"] = None
    out["forbidden"] = out["name"].map(lambda n: bool(FORBIDDEN_PATTERNS.search(n or "")))
    return out.reset_index(drop=True)
