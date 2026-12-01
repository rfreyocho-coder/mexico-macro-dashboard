"""Basic data tests: python -m pytest -q test_data.py

1. No duplicated dates in any data/*.csv
2. No empty series (every CSV has rows; every column has at least one value)
3. Latest observation not older than the expected release lag of its source
"""
import json
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

DATA = Path(__file__).resolve().parent / "data"
FILES = ["fx", "rer", "inflation", "policy", "bonds", "ust10", "activity", "trade", "commodities"]

# Expected release lag (days from the reference date of the latest observation to today), per source.
LAG = {
    "FIX": 7,                      # Banxico FIX, published every business day
    "FIX monthly avg": 45,         # month start of the current/previous month
    "INPC": 75,                    # INEGI, ~9 days after the month ends
    "CPI-U": 75,                   # BLS, ~2 weeks after the month ends
    "RER": 75,                     # limited by INPC / CPI-U
    "Banxico target": 7,
    "Fed funds upper": 7,
    "Mbono 10y auction": 60,       # 10y auction every ~4-6 weeks
    "UST 10y": 7,
    "IGAE": 110,                   # INEGI, ~7-8 weeks after the month ends
    "GDP (quarter start)": 200,    # quarter start date; final GDP ~2 months after quarter end
    "Trade balance": 75,           # INEGI, ~4 weeks after the month ends
    "Oil mix (daily)": 14,
    "Oil mix (monthly avg)": 45,
    "Silver": 80,                  # World Bank Pink Sheet, first business days of the next month
}


@pytest.mark.parametrize("name", FILES)
def test_no_duplicate_dates(name):
    df = pd.read_csv(DATA / f"{name}.csv")
    dups = df["date"][df["date"].duplicated()]
    assert dups.empty, f"{name}: duplicated dates {list(dups[:5])}"


@pytest.mark.parametrize("name", FILES)
def test_not_empty(name):
    df = pd.read_csv(DATA / f"{name}.csv")
    assert len(df) > 10, f"{name}: only {len(df)} rows"
    empty = [c for c in df.columns if df[c].notna().sum() == 0]
    assert not empty, f"{name}: empty columns {empty}"


def latest_items():
    meta = json.loads((DATA / "meta.json").read_text())
    return [(k, lbl, d) for k, c in meta["charts"].items() for lbl, d in c.get("latest", {}).items()]


@pytest.mark.parametrize("chart,label,latest", latest_items())
def test_latest_within_release_lag(chart, label, latest):
    age = (date.today() - date.fromisoformat(latest)).days
    assert label in LAG, f"no release lag defined for {label}"
    assert age <= LAG[label], f"{chart}/{label}: latest {latest} is {age} days old (max {LAG[label]})"


def test_all_charts_ok():
    meta = json.loads((DATA / "meta.json").read_text())
    assert len(meta["charts"]) == 8
    bad = {k: c.get("error") for k, c in meta["charts"].items() if c.get("status") != "ok"}
    assert not bad, f"stale charts: {bad}"
