# Verification

Run: 2027-01-02 00:53 UTC. Dashboard data from refresh 2027-01-02T00:51:07+00:00 UTC. Each source value was fetched directly from the original API or file by `verify.py` (independent HTTP code, not the pipeline). Tokens are omitted from URLs.

| # | Chart | Result | Item | Dashboard | Source | Date | Source URL |
|---|---|---|---|---|---|---|---|
| 1 | USD/MXN FIX | **PASS** | FIX, MXN per USD | 20.0343 | 20.0343 | 2026-12-31 | https://www.banxico.org.mx/SieAPIRest/service/v1/series/SF43718/datos/2026-09-04/2027-01-02 |
| 2 | Real exchange rate | **PASS** | RER index (mean=100), recomputed by hand | 92.4910 | 92.4910 | 2026-11 | Banxico SF43718 + INEGI 910392 + BLS CUUR0000SA0 |
| 3 | Headline inflation | **PASS** | INPC YoY % | 3.8770 | 3.8775 | 2026-11 | https://www.inegi.org.mx/app/api/indicadores/desarrolladores/jsonxml/INDICATOR/910392/es/00/false/BIE-BISE/2.0/{INEGI_TOKEN}?type=json |
| 4 | Banxico target rate | **PASS** | target rate % | 6.2500 | 6.2500 | 2027-01-02 | https://www.banxico.org.mx/SieAPIRest/service/v1/series/SF61745/datos/2026-09-04/2027-01-02 |
| 5 | Mbono 10y spread vs UST | **PASS** | spread, bp | 415.0000 | 415.0000 | 2026-12-17 | https://www.banxico.org.mx/SieAPIRest/service/v1/series/SF44071/datos/2026-09-04/2027-01-02 ; https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/2026/all?type=daily_treasury_yield_curve&field_tdr_date_value=2026&page&_format=csv |
| 6 | IGAE | **PASS** | IGAE YoY % | 2.5750 | 2.5747 | 2026-10 | https://www.inegi.org.mx/app/api/indicadores/desarrolladores/jsonxml/INDICATOR/737121/es/00/false/BIE-BISE/2.0/{INEGI_TOKEN}?type=json |
| 7 | Goods trade balance | **PASS** | USD millions | 1257.9000 | 1257.8740 | 2026-11 | https://www.inegi.org.mx/app/api/indicadores/desarrolladores/jsonxml/INDICATOR/897/es/00/false/BIE-BISE/2.0/{INEGI_TOKEN}?type=json |
| 8 | Silver (World Bank) | **PASS** | USD per troy oz | 47.4000 | 47.4000 | 2026-11 | https://thedocs.worldbank.org/en/doc/74e8be41ceb20fa0da750cda2f6b9e4e-0050012026/related/CMO-Historical-Data-Monthly.xlsx |

## Extra checks

- **RER hand check, November 2026.** E = average of 19 daily FIX quotes = 18.964263 MXN/USD (dashboard 18.964263); INPC = 148.176 (dashboard 148.176); CPI-U = 336.040 (dashboard 336.040).  
RER = 148.176 / (18.964263 × 336.040) = 0.02325150. Full-sample mean of RER = 0.02513921 (419 months). Index = 100 × 0.02325150 / 0.02513921 = **92.4910** vs dashboard **92.4910**.
- Fed funds upper bound cross-check skipped: FRED unreachable (ReadTimeout).
- Spread inputs on 2026-12-17: Mbono 9.14% (Banxico) − UST 10y 4.99% (Treasury, 2026-12-17) = 415.0 bp.
- Oil mix (Banxico SI744) latest daily: source 72.38 USD/bbl on 24/12/2026, dashboard meta 72.38 (match).
