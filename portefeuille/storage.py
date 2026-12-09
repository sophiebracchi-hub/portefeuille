"""Base de données. En ligne : Supabase (Postgres) via DATABASE_URL. En local : fichier SQLite."""
from __future__ import annotations

import json
import os
from datetime import date

import pandas as pd
from sqlalchemy import (Boolean, Column, Date, Float, Integer, MetaData, String, Table, Text,
                        create_engine, delete, insert, select, update)

from .config import DEFAULTS

meta = MetaData()

securities = Table(  # titres détenus ou surveillés
    "securities", meta,
    Column("isin", String(12), primary_key=True),
    Column("name", String(200)),
    Column("ticker", String(30)),       # code Yahoo Finance
    Column("currency", String(5)),
    Column("market", String(20)),       # US, EURONEXT, XETRA…
    Column("sector", String(80)),
    Column("watchlist", Boolean, default=False),
)

trades = Table(
    "trades", meta,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("isin", String(12)), Column("day", Date), Column("side", String(10)),
    Column("quantity", Float), Column("price_local", Float),
    Column("eur_rate", Float), Column("fees_eur", Float),
)

sharia_status = Table(
    "sharia_status", meta,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("isin", String(12)), Column("source", String(40)), Column("checked_on", Date),
    Column("compliant", Boolean), Column("purification_pct", Float),
)

dividends = Table(
    "dividends", meta,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("isin", String(12)), Column("day", Date),
    Column("gross_eur", Float), Column("withholding_pct", Float),
)

journal = Table(
    "journal", meta,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("day", Date), Column("isin", String(12)), Column("signal", String(20)),
    Column("decision", String(10)), Column("reason", Text), Column("price_eur", Float),
)

news_t = Table(  # actualités gardées pour le planning (semaine, mois, année)
    "news", meta,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("ticker", String(30)), Column("day", Date), Column("title", Text),
    Column("source", String(80)), Column("url", Text), Column("tone", Integer),
)

settings_t = Table("settings", meta, Column("key", String(60), primary_key=True), Column("value", Text))


def normalize_url(url: str) -> str:
    """Adresse Supabase « postgresql://… » -> pilote psycopg2 installé (SQLAlchemy 2.1 choisit psycopg 3 par défaut)."""
    url = url.strip()
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg2://" + url[len(prefix):]
    return url


def get_engine(url: str | None = None):
    url = normalize_url(url or os.environ.get("DATABASE_URL") or "sqlite:///portefeuille.db")
    eng = create_engine(url, pool_pre_ping=True)
    meta.create_all(eng)
    return eng


def read(eng, table: Table) -> pd.DataFrame:
    with eng.connect() as c:
        return pd.DataFrame(c.execute(select(table)).mappings().all(), columns=[col.name for col in table.c])


def add(eng, table: Table, **values) -> None:
    with eng.begin() as c:
        c.execute(insert(table).values(**values))


def remove(eng, table: Table, row_id: int) -> None:
    with eng.begin() as c:
        c.execute(delete(table).where(table.c.id == row_id))


def upsert_security(eng, isin: str, **values) -> None:
    with eng.begin() as c:
        exists = c.execute(select(securities.c.isin).where(securities.c.isin == isin)).first()
        if exists:
            if values:
                c.execute(update(securities).where(securities.c.isin == isin).values(**values))
        else:
            c.execute(insert(securities).values(isin=isin, **values))


def merge_ticker_into_isin(eng, isin: str, ticker: str | None) -> None:
    """Un titre ajouté à la surveillance par son code Yahoo, puis importé par le CSV (ISIN) :
    on fusionne les deux lignes et on garde l'ISIN."""
    if not ticker or ticker == isin:
        return
    with eng.begin() as c:
        old = c.execute(select(securities).where(securities.c.isin == ticker)).mappings().first()
        if not old:
            return
        c.execute(delete(securities).where(securities.c.isin == ticker))
        for t in (trades, sharia_status, dividends, journal):
            c.execute(update(t).where(t.c.isin == ticker).values(isin=isin))
        keep = {k: v for k, v in old.items() if k != "isin" and v is not None}
        c.execute(update(securities).where(securities.c.isin == isin).values(**keep))


def load_settings(eng) -> dict:
    with eng.connect() as c:
        stored = {r.key: json.loads(r.value) for r in c.execute(select(settings_t))}
    return {**DEFAULTS, **stored}


def save_setting(eng, key: str, value) -> None:
    with eng.begin() as c:
        c.execute(delete(settings_t).where(settings_t.c.key == key))
        c.execute(insert(settings_t).values(key=key, value=json.dumps(value)))


def to_date(v) -> date:
    return v if isinstance(v, date) else pd.Timestamp(v).date()


def save_news(eng, rows: list[dict]) -> int:
    """Ajoute les articles qui ne sont pas déjà enregistrés (même titre, même titre boursier)."""
    if not rows:
        return 0
    with eng.begin() as c:
        tickers = {r["ticker"] for r in rows}
        known = {(t, x) for t, x in c.execute(select(news_t.c.ticker, news_t.c.title).where(news_t.c.ticker.in_(tickers)))}
        new = [r for r in {(r["ticker"], r["title"]): r for r in rows}.values() if (r["ticker"], r["title"]) not in known]
        if new:
            c.execute(insert(news_t), new)
    return len(new)
