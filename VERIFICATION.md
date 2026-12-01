# Verification

Run: 2026-12-01 06:08 UTC. Dashboard data from refresh 2026-12-01T06:06:02+00:00 UTC. Each source value was fetched directly from the original API or file by `verify.py` (independent HTTP code, not the pipeline). Tokens are omitted from URLs.

| # | Chart | Result | Item | Dashboard | Source | Date | Source URL |
|---|---|---|---|---|---|---|---|
| 1 | USD/MXN FIX | **PASS** | FIX, MXN per USD | 19.7268 | 19.7268 | 2026-11-30 | https://www.banxico.org.mx/SieAPIRest/service/v1/series/SF43718/datos/2026-08-03/2026-12-01 |
| 2 | Real exchange rate | **PASS** | RER index (mean=100), recomputed by hand | 93.9849 | 93.9849 | 2026-10 | Banxico SF43718 + INEGI 910392 + BLS CUUR0000SA0 |
| 3 | Headline inflation | **PASS** | INPC YoY % | 3.7530 | 3.7528 | 2026-10 | https://www.inegi.org.mx/app/api/indicadores/desarrolladores/jsonxml/INDICATOR/910392/es/00/false/BIE-BISE/2.0/{INEGI_TOKEN}?type=json |
| 4 | Banxico target rate | **PASS** | target rate % | 6.2500 | 6.2500 | 2026-12-01 | https://www.banxico.org.mx/SieAPIRest/service/v1/series/SF61745/datos/2026-08-03/2026-12-01 |
| 5 | Mbono 10y spread vs UST | **PASS** | spread, bp | 424.0000 | 424.0000 | 2026-11-19 | https://www.banxico.org.mx/SieAPIRest/service/v1/series/SF44071/datos/2026-08-03/2026-12-01 ; https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/2026/all?type=daily_treasury_yield_curve&field_tdr_date_value=2026&page&_format=csv |
| 6 | IGAE | **PASS** | IGAE YoY % | 3.0180 | 3.0177 | 2026-09 | https://www.inegi.org.mx/app/api/indicadores/desarrolladores/jsonxml/INDICATOR/737121/es/00/false/BIE-BISE/2.0/{INEGI_TOKEN}?type=json |
| 7 | Goods trade balance | **PASS** | USD millions | 298.2000 | 298.2390 | 2026-10 | https://www.inegi.org.mx/app/api/indicadores/desarrolladores/jsonxml/INDICATOR/897/es/00/false/BIE-BISE/2.0/{INEGI_TOKEN}?type=json |
| 8 | Silver (World Bank) | **PASS** | USD per troy oz | 57.0000 | 57.0000 | 2026-10 | https://thedocs.worldbank.org/en/doc/74e8be41ceb20fa0da750cda2f6b9e4e-0050012026/related/CMO-Historical-Data-Monthly.xlsx |

## Extra checks

- **RER hand check, October 2026.** E = average of 22 daily FIX quotes = 18.433964 MXN/USD (dashboard 18.433964); INPC = 147.026 (dashboard 147.026); CPI-U = 337.511 (dashboard 337.511).  
RER = 147.026 / (18.433964 × 337.511) = 0.02363129. Full-sample mean of RER = 0.02514372 (418 months). Index = 100 × 0.02363129 / 0.02514372 = **93.9849** vs dashboard **93.9849**.
- Fed funds upper bound: dashboard 4.0 on 2026-11-30, FRED DFEDTARU 4.0 on 2026-11-30 (match).
- Spread inputs on 2026-11-19: Mbono 9.28% (Banxico) − UST 10y 5.04% (Treasury, 2026-11-19) = 424.0 bp.
- Oil mix (Banxico SI744) latest daily: source 81.58 USD/bbl on 25/11/2026, dashboard meta 81.58 (match).
