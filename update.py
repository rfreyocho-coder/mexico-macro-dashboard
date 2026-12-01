"""Mexico macro dashboard - data refresh.

Layout (top to bottom, same pattern as the RER and WACC apps):
    constants -> HTTP helper -> one fetch function per source -> transforms
    -> validation -> per-chart builders -> keep-last-good fallback -> main

Writes data/<chart>.csv and data/meta.json. If any source fails, the previous
CSV for that chart is kept, the chart is flagged stale in meta.json, and the
script exits with code 1 so the failure shows up in the GitHub Actions log.

Tokens come from environment variables (GitHub Secrets in CI, .env locally):
    BANXICO_TOKEN, INEGI_TOKEN
"""
from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import requests

# ----------------------------------------------------------------------------
# CONSTANTS
# ----------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
LOGS = ROOT / "logs"
META_PATH = DATA / "meta.json"
MTY = ZoneInfo("America/Monterrey")
HTTP_TIMEOUT = 40
RETRIES = 3
UA = {"User-Agent": "Mozilla/5.0 (mexico-macro-dashboard; educational)"}

BANXICO_API = "https://www.banxico.org.mx/SieAPIRest/service/v1/series"
BANXICO_WEB = ("https://www.banxico.org.mx/SieInternet/consultarDirectorioInternetAction.do"
               "?accion=consultarCuadro&locale=es&idCuadro={cuadro}")
INEGI_API = ("https://www.inegi.org.mx/app/api/indicadores/desarrolladores/jsonxml/INDICATOR/"
             "{id}/es/00/false/BIE-BISE/2.0/{token}?type=json")
INEGI_WEB = "https://www.inegi.org.mx/app/indicadores/?tm=0&ind={id}"
BLS_API = "https://api.bls.gov/publicAPI/v1/timeseries/data/"
BLS_WEB = "https://data.bls.gov/timeseries/CUUR0000SA0"
TREASURY_CSV = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
                "daily-treasury-rates.csv/{y}/all?type=daily_treasury_yield_curve"
                "&field_tdr_date_value={y}&page&_format=csv")
TREASURY_WEB = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
                "TextView?type=daily_treasury_yield_curve")
FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={id}"
FRED_WEB = "https://fred.stlouisfed.org/series/{id}"
WB_LANDING = "https://www.worldbank.org/en/research/commodity-markets"

# Series IDs (all confirmed, see SERIES.md)
BX_FIX = "SF43718"        # FIX, pesos per USD, daily
BX_TARGET = "SF61745"     # Banxico target overnight rate, daily
BX_M10 = "SF44071"        # 10y fixed-rate Bono M, weekly-auction yield
BX_OIL = "SI744"          # Mexican crude oil mix, USD/bbl, daily (source Pemex)
INEGI_INPC = "910392"     # INPC general, 2Q Jul 2018 = 100
INEGI_CORE = "910393"     # INPC subyacente (core)
INEGI_IGAE = "737121"     # IGAE total, original series, 2018 = 100
INEGI_GDP = "735879"      # Real GDP, original series, millions of 2018 pesos, quarterly
INEGI_TRADE = "897"       # Goods trade balance, original, USD millions, monthly
BLS_CPI = "CUUR0000SA0"   # CPI-U, U.S. city average, all items, NSA, 1982-84 = 100
FRED_UPPER = "DFEDTARU"   # Fed funds target range upper limit (from 2008-12-16)
FRED_SINGLE = "DFEDTAR"   # Fed funds single target (until 2008-12-15)
FOMC_PAGE = "https://www.federalreserve.gov/monetarypolicy/openmarket.htm"   # primary source for the Fed line

# Maximum acceptable age (days) of the latest observation, given each release lag
MAX_AGE = {"fix": 10, "rer": 75, "inflation": 75, "policy": 10, "fed": 10,
           "mbono": 75, "ust": 10, "igae": 110, "gdp": 200, "trade": 75,
           "oil": 15, "silver": 80}

log = logging.getLogger("update")


class SourceError(RuntimeError):
    pass


# ----------------------------------------------------------------------------
# HTTP
# ----------------------------------------------------------------------------
def get(url: str, headers: dict | None = None, **kw) -> requests.Response:
    last = None
    for attempt in range(1, RETRIES + 1):
        try:
            r = requests.get(url, headers={**UA, **(headers or {})}, timeout=HTTP_TIMEOUT, **kw)
            r.raise_for_status()
            return r
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(3 * attempt)
    raise SourceError(f"GET failed after {RETRIES} tries: {re.sub(r'[0-9a-f-]{30,}', '<token>', str(last))[:200]}")


def secret(name: str) -> str:
    v = os.environ.get(name, "").strip()
    if not v:
        env = ROOT / ".env"
        if env.exists():
            for line in env.read_text().splitlines():
                if line.startswith(name + "="):
                    v = line.split("=", 1)[1].strip()
    if not v:
        raise SourceError(f"missing secret {name}")
    return v


# ----------------------------------------------------------------------------
# FETCH (one function per source; each returns a pd.Series indexed by Timestamp)
# ----------------------------------------------------------------------------
def banxico(series_id: str, start: str = "1990-01-01") -> pd.Series:
    end = datetime.now(MTY).strftime("%Y-%m-%d")
    r = get(f"{BANXICO_API}/{series_id}/datos/{start}/{end}",
            headers={"Bmx-Token": secret("BANXICO_TOKEN"), "Accept": "application/json"})
    rows = r.json()["bmx"]["series"][0].get("datos", [])
    s = pd.Series({pd.to_datetime(d["fecha"], format="%d/%m/%Y"): d["dato"] for d in rows})
    s = pd.to_numeric(s.astype(str).str.replace(",", ""), errors="coerce").dropna()  # "N/E" -> NaN
    return s.sort_index()


def inegi(ind: str) -> pd.Series:
    r = get(INEGI_API.format(id=ind, token=secret("INEGI_TOKEN")))
    j = r.json()
    if not isinstance(j, dict) or "Series" not in j:
        raise SourceError(f"INEGI {ind}: {str(j)[:120]}")
    ser = j["Series"][0]
    freq = ser["FREQ"]
    out = {}
    for o in ser["OBSERVATIONS"]:
        if o["OBS_VALUE"] in (None, ""):
            continue
        y, p = o["TIME_PERIOD"].split("/")
        if freq == "4":            # quarterly: period 01..04 -> first month of the quarter
            date = pd.Timestamp(int(y), 3 * int(p) - 2, 1)
        else:                      # monthly
            date = pd.Timestamp(int(y), int(p), 1)
        out[date] = float(o["OBS_VALUE"])
    return pd.Series(out).sort_index()


def bls_cpi(start_year: int = 1990) -> pd.Series:
    """BLS public API (v1 without key: 25 calls/day/IP, 10 years per call; v2 if BLS_API_KEY is set).

    Incremental: if data/rer.csv already holds CPI-U history, only the last two years are
    requested (one call) and merged with the stored values (CPI-U NSA is not revised).
    """
    now = datetime.now(timezone.utc).year
    key = os.environ.get("BLS_API_KEY", "").strip()
    url = BLS_API.replace("/v1/", "/v2/") if key else BLS_API
    stored = pd.Series(dtype=float)
    if (DATA / "rer.csv").exists():
        old = pd.read_csv(DATA / "rer.csv", parse_dates=["date"])
        stored = pd.Series(old["CPI_US"].values, index=old["date"]).dropna()
    first = now - 1 if len(stored) > 300 else start_year
    out = {}
    for y0 in range(first, now + 1, 10):
        body = {"seriesid": [BLS_CPI], "startyear": str(y0), "endyear": str(min(y0 + 9, now))}
        if key:
            body["registrationkey"] = key
        j = requests.post(url, json=body, headers=UA, timeout=HTTP_TIMEOUT).json()
        if j.get("status") != "REQUEST_SUCCEEDED":
            raise SourceError(f"BLS: {j.get('message')}")
        for d in j["Results"]["series"][0]["data"]:
            if d["period"].startswith("M") and d["period"] != "M13" and d["value"] not in ("-", ""):
                out[pd.Timestamp(int(d["year"]), int(d["period"][1:]), 1)] = float(d["value"])
    new = pd.Series(out)
    merged = pd.concat([stored[~stored.index.isin(new.index)], new]).sort_index()
    if first != start_year:
        log.info("BLS incremental fetch %s-%s merged with %d stored months", first, now, len(stored))
    return merged


def treasury_10y(start_year: int) -> pd.Series:
    out = []
    for y in range(start_year, datetime.now(timezone.utc).year + 1):
        df = pd.read_csv(io.StringIO(get(TREASURY_CSV.format(y=y)).text))
        out.append(pd.Series(df["10 Yr"].values, index=pd.to_datetime(df["Date"], format="%m/%d/%Y")))
    return pd.concat(out).dropna().sort_index()


def fred(series_id: str) -> pd.Series:
    df = pd.read_csv(io.StringIO(get(FRED_CSV.format(id=series_id)).text))
    s = pd.Series(pd.to_numeric(df.iloc[:, 1], errors="coerce").values, index=pd.to_datetime(df.iloc[:, 0]))
    return s.dropna().sort_index()


def fomc_upper(start_year: int = 2007) -> pd.Series:
    """Fed funds target (upper limit of the range) at every FOMC change, from federalreserve.gov.

    The page lists each change under a year heading; 'Level (%)' is '3.75-4.00' or a single
    target such as '4.25'. Returns a step series of change dates plus today's date.
    """
    html = get(FOMC_PAGE).text
    out = {}
    for year, table in re.findall(r"<h4>(\d{4})</h4>(?:(?!<h4).)*?(<table.*?</table>)", html, flags=re.S):
        if int(year) < start_year:
            continue
        df = pd.read_html(io.StringIO(table))[0]
        for _, row in df.iterrows():
            day = re.sub(r"[^A-Za-z0-9 ]", "", str(row["Date"])).strip()
            level = re.findall(r"\d+(?:\.\d+)?", str(row["Level (%)"]))
            if level:
                out[pd.to_datetime(f"{day} {year}", format="%B %d %Y")] = float(level[-1])
    s = pd.Series(out).sort_index()
    if len(s) < 20:
        raise SourceError(f"FOMC page: only {len(s)} decisions parsed")
    today = pd.Timestamp(datetime.now(MTY).date())
    s.loc[today] = s.iloc[-1]                 # level in force today
    return s


def fed_upper() -> tuple[pd.Series, str]:
    try:
        return fomc_upper(), "federalreserve.gov"
    except Exception as exc:  # noqa: BLE001
        log.warning("Fed page failed (%s); falling back to FRED mirror", str(exc)[:120])
        upper, single = fred(FRED_UPPER), fred(FRED_SINGLE)
        return pd.concat([single[single.index < upper.index[0]], upper]), "FRED"


def worldbank_silver() -> tuple[pd.Series, str]:
    page = get(WB_LANDING).text
    m = re.search(r"https?://[^\"' ]*CMO-Historical-Data-Monthly\.xlsx", page)
    if not m:
        raise SourceError("World Bank: Pink Sheet monthly link not found on landing page")
    url = m.group(0)
    raw = pd.read_excel(io.BytesIO(get(url).content), sheet_name="Monthly Prices", header=None)
    names = raw.iloc[4].astype(str).tolist()
    col = names.index("Silver")
    if "troy oz" not in str(raw.iloc[5, col]):
        raise SourceError("World Bank: Silver column units changed")
    body = raw.iloc[6:, [0, col]].dropna()
    idx = pd.to_datetime(body[0].astype(str).str.replace("M", "-"), format="%Y-%m")
    return pd.Series(pd.to_numeric(body[col], errors="coerce").values, index=idx).dropna(), url


# ----------------------------------------------------------------------------
# TRANSFORMS
# ----------------------------------------------------------------------------
def yoy(s: pd.Series, periods: int) -> pd.Series:
    """Year-over-year % change: 100 * (x_t / x_{t-periods} - 1), on a regular calendar."""
    freq = "MS" if periods == 12 else "QS"
    s = s.asfreq(freq)
    return (100 * (s / s.shift(periods) - 1)).dropna()


def monthly_mean(s: pd.Series) -> pd.Series:
    return s.resample("MS").mean().dropna()


def step_points(s: pd.Series) -> pd.Series:
    """Keep only dates where a step series changes (plus the last date) -> small CSVs."""
    keep = s.ne(s.shift())
    keep.iloc[-1] = True
    return s[keep]


def index_2025(s: pd.Series) -> pd.Series:
    base = s[s.index.year == 2025].mean()
    return 100 * s / base


# ----------------------------------------------------------------------------
# VALIDATION
# ----------------------------------------------------------------------------
def validate(name: str, s: pd.Series, lo: float, hi: float, start: str) -> None:
    if s.empty:
        raise SourceError(f"{name}: empty series")
    if s.index.duplicated().any():
        raise SourceError(f"{name}: duplicated dates")
    if not s.index.is_monotonic_increasing:
        raise SourceError(f"{name}: dates not sorted")
    if s.isna().any():
        raise SourceError(f"{name}: missing values")
    bad = s[(s < lo) | (s > hi)]
    if len(bad):
        raise SourceError(f"{name}: {len(bad)} values outside [{lo}, {hi}], e.g. {bad.index[0].date()}={bad.iloc[0]}")
    if s.index[0] > pd.Timestamp(start) + pd.DateOffset(days=400):
        raise SourceError(f"{name}: history starts {s.index[0].date()}, expected about {start}")
    age = (pd.Timestamp(datetime.now(MTY).date()) - s.index[-1]).days
    lag = MAX_AGE[name]
    if age > lag:
        raise SourceError(f"{name}: latest observation {s.index[-1].date()} is {age} days old (max {lag})")


# ----------------------------------------------------------------------------
# CHART BUILDERS -> (DataFrame to write, meta dict)
# ----------------------------------------------------------------------------
def d(ts: pd.Timestamp) -> str:
    return ts.strftime("%Y-%m-%d")


def build_fx():
    s = banxico(BX_FIX, "2005-01-01")
    validate("fix", s, 5, 40, "2005-01-01")
    df = pd.DataFrame({"date": s.index, "usdmxn": s.values})
    return df, {"latest": {"FIX": d(s.index[-1])}, "latest_value": {"FIX": round(s.iloc[-1], 4)}}


def build_rer():
    fx = banxico(BX_FIX, "1991-11-01")
    e = monthly_mean(fx)
    mx = inegi(INEGI_INPC).loc["1991-01-01":]
    us = bls_cpi(1990)
    for name, s, lo, hi in (("rer", e, 2, 40), ("rer", mx, 1, 1000), ("rer", us, 50, 1000)):
        validate(name, s, lo, hi, "1992-01-01")
    full = [m for m in e.index if fx[(fx.index >= m) & (fx.index < m + pd.offsets.MonthBegin())].size >= 15]
    e = e[e.index.isin(full)]                        # drop partial first month (Nov 1991)
    df = pd.concat({"E": e, "CPI_MX": mx, "CPI_US": us}, axis=1).dropna()
    df["rer_raw"] = df["CPI_MX"] / (df["E"] * df["CPI_US"])
    df["rer"] = 100 * df["rer_raw"] / df["rer_raw"].mean()
    out = df.reset_index().rename(columns={"index": "date"})
    imax, imin = df["rer"].idxmax(), df["rer"].idxmin()
    last = df.index[-1]
    sd = df["rer"].std()
    return out, {
        "latest": {"FIX monthly avg": d(e.index[-1]), "INPC": d(mx.index[-1]), "CPI-U": d(us.index[-1]),
                   "RER": d(last)},
        "stats": {"mean": 100.0, "max": round(df["rer"].max(), 2), "max_date": d(imax),
                  "min": round(df["rer"].min(), 2), "min_date": d(imin),
                  "latest": round(df["rer"].iloc[-1], 2), "sd": round(sd, 2),
                  "z": round((df["rer"].iloc[-1] - 100) / sd, 2),
                  "pctile": round(100 * (df["rer"] < df["rer"].iloc[-1]).mean(), 1),
                  "start": d(df.index[0]), "end": d(last)},
    }


def build_inflation():
    head, core = inegi(INEGI_INPC), inegi(INEGI_CORE)
    yh, yc = yoy(head, 12), yoy(core, 12)
    df = pd.concat({"headline_yoy": yh, "core_yoy": yc}, axis=1).loc["2015-01-01":].dropna()
    validate("inflation", df["headline_yoy"], -5, 30, "2015-01-01")
    validate("inflation", df["core_yoy"], -5, 30, "2015-01-01")
    return df.round(3).reset_index().rename(columns={"index": "date"}), {
        "latest": {"INPC": d(df.index[-1])},
        "latest_value": {"headline": round(df["headline_yoy"].iloc[-1], 2), "core": round(df["core_yoy"].iloc[-1], 2)}}


def build_policy():
    mx = banxico(BX_TARGET, "2008-01-01")
    validate("policy", mx, 0, 30, "2008-01-21")
    us_all, fed_src = fed_upper()
    us = us_all.loc["2008-01-01":]
    us.loc[pd.Timestamp("2008-01-01")] = us_all.loc[:"2008-01-01"].iloc[-1]   # level in force on 1 Jan 2008
    us = us.sort_index()
    validate("fed", us, 0, 25, "2008-01-01")
    df = pd.concat({"banxico_target": step_points(mx), "fed_upper": step_points(us)}, axis=1)
    df = df.reset_index().rename(columns={"index": "date"})
    return df, {"fed_source": fed_src,
                "latest": {"Banxico target": d(mx.index[-1]), "Fed funds upper": d(us.index[-1])},
                "latest_value": {"banxico": mx.iloc[-1], "fed_upper": us.iloc[-1]}}


def build_bonds():
    m10 = banxico(BX_M10, "2010-01-01")
    validate("mbono", m10, 2, 20, "2010-01-01")
    ust = treasury_10y(2010)
    ust = ust[~ust.index.duplicated(keep="last")]
    validate("ust", ust, 0, 10, "2010-01-01")
    ust_on = ust.reindex(m10.index, method="ffill")          # Treasury close on (or just before) auction date
    spread = 100 * (m10 - ust_on)
    df = pd.DataFrame({"date": m10.index, "mbono10": m10.values, "ust10_same_day": ust_on.values,
                       "spread_bp": spread.round(1).values})
    ust_df = pd.DataFrame({"date": ust.index, "ust10": ust.values})
    return (df, ust_df), {"latest": {"Mbono 10y auction": d(m10.index[-1]), "UST 10y": d(ust.index[-1])},
                          "latest_value": {"mbono10": m10.iloc[-1], "ust10": ust.iloc[-1],
                                           "spread_bp": round(spread.iloc[-1], 1)}}


def build_activity():
    igae, gdp = inegi(INEGI_IGAE), inegi(INEGI_GDP)
    yi = yoy(igae, 12).loc["2015-01-01":]
    yg = yoy(gdp, 4).loc["2015-01-01":]
    validate("igae", yi, -30, 30, "2015-01-01")
    validate("gdp", yg, -30, 30, "2015-01-01")
    df = pd.concat({"igae_yoy": yi, "gdp_yoy": yg}, axis=1).round(3)
    return df.reset_index().rename(columns={"index": "date"}), {
        "latest": {"IGAE": d(yi.index[-1]), "GDP (quarter start)": d(yg.index[-1])},
        "latest_value": {"igae": round(yi.iloc[-1], 2), "gdp": round(yg.iloc[-1], 2)}}


def build_trade():
    t = inegi(INEGI_TRADE).loc["2014-01-01":]
    ma = t.rolling(12).mean()
    t, ma = t.loc["2015-01-01":], ma.loc["2015-01-01":]
    validate("trade", t, -10000, 10000, "2015-01-01")
    df = pd.DataFrame({"date": t.index, "balance_usd_mn": t.values.round(1), "avg12m": ma.values.round(1)})
    return df, {"latest": {"Trade balance": d(t.index[-1])},
                "latest_value": {"balance": round(t.iloc[-1], 1), "avg12m": round(ma.iloc[-1], 1)}}


def build_commodities():
    oil_d = banxico(BX_OIL, "2015-01-01")
    validate("oil", oil_d, -50, 200, "2015-01-01")       # Apr-2020 had a negative print
    silver, wb_url = worldbank_silver()
    silver = silver.loc["2015-01-01":]
    validate("silver", silver, 5, 200, "2015-01-01")
    oil = monthly_mean(oil_d)
    df = pd.concat({"oil_usd_bbl": oil, "silver_usd_oz": silver}, axis=1)
    df["oil_idx2025"] = index_2025(df["oil_usd_bbl"])
    df["silver_idx2025"] = index_2025(df["silver_usd_oz"])
    df = df.round(3).reset_index().rename(columns={"index": "date"})
    return df, {"latest": {"Oil mix (daily)": d(oil_d.index[-1]), "Oil mix (monthly avg)": d(oil.index[-1]),
                           "Silver": d(silver.index[-1])},
                "latest_value": {"oil_daily": oil_d.iloc[-1], "silver": round(silver.iloc[-1], 3)},
                "wb_url": wb_url}


CHARTS = {
    "fx": build_fx, "rer": build_rer, "inflation": build_inflation, "policy": build_policy,
    "bonds": build_bonds, "activity": build_activity, "trade": build_trade, "commodities": build_commodities,
}
FILES = {"fx": ["fx.csv"], "rer": ["rer.csv"], "inflation": ["inflation.csv"], "policy": ["policy.csv"],
         "bonds": ["bonds.csv", "ust10.csv"], "activity": ["activity.csv"], "trade": ["trade.csv"],
         "commodities": ["commodities.csv"]}


# ----------------------------------------------------------------------------
# MAIN
# ----------------------------------------------------------------------------
def setup_logging(now: datetime) -> Path:
    LOGS.mkdir(exist_ok=True)
    path = LOGS / f"refresh_{now:%Y%m%d_%H%M%S}Z.log"
    fmt = logging.Formatter("%(asctime)sZ %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S")
    fmt.converter = time.gmtime
    for h in (logging.FileHandler(path), logging.StreamHandler(sys.stdout)):
        h.setFormatter(fmt)
        log.addHandler(h)
    log.setLevel(logging.INFO)
    return path


def digest(paths: list[Path]) -> str:
    h = hashlib.sha256()
    for p in paths:
        if p.exists():
            h.update(p.read_bytes())
    return h.hexdigest()[:12]


def main() -> int:
    now = datetime.now(timezone.utc).replace(microsecond=0)
    log_path = setup_logging(now)
    DATA.mkdir(exist_ok=True)
    old = json.loads(META_PATH.read_text()) if META_PATH.exists() else {"charts": {}}
    meta = {"run_utc": now.isoformat(), "charts": {}}
    failures = []
    log.info("refresh started (log %s)", log_path.name)
    for key, fn in CHARTS.items():
        paths = [DATA / f for f in FILES[key]]
        before = digest(paths)
        prev = old.get("charts", {}).get(key, {})
        try:
            frames, info = fn()
            frames = frames if isinstance(frames, tuple) else (frames,)
            for frame, p in zip(frames, paths):
                frame.to_csv(p, index=False, date_format="%Y-%m-%d")
            after = digest(paths)
            changed = before != after
            info.update(status="ok", error="", last_success_utc=now.isoformat(),
                        rows=sum(len(f) for f in frames), changed=changed)
            meta["charts"][key] = info
            log.info("%-11s OK  rows=%-5d latest=%s %s", key, info["rows"], info["latest"],
                     "NEW/REVISED DATA" if changed else "no change: source has no new data since last refresh")
        except Exception as exc:  # noqa: BLE001
            msg = re.sub(r"[0-9a-f-]{30,}", "<token>", f"{type(exc).__name__}: {exc}")[:300]
            failures.append(key)
            kept = all(p.exists() for p in paths)
            meta["charts"][key] = {**prev, "status": "stale" if kept else "missing", "error": msg,
                                   "failed_utc": now.isoformat()}
            log.error("%-11s FAIL %s -> %s", key, msg, "kept last good data" if kept else "NO DATA AVAILABLE")
    meta["last_successful_refresh_utc"] = (now.isoformat() if not failures
                                           else old.get("last_successful_refresh_utc"))
    meta["failures"] = failures
    META_PATH.write_text(json.dumps(meta, indent=1, default=float))
    if failures:
        log.error("refresh finished with %d failed source group(s): %s -> exit 1", len(failures), failures)
        return 1
    log.info("refresh finished OK: all 8 charts updated (last successful refresh %s UTC / %s Monterrey)",
             now.strftime("%Y-%m-%d %H:%M:%S"), now.astimezone(MTY).strftime("%Y-%m-%d %H:%M:%S"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
