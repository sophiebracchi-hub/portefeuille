"""Actualité de chaque titre (gratuite, via Yahoo Finance) et lecture par Claude si une clé est fournie.

Seuls le nom du titre, les titres d'articles et la situation de marché partent vers l'IA :
jamais de montant, de quantité ni de prix de revient.
"""
from __future__ import annotations

import json
import re
import urllib.request
from dataclasses import dataclass

import pandas as pd
import yfinance as yf

POS = re.compile(r"\b(beat|beats|surge|soar|jump|rall(y|ies)|upgrade|record|raise[sd]?|growth|strong|hausse|bondit|"
                 r"relève|contrat|wins?|profit)\b", re.I)
NEG = re.compile(r"\b(miss|misses|fall|falls|drop|plunge|slump|downgrade|cut|cuts|warn|warning|loss|lawsuit|probe|"
                 r"strike|baisse|chute|recule|grève|avertissement|perte|abaisse|enquête)\b", re.I)

MODEL = "claude-haiku-5-5"


@dataclass
class Item:
    title: str
    source: str
    day: pd.Timestamp | None
    url: str | None


def headlines(ticker: str, n: int = 6) -> list[Item]:
    try:
        raw = yf.Ticker(ticker).news or []
    except Exception:
        return []
    out = []
    for r in raw:
        c = r.get("content", r)
        title = c.get("title")
        if not title:
            continue
        day = c.get("pubDate") or c.get("providerPublishTime")
        try:
            day = pd.to_datetime(day, unit="s" if isinstance(day, (int, float)) else None, utc=True)
        except Exception:
            day = None
        prov = c.get("provider") or {}
        url = (c.get("canonicalUrl") or {}).get("url") or c.get("link")
        out.append(Item(title, prov.get("displayName") or c.get("publisher") or "", day, url))
    out.sort(key=lambda i: i.day or pd.Timestamp(0, tz="UTC"), reverse=True)
    return out[:n]


def tone(title: str) -> str:
    p, n = len(POS.findall(title)), len(NEG.findall(title))
    return "🟢" if p > n else "🔴" if n > p else "⚪"


def ai_reading(name: str, items: list[Item], situation: str, history: str, action: str, api_key: str) -> str:
    """Trois lignes courtes en français : ce qui se passe, effet possible, ce que dit l'historique."""
    titles = "\n".join(f"- {i.title} ({i.source})" for i in items) or "- aucune actualité récente"
    prompt = (f"Titre : {name}\nSituation de marché : {situation}\nHistorique : {history}\n"
              f"Signal de l'application : {action}\nActualités récentes :\n{titles}\n\n"
              "Réponds en français, en 3 lignes très courtes, sans jargon, sans conseil d'achat ou de vente personnel :\n"
              "1. Ce qui se passe : …\n2. Effet possible sur le cours : …\n3. À surveiller : …")
    body = json.dumps({"model": MODEL, "max_tokens": 300, "messages": [{"role": "user", "content": prompt}]}).encode()
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=body, headers={
        "x-api-key": api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.loads(r.read())
        return "".join(b.get("text", "") for b in data.get("content", [])).strip()
    except Exception as e:
        return f"Lecture indisponible ({type(e).__name__})."
