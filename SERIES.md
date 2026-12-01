# Series and transformations

All IDs below were confirmed on 2026-12-01 by calling the source API with the ID and checking the returned title/units, or by matching values against an official release (see column *How confirmed*). No ID is assumed.

## Series table

| Chart | Variable | Source | Series ID | Units / quotation | Frequency | How confirmed |
|---|---|---|---|---|---|---|
| 1, 2 | USD/MXN FIX | Banxico SIE ([table CF102](https://www.banxico.org.mx/SieInternet/consultarDirectorioInternetAction.do?accion=consultarCuadro&locale=es&idCuadro=CF102)) | `SF43718` | Pesos per 1 USD (up = peso depreciation) | Daily (business days), from 12 Nov 1991 | SIE API metadata: "Tipo de cambio … Fecha de determinación (FIX)", unit "Pesos por Dólar" |
| 2, 3 | INPC general (headline CPI) | INEGI BIE ([910392](https://www.inegi.org.mx/app/indicadores/?tm=0&ind=910392)) | `910392` | Index, 2Q Jul 2018 = 100 | Monthly | Values identical to Banxico's mirror `SP1` (INPC Índice General), e.g. Oct 2026 = 147.026 |
| 3 | INPC subyacente (core CPI) | INEGI BIE ([910393](https://www.inegi.org.mx/app/indicadores/?tm=0&ind=910393)) | `910393` | Index, 2Q Jul 2018 = 100 | Monthly | Values identical to Banxico's mirror `SP74625` (INPC Subyacente), Oct 2026 = 147.014 |
| 2 | U.S. CPI-U, all items, NSA | BLS ([CUUR0000SA0](https://data.bls.gov/timeseries/CUUR0000SA0)) | `CUUR0000SA0` | Index, 1982-84 = 100 | Monthly | BLS public API v1 returns the series |
| 4 | Banxico target overnight rate | Banxico SIE ([table CF101](https://www.banxico.org.mx/SieInternet/consultarDirectorioInternetAction.do?accion=consultarCuadro&locale=es&idCuadro=CF101)) | `SF61745` | % per year | Daily, from 21 Jan 2008 | SIE API metadata: "Tasa objetivo" |
| 4 | Fed funds target (single target until Dec 2008, then upper limit of the range) | Federal Reserve Board, [FOMC target rate history](https://www.federalreserve.gov/monetarypolicy/openmarket.htm) | page table "Level (%)" | % per year | At each FOMC change, carried forward | All 43 changes since 2007 match FRED `DFEDTARU`/`DFEDTAR` in level. Dec 2015 and Dec 2016 are dated one day later on the Fed page (effective date) |
| 4 (fallback) | Same, mirror | FRED ([DFEDTARU](https://fred.stlouisfed.org/series/DFEDTARU), [DFEDTAR](https://fred.stlouisfed.org/series/DFEDTAR)) | `DFEDTARU`, `DFEDTAR` | % per year | Daily | Used only if the Fed page fails. FRED timed out from GitHub Actions on the first cloud run |
| 5 | 10-year Mbono yield | Banxico SIE ([table CF107](https://www.banxico.org.mx/SieInternet/consultarDirectorioInternetAction.do?accion=consultarCuadro&locale=es&idCuadro=CF107)) | `SF44071` | % per year | **Auction dates only** (about every 4–6 weeks), from 26 Jul 2001 | SIE API metadata: "Resultados de la subasta semanal, Tasa de rendimiento, Bono tasa fija 10 años" |
| 5 | 10-year U.S. Treasury par yield | U.S. Treasury ([Daily Par Yield Curve](https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_yield_curve)) | column `10 Yr` | % per year | Daily | Treasury CSV, one file per year |
| 6 | IGAE total, original series | INEGI BIE ([737121](https://www.inegi.org.mx/app/indicadores/?tm=0&ind=737121)) | `737121` | Index, 2018 = 100 | Monthly | INEGI feed list (IGAE_M_O, original series); returns monthly index from 1993 |
| 6 | Real GDP, original series | INEGI BIE ([735879](https://www.inegi.org.mx/app/indicadores/?tm=0&ind=735879)) | `735879` | Millions of 2018 pesos | Quarterly | API returns quarterly series (unit multiplier = millions) from 1980; seasonally adjusted twin is `736181` |
| 7 | Goods trade balance, total, original | INEGI BIE ([897](https://www.inegi.org.mx/app/indicadores/?tm=0&ind=897)) | `897` | USD millions | Monthly | Sep 2026 = −606.1 matches INEGI bulletin 638/26 (−606 mdd) |
| 8 | Mexican crude oil export mix | Banxico SIE (source Pemex) | `SI744` | USD per barrel | Daily, from 3 Jan 1996 | SIE API metadata: "Precio del Petróleo: Mezcla Mexicana, Dólares por barril" |
| 8 | Silver | World Bank Commodity Price Data (Pink Sheet), [CMO-Historical-Data-Monthly.xlsx](https://www.worldbank.org/en/research/commodity-markets) | sheet `Monthly Prices`, column `Silver` | USD per troy ounce | Monthly | Column header and unit row read from the file on every refresh |

### Flags: what could not be confirmed as requested
- **10-year Mbono, daily.** Banxico SIE has no daily *yield* for the 10-year Bono M. Table CF300, the daily price vector, has prices and coupons but no yields, and other sources were excluded under the primary-sources rule. The dashboard therefore uses `SF44071`, the 10-year auction yield, which Banxico publishes on each auction date (about every 4–6 weeks). The U.S. Treasury line is daily.
- **INEGI metadata endpoint.** INEGI's `CL_INDICATOR` endpoint returns "No autorizado" for this token. INEGI IDs were confirmed instead by value matches (Banxico mirrors, INEGI bulletin) and INEGI's feed list.
- **World Bank file URL.** The file name has a dated path that changes every month. `update.py` reads the current link from the World Bank Commodity Markets page on each run.
- **INEGI API path.** The documented `/BIE/2.0/` source with geography `0700` now returns "no results". The working call is `/00/false/BIE-BISE/2.0/{token}`.

## Transformations

| Chart | Transformation |
|---|---|
| 1 | None. |
| 2 | E<sub>m</sub> = average of daily FIX in month m. The first month (Nov 1991) is dropped because it has fewer than 15 quotes. RER<sub>m</sub> = INPC<sub>m</sub> / (E<sub>m</sub> × CPI-U<sub>m</sub>). Index<sub>m</sub> = 100 × RER<sub>m</sub> / mean(RER) over all months with the three inputs (Dec 1991 to latest common month). Above 100 = peso overvalued vs its sample average. Valuation zones on the page use z = (Index − 100) / SD(Index): \|z\| ≤ 0.5 fair, 0.5–1.5 over/undervalued, > 1.5 very (same rule as the earlier RER app). |
| 3 | YoY % = 100 × (I<sub>t</sub> / I<sub>t−12</sub> − 1) on the index levels. Target 3%, band 2%–4%. |
| 4 | None. Only change dates are stored (step chart). The Fed line is the single target until Dec 2008, then the upper limit of the range; the level on 1 Jan 2008 is the one set on 11 Dec 2007. |
| 5 | Spread (bp) = 100 × (Mbono 10y auction yield − UST 10y yield on the same date, or the previous Treasury business day). |
| 6 | IGAE YoY = 100 × (x<sub>t</sub>/x<sub>t−12</sub> − 1). GDP YoY = 100 × (x<sub>q</sub>/x<sub>q−4</sub> − 1). Both use original (NSA) series. GDP is dated at the first month of the quarter. |
| 7 | 12-month moving average of the monthly balance (own calculation). |
| 8 | Oil: monthly average of daily SI744 prices (the current month is month-to-date). Index = 100 × price / average of Jan–Dec 2025, for oil and silver. |

## Sample periods
FX 2005→, RER Dec 1991→ (longest common sample), inflation 2015→, policy rates 2008→, bonds 2010→, activity 2015→, trade 2015→, commodities 2015→. Each window covers at least one full cycle around the latest data: the 2008 and 2020 shocks, the 2021–23 hiking cycle and the 2024–26 easing.

## Release-lag limits (used by validation and tests)
FIX, policy rates, UST, oil daily ≤ 7–15 days · Mbono auction ≤ 60–75 · INPC, CPI-U, trade ≤ 75 · silver ≤ 80 · IGAE ≤ 110 · GDP ≤ 200 days (measured from the first day of the quarter).
