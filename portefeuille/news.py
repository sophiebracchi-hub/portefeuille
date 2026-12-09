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
        raw = yf.Ticker(ticker).get_news(count=max(n, 10)) or []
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


def score(title: str) -> int:
    """+1 plutôt positif, -1 plutôt négatif, 0 neutre (repérage par mots-clés FR et EN)."""
    p, n = len(POS.findall(title)), len(NEG.findall(title))
    return 1 if p > n else -1 if n > p else 0


def tone(title: str) -> str:
    return DOT[score(title)]


DOT = {1: "🟢", -1: "🔴", 0: "⚪"}


# ---------------------------------------------------------------- planning (semaine, mois, année)

def google_news(query: str, n: int = 100) -> list[Item]:
    """Flux RSS public de Google Actualités (français) : remonte plus loin que Yahoo."""
    import urllib.parse
    import xml.etree.ElementTree as ET
    url = ("https://news.google.com/rss/search?q=" + urllib.parse.quote(f'"{query}"')
           + "&hl=fr&gl=FR&ceid=FR:fr")
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=20) as r:
            root = ET.fromstring(r.read())
    except Exception:
        return []
    out = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        src = it.findtext("source") or ""
        if src and title.endswith(" - " + src):
            title = title[: -len(src) - 3]
        try:
            day = pd.to_datetime(it.findtext("pubDate"), utc=True)
        except Exception:
            day = None
        if title:
            out.append(Item(title, src, day, it.findtext("link")))
    return out[:n]


def search_name(name: str) -> str:
    """« AIR FRANCE-KLM SA » -> « Air France-KLM » : nom court pour la recherche."""
    n = re.sub(r"\b(SA|SE|INC\.?|CORP\.?|PLC|NV|AG|UCITS|ETF|ACC|USD|EUR|DIST)\b", "", name or "", flags=re.I)
    n = re.sub(r"\s+", " ", n).strip(" -.,")
    return n.title() if n.isupper() else n


def to_rows(ticker: str, items: list[Item]) -> list[dict]:
    return [{"ticker": ticker, "day": i.day.tz_convert("Asia/Dubai").date(), "title": i.title[:400],
             "source": (i.source or "")[:80], "url": (i.url or "")[:600], "tone": score(i.title)}
            for i in items if i.day is not None]


def daily(df: pd.DataFrame) -> pd.DataFrame:
    """Par jour : nombre d'articles positifs, négatifs, neutres et pastille globale."""
    if df.empty:
        return pd.DataFrame(columns=["pos", "neg", "neu", "total", "dot"])
    g = df.assign(day=pd.to_datetime(df["day"])).groupby("day")["tone"]
    out = pd.DataFrame({"pos": g.apply(lambda x: (x > 0).sum()), "neg": g.apply(lambda x: (x < 0).sum()),
                        "neu": g.apply(lambda x: (x == 0).sum())})
    out["total"] = out.sum(axis=1)
    out["dot"] = [overall(p, n) for p, n in zip(out.pos, out.neg)]
    return out


def overall(pos: int, neg: int) -> str:
    """Pastille d'une période : verte si nettement plus de bonnes nouvelles, rouge l'inverse, blanche sinon."""
    if pos == neg == 0:
        return DOT[0]
    if pos >= neg * 1.5 and pos > neg:
        return DOT[1]
    if neg >= pos * 1.5 and neg > pos:
        return DOT[-1]
    return DOT[0]


def by_month(df: pd.DataFrame, year: int) -> pd.DataFrame:
    """12 lignes : une par mois de l'année."""
    dd = daily(df)
    rows = []
    for m in range(1, 13):
        part = dd[(dd.index.year == year) & (dd.index.month == m)] if not dd.empty else dd
        p, n, z = int(part["pos"].sum()), int(part["neg"].sum()), int(part["neu"].sum())
        rows.append({"mois": m, "pos": p, "neg": n, "neu": z, "total": p + n + z, "dot": overall(p, n)})
    return pd.DataFrame(rows)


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
