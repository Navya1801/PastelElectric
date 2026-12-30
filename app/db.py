"""Database layer. Postgres in production (Neon free tier), SQLite for local runs and tests.

Tables
- companies: one row per company, keyed by a normalised name, so a rerun or a duplicate Sheet row
  never creates a second record.
- signals: the raw evidence each source returned, one row per company + source (replaced on refresh).
- verdicts: every judgement ever made, so you can see how a call changed over time.
- runs: one row per pipeline run, used as a lock and as a log.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    select,
)
from sqlalchemy.orm import DeclarativeBase, Session, relationship, sessionmaker


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def company_key(name: str) -> str:
    """'Stripe, Inc.' and ' stripe ' are the same company."""
    k = name.lower().strip()
    k = re.sub(r"[,.]?\s*\b(inc|incorporated|ltd|limited|llc|pvt|private|corp|corporation|co|gmbh|plc)\b\.?", "", k)
    k = re.sub(r"[^a-z0-9]+", "-", k).strip("-")
    return k


class Base(DeclarativeBase):
    pass


class Company(Base):
    __tablename__ = "companies"
    id = Column(Integer, primary_key=True)
    key = Column(String(200), unique=True, nullable=False, index=True)
    name = Column(String(300), nullable=False)
    website = Column(String(500))
    input_hash = Column(String(64))          # hash of the Sheet input last judged
    status = Column(String(30), default="new")  # new | processing | done | error
    last_error = Column(Text)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)
    checked_at = Column(DateTime)
    signals = relationship("SignalRow", back_populates="company", cascade="all, delete-orphan")
    verdicts = relationship("Verdict", back_populates="company", cascade="all, delete-orphan",
                            order_by="Verdict.created_at")


class SignalRow(Base):
    __tablename__ = "signals"
    __table_args__ = (UniqueConstraint("company_id", "source", name="uq_signal_company_source"),)
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    source = Column(String(50), nullable=False)
    ok = Column(Integer, default=0)
    data = Column(JSON)
    error = Column(Text)
    fetched_at = Column(DateTime, default=utcnow)
    company = relationship("Company", back_populates="signals")


class Verdict(Base):
    __tablename__ = "verdicts"
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    fit = Column(String(40), nullable=False)
    confidence = Column(Float, nullable=False)
    reasoning = Column(Text)
    evidence = Column(JSON)
    follow_up = Column(Text)
    judge = Column(String(80))   # which model (or the rules fallback) made the call
    created_at = Column(DateTime, default=utcnow)
    company = relationship("Company", back_populates="verdicts")


class Run(Base):
    __tablename__ = "runs"
    id = Column(Integer, primary_key=True)
    trigger = Column(String(40))     # schedule | api | github | cli
    status = Column(String(20), default="running")  # running | done | failed
    started_at = Column(DateTime, default=utcnow)
    finished_at = Column(DateTime)
    summary = Column(JSON)
    owner = Column(String(24))        # which notebook the run was for ("main" is the Google Sheet one)


class User(Base):
    """An account. Passwords are stored only as scrypt hashes."""
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    email = Column(String(254), unique=True, nullable=False, index=True)
    pw_hash = Column(String(300), nullable=False)
    created_at = Column(DateTime, default=utcnow)


class AuthSession(Base):
    """A signed-in browser. Only a hash of the cookie's token is kept."""
    __tablename__ = "auth_sessions"
    token_hash = Column(String(64), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at = Column(DateTime, default=utcnow)
    expires_at = Column(DateTime, nullable=False)


class Share(Base):
    """Someone the owner shared a file with, by email, as a viewer or an editor."""
    __tablename__ = "shares"
    __table_args__ = (UniqueConstraint("file_id", "email"),)
    id = Column(Integer, primary_key=True)
    file_id = Column(String(24), nullable=False, index=True)
    email = Column(String(254), nullable=False, index=True)
    role = Column(String(10), default="view")    # view | edit
    created_at = Column(DateTime, default=utcnow)


class Workbook(Base):
    """A spreadsheet file made in the app, like a Google Sheets file. kind 'main' holds the extra
    sheets of the agent's Company research file; kind 'file' is a file someone made."""
    __tablename__ = "workbooks"
    id = Column(String(24), primary_key=True)
    kind = Column(String(10), default="file")
    name = Column(String(120), nullable=False)
    sheets = Column(JSON)   # [{"name": str, "cells": [[str]], "widths": [int]}]
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)
    owner = Column(Integer, index=True)            # users.id; a file is private to its owner
    link_access = Column(String(10), default="restricted")   # restricted | view | edit (anyone with the link)
    agent_table = Column(JSON)   # a notebook's own Companies table, for everyone but the Google Sheet owner


NEW_COLUMNS = {"workbooks": [("owner", "INTEGER"), ("link_access", "VARCHAR(10)"), ("agent_table", "JSON")],
               "runs": [("owner", "VARCHAR(24)")]}


def add_missing_columns(engine) -> None:
    """create_all makes new tables but never changes old ones, so add the new columns by hand."""
    from sqlalchemy import inspect, text
    insp = inspect(engine)
    tables = set(insp.get_table_names())
    for table, cols in NEW_COLUMNS.items():
        if table not in tables:
            continue
        have = {c["name"] for c in insp.get_columns(table)}
        for name, typ in cols:
            if name not in have:
                with engine.begin() as cx:
                    cx.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {typ}"))


_engines: dict[str, object] = {}


def get_engine(url: str):
    if url not in _engines:
        if url.startswith("sqlite:///"):
            path = url.replace("sqlite:///", "", 1)
            if path not in (":memory:", ""):
                Path(path).parent.mkdir(parents=True, exist_ok=True)
            engine = create_engine(url, connect_args={"check_same_thread": False})
        else:
            if url.startswith("postgres://"):
                url_fixed = "postgresql+psycopg://" + url[len("postgres://"):]
            elif url.startswith("postgresql://"):
                url_fixed = "postgresql+psycopg://" + url[len("postgresql://"):]
            else:
                url_fixed = url
            engine = create_engine(url_fixed, pool_pre_ping=True, pool_size=3, max_overflow=2)
        Base.metadata.create_all(engine)
        add_missing_columns(engine)
        _engines[url] = engine
    return _engines[url]


def session_factory(url: str) -> sessionmaker:
    return sessionmaker(bind=get_engine(url), expire_on_commit=False)


def upsert_company(s: Session, name: str, website: str | None) -> Company:
    key = company_key(name)
    c = s.scalar(select(Company).where(Company.key == key))
    if c is None:
        c = Company(key=key, name=name.strip(), website=website or None)
        s.add(c)
        s.flush()
    elif website and website != c.website:
        c.website = website
    return c


def save_signals(s: Session, company: Company, signals: list[dict]) -> None:
    existing = {sig.source: sig for sig in company.signals}
    for sig in signals:
        row = existing.get(sig["source"])
        if row is None:
            row = SignalRow(company_id=company.id, source=sig["source"])
            s.add(row)
        row.ok = 1 if sig.get("ok") else 0
        row.data = json.loads(json.dumps(sig.get("data") or {}, default=str))
        row.error = sig.get("error")
        row.fetched_at = utcnow()


def clear_interrupted(s: Session) -> int:
    """On startup nothing can still be running (one instance), so a 'running' run was cut off by a
    restart or redeploy. Mark it failed and put its half-done companies back in the queue."""
    n = 0
    for r in s.scalars(select(Run).where(Run.status == "running")).all():
        r.status, r.finished_at, n = "failed", utcnow(), n + 1
        r.summary = {"note": "interrupted by a restart"}
    for c in s.scalars(select(Company).where(Company.status == "processing")).all():
        c.status, c.last_error = "error", "interrupted by a restart; will retry"
    s.commit()
    return n


def start_run(s: Session, trigger: str, stale_minutes: int = 30, owner: str = "main") -> Run | None:
    """Take the run lock. Returns None if another run is still going (and isn't stale)."""
    cutoff = utcnow() - timedelta(minutes=stale_minutes)
    running = s.scalars(select(Run).where(Run.status == "running")).all()
    for r in running:
        if r.started_at and r.started_at < cutoff:
            r.status = "failed"
            r.finished_at = utcnow()
            r.summary = {"note": "marked failed: stale lock"}
        else:
            return None
    run = Run(trigger=trigger, status="running", owner=owner)
    s.add(run)
    s.commit()
    return run


def best_verdict(c):
    """The verdict to show: the newest one a model gave, or the newest of any kind if a model never answered."""
    if not c or not c.verdicts:
        return None
    good = [v for v in c.verdicts if v.judge != "rules-fallback"]
    return (good or c.verdicts)[-1]
