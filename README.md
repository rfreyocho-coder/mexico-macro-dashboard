# Mexico Macro Dashboard
**Live:** https://rfreyocho-coder.github.io/mexico-macro-dashboard/ · Is the peso overvalued, and what does it imply for investing, borrowing and Banxico? Eight primary-source charts (Banxico, INEGI, BLS, U.S. Treasury, Fed/FRED, World Bank). IDs and formulas: [SERIES.md](SERIES.md) · checks: [VERIFICATION.md](VERIFICATION.md).

**Setup:** `pip install -r requirements.txt`. Get free tokens from [Banxico SIE](https://www.banxico.org.mx/SieAPIRest/service/v1/token) and [INEGI](https://www.inegi.org.mx/servicios/api_indicadores.html). Put them in `.env` (`BANXICO_TOKEN=…`, `INEGI_TOKEN=…`; git-ignored). On GitHub, store them as repository secrets with the same names. Optional: a free [BLS key](https://data.bls.gov/registrationEngine/) as `BLS_API_KEY` (the keyless API allows 25 calls/day per IP).

**Refresh:** `python update.py` downloads, validates and writes `data/*.csv` and `data/meta.json`, plus a log in `logs/`. If a source fails, the script keeps the last good data, flags that chart as stale and exits 1.

**Check:** `python -m pytest -q test_data.py` (duplicate dates, empty series, release lags) · `python verify.py` (writes VERIFICATION.md) · `python screenshot.py` (Playwright).

**Automation:** `.github/workflows/refresh.yml` runs daily at 19:30 UTC and on manual trigger (Actions → Refresh data → Run workflow). It commits `data/` and `logs/`, and GitHub Pages republishes from `main`.

**View locally:** `python -m http.server` → http://localhost:8000. Educational tool, not investment advice.
