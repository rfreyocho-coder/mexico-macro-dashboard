"""Independent verification: python verify.py  -> VERIFICATION.md

For each of the 8 charts, fetch one observation straight from the original
source (own HTTP calls, nothing imported from update.py), compare it with the
value the dashboard shows (data/*.csv / meta.json) and write PASS or FAIL with
both numbers, the date and the source URL. Also recomputes one RER month by hand.
Exit code 1 if any check fails.
"""
from __future__ import annotations

import io
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
UA = {"User-Agent": "Mozilla/5.0 (mexico-macro-dashboard verify)"}
TOL = 0.011          # absolute tolerance (dashboard stores some values rounded to 2-3 decimals)


def tok(name: str) -> str:
    v = os.environ.get(name, "")
    if not v and (ROOT / ".env").exists():
        for line in (ROOT / ".env").read_text().splitlines():
            if line.startswith(name + "="):
                v = line.split("=", 1)[1].strip()
    return v


def bmx(series: str, start: str | None = None, end: str | None = None) -> tuple[list, str]:
    path = f"{series}/datos/{start}/{end}" if start else f"{series}/datos/oportuno"
    url = f"https://www.banxico.org.mx/SieAPIRest/service/v1/series/{path}"
    r = requests.get(url, headers={**UA, "Bmx-Token": tok("BANXICO_TOKEN")}, timeout=60)
    r.raise_for_status()
    return r.json()["bmx"]["series"][0]["datos"], url


def bmx_last(series: str) -> tuple[list, str]:
    """Latest numeric observation (Banxico marks missing days as 'N/E')."""
    end = datetime.now(timezone.utc).date()
    d, url = bmx(series, (end - timedelta(days=120)).isoformat(), end.isoformat())
    d = [x for x in d if re.fullmatch(r"-?[0-9.,]+", x["dato"])]
    return [d[-1]], url


def inegi_obs(ind: str) -> tuple[dict, str]:
    url = ("https://www.inegi.org.mx/app/api/indicadores/desarrolladores/jsonxml/INDICATOR/"
           f"{ind}/es/00/false/BIE-BISE/2.0/{{INEGI_TOKEN}}?type=json")
    r = requests.get(url.replace("{INEGI_TOKEN}", tok("INEGI_TOKEN")), headers=UA, timeout=60)
    r.raise_for_status()
    obs = {o["TIME_PERIOD"]: float(o["OBS_VALUE"]) for o in r.json()["Series"][0]["OBSERVATIONS"]
           if o["OBS_VALUE"] not in (None, "")}
    return obs, url


def bls(year: int) -> tuple[dict, str]:
    url = "https://api.bls.gov/publicAPI/v1/timeseries/data/CUUR0000SA0"
    key = tok("BLS_API_KEY")
    body = {"seriesid": ["CUUR0000SA0"], "startyear": str(year), "endyear": str(year)}
    if key:
        body["registrationkey"] = key
    r = requests.post(f"https://api.bls.gov/publicAPI/{'v2' if key else 'v1'}/timeseries/data/",
                      json=body, headers=UA, timeout=60)
    return {d["period"]: float(d["value"]) for d in r.json()["Results"]["series"][0]["data"]}, url


def csv(name: str) -> pd.DataFrame:
    return pd.read_csv(DATA / f"{name}.csv", parse_dates=["date"])


def p(t: pd.Timestamp) -> str:      # INEGI period string
    return f"{t.year}/{t.month:02d}"


rows, notes = [], []


def check(n: int, chart: str, what: str, dash: float, src: float, date: str, url: str, tol: float = TOL) -> None:
    ok = abs(dash - src) <= tol
    rows.append((n, chart, "PASS" if ok else "FAIL", what, dash, src, date, url))


def run() -> None:
    meta = json.loads((DATA / "meta.json").read_text())

    # 1 FX: latest FIX
    d, url = bmx_last("SF43718")
    date = pd.to_datetime(d[0]["fecha"], format="%d/%m/%Y")
    fx = csv("fx").set_index("date")["usdmxn"]
    check(1, "USD/MXN FIX", "FIX, MXN per USD", fx.get(date, float("nan")), float(d[0]["dato"]),
          date.date().isoformat(), url, 1e-4)

    # 2 RER: hand recomputation of the latest month
    rer = csv("rer").set_index("date")
    m = rer.index[-1]
    end = (m + pd.offsets.MonthEnd()).date().isoformat()
    days, url_fx = bmx("SF43718", m.date().isoformat(), end)
    e = sum(float(x["dato"]) for x in days) / len(days)
    mx, url_mx = inegi_obs("910392")
    us, url_us = bls(m.year)
    cpi_mx, cpi_us = mx[p(m)], us[f"M{m.month:02d}"]
    raw = cpi_mx / (e * cpi_us)
    idx = 100 * raw / rer["rer_raw"].mean()
    check(2, "Real exchange rate", "RER index (mean=100), recomputed by hand", rer.loc[m, "rer"], idx,
          m.strftime("%Y-%m"), "Banxico SF43718 + INEGI 910392 + BLS CUUR0000SA0", 1e-6)
    notes.append(
        f"**RER hand check, {m:%B %Y}.** E = average of {len(days)} daily FIX quotes = {e:.6f} MXN/USD "
        f"(dashboard {rer.loc[m, 'E']:.6f}); INPC = {cpi_mx:.3f} (dashboard {rer.loc[m, 'CPI_MX']:.3f}); "
        f"CPI-U = {cpi_us:.3f} (dashboard {rer.loc[m, 'CPI_US']:.3f}).  \n"
        f"RER = {cpi_mx:.3f} / ({e:.6f} × {cpi_us:.3f}) = {raw:.8f}. Full-sample mean of RER = "
        f"{rer['rer_raw'].mean():.8f} ({len(rer)} months). Index = 100 × {raw:.8f} / {rer['rer_raw'].mean():.8f} "
        f"= **{idx:.4f}** vs dashboard **{rer.loc[m, 'rer']:.4f}**.")

    # 3 Inflation: headline YoY latest month
    inf = csv("inflation").set_index("date")
    m = inf.index[-1]
    yy = 100 * (mx[p(m)] / mx[p(m - pd.DateOffset(years=1))] - 1)
    check(3, "Headline inflation", "INPC YoY %", inf.loc[m, "headline_yoy"], yy, m.strftime("%Y-%m"), url_mx)

    # 4 Policy rate: latest Banxico target and Fed upper bound
    d, url = bmx_last("SF61745")
    pol = csv("policy")
    last_bx = pol.dropna(subset=["banxico_target"]).iloc[-1]
    check(4, "Banxico target rate", "target rate %", last_bx["banxico_target"], float(d[0]["dato"]),
          pd.to_datetime(d[0]["fecha"], format="%d/%m/%Y").date().isoformat(), url, 1e-9)
    last_fed = pol.dropna(subset=["fed_upper"]).iloc[-1]
    try:   # cross-check the Fed-page level against the FRED mirror (independent dataset)
        fred = pd.read_csv(io.StringIO(requests.get("https://fred.stlouisfed.org/graph/fredgraph.csv?id=DFEDTARU",
                                                    headers=UA, timeout=60).text))
        notes.append(f"Fed funds upper bound: dashboard {last_fed['fed_upper']} on {last_fed['date'].date()}, "
                     f"FRED DFEDTARU {fred.iloc[-1, 1]} on {fred.iloc[-1, 0]} "
                     f"({'match' if abs(last_fed['fed_upper'] - float(fred.iloc[-1, 1])) < 1e-9 else 'MISMATCH'}).")
    except Exception as exc:  # noqa: BLE001
        notes.append(f"Fed funds upper bound cross-check skipped: FRED unreachable ({type(exc).__name__}).")

    # 5 Bonds: latest auction spread, recomputed from Banxico + Treasury directly
    d, url = bmx_last("SF44071")
    date = pd.to_datetime(d[0]["fecha"], format="%d/%m/%Y")
    turl = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/"
            f"{date.year}/all?type=daily_treasury_yield_curve&field_tdr_date_value={date.year}&page&_format=csv")
    t = pd.read_csv(io.StringIO(requests.get(turl, headers=UA, timeout=60).text))
    t["Date"] = pd.to_datetime(t["Date"], format="%m/%d/%Y")
    ust = t[t["Date"] <= date].sort_values("Date").iloc[-1]
    spread = 100 * (float(d[0]["dato"]) - ust["10 Yr"])
    b = csv("bonds").set_index("date")
    check(5, "Mbono 10y spread vs UST", "spread, bp", b.loc[date, "spread_bp"], spread, date.date().isoformat(),
          url + " ; " + turl, 0.06)
    notes.append(f"Spread inputs on {date.date()}: Mbono {d[0]['dato']}% (Banxico) − UST 10y {ust['10 Yr']}% "
                 f"(Treasury, {ust['Date'].date()}) = {spread:.1f} bp.")

    # 6 Activity: IGAE YoY latest month
    ig, url = inegi_obs("737121")
    act = csv("activity").set_index("date")
    m = act["igae_yoy"].dropna().index[-1]
    check(6, "IGAE", "IGAE YoY %", act.loc[m, "igae_yoy"], 100 * (ig[p(m)] / ig[p(m - pd.DateOffset(years=1))] - 1),
          m.strftime("%Y-%m"), url)

    # 7 Trade balance latest month
    tb, url = inegi_obs("897")
    tr = csv("trade").set_index("date")
    m = tr.index[-1]
    check(7, "Goods trade balance", "USD millions", tr.loc[m, "balance_usd_mn"], tb[p(m)], m.strftime("%Y-%m"), url, 0.051)

    # 8 Commodities: silver latest month from the World Bank file itself
    page = requests.get("https://www.worldbank.org/en/research/commodity-markets", headers=UA, timeout=60).text
    wurl = re.search(r"https?://[^\"' ]*CMO-Historical-Data-Monthly\.xlsx", page).group(0)
    raw = pd.read_excel(io.BytesIO(requests.get(wurl, headers=UA, timeout=120).content),
                        sheet_name="Monthly Prices", header=None)
    col = raw.iloc[4].astype(str).tolist().index("Silver")
    last = raw.iloc[6:, [0, col]].dropna().iloc[-1]
    m = pd.to_datetime(str(last[0]).replace("M", "-"), format="%Y-%m")
    com = csv("commodities").set_index("date")
    check(8, "Silver (World Bank)", "USD per troy oz", com.loc[m, "silver_usd_oz"], float(last[col]),
          m.strftime("%Y-%m"), wurl)
    od, ourl = bmx_last("SI744")
    notes.append(f"Oil mix (Banxico SI744) latest daily: source {od[0]['dato']} USD/bbl on {od[0]['fecha']}, "
                 f"dashboard meta {meta['charts']['commodities']['latest_value']['oil_daily']} "
                 f"({'match' if abs(float(od[0]['dato']) - meta['charts']['commodities']['latest_value']['oil_daily']) < 1e-6 else 'MISMATCH'}).")


def write() -> int:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    meta = json.loads((DATA / "meta.json").read_text())
    out = [f"# Verification\n",
           f"Run: {now}. Dashboard data from refresh {meta.get('run_utc')} UTC. "
           "Each source value was fetched directly from the original API or file by `verify.py` "
           "(independent HTTP code, not the pipeline). Tokens are omitted from URLs.\n",
           "| # | Chart | Result | Item | Dashboard | Source | Date | Source URL |",
           "|---|---|---|---|---|---|---|---|"]
    for n, c, res, what, dsh, src, date, url in rows:
        out.append(f"| {n} | {c} | **{res}** | {what} | {dsh:.4f} | {src:.4f} | {date} | {url} |")
    out += ["", "## Extra checks", ""] + [f"- {x}" for x in notes] + [""]
    (ROOT / "VERIFICATION.md").write_text("\n".join(out))
    for r in rows:
        print(f"{r[2]}  {r[0]}. {r[1]}: dashboard {r[4]:.4f} vs source {r[5]:.4f} ({r[6]})")
    for x in notes:
        print("  ", re.sub(r"\*\*", "", x).replace("  \n", " "))
    return 0 if all(r[2] == "PASS" for r in rows) and not any("MISMATCH" in x for x in notes) else 1


if __name__ == "__main__":
    run()
    sys.exit(write())
