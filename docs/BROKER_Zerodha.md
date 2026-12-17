# BROKER_Zerodha — Kite Connect Data Adapter

API facts checked against Kite Connect v3 documentation and the Kite developer forum on 2026-12-09

Zerodha is used for **historical market data only**. The adapter must not contain any order-placement code.

## 1. Role in the system

`KiteDataSource` implements the `DataSource` interface (`API.md` §1.1). Nothing outside the `alphaillusion/data/kite*.py` modules (client, login, formats) imports the Kite client or knows Kite's formats. Switching to NSE bhavcopy or another vendor means writing a new adapter and changing `data.source`.

The adapter is used during the one-time fetch. After `alpha data freeze`, the rest of the project reads Parquet and never calls Zerodha.

## 2. Prerequisites

- A Zerodha account and a Kite Connect app with historical-data access. Check the current plan and pricing on the Kite developer console before starting; they have changed over time.
- A redirect URL registered for the app. For local use: `http://127.0.0.1:8765/callback`.
- `KITE_API_KEY` and `KITE_API_SECRET` in `.env`.
- Python client: the official `kiteconnect` package, or plain HTTPS calls. Prefer plain HTTPS through one small client class so that rate limiting, retries and logging are in our hands.

## 3. Authentication

The login needs a human in a browser. It cannot be automated, and the token is short-lived, so a multi-day fetch needs a fresh login each day.

| Step | Detail |
| --- | --- |
| 1. Open login | `https://kite.zerodha.com/connect/login?v=3&api_key=<KITE_API_KEY>` |
| 2. Receive redirect | After login, Zerodha redirects to the registered URL with a `request_token` query parameter. It is valid for only a few minutes. |
| 3. Checksum | SHA-256 of `api_key + request_token + api_secret` |
| 4. Exchange | `POST https://api.kite.trade/session/token` with `api_key`, `request_token`, `checksum`; the response contains `access_token` |
| 5. Sign requests | Header `Authorization: token <api_key>:<access_token>` and `X-Kite-Version: 3` |
| 6. Expiry | The access token expires at 6 AM the next day. It is also invalidated by an explicit logout. |

**Implementation: `alpha data login`**

1. Start a temporary HTTP listener on `127.0.0.1:8765`.
2. Open the browser at the listener's own start page, `http://127.0.0.1:8765/`, which forwards to the Kite login URL, and print that address. The login URL itself is not printed, because it contains the API key. The listener waits five minutes.
3. Capture `request_token` from the redirect, exchange it, and write `artifacts/.kite_session.json` with the access token and an `expires_at` of the next 06:00 IST. File mode 600 on systems that have file modes; on Windows the file inherits the folder's permissions. Git-ignored. Nothing else from Kite's answer (name, user ID) is kept. The exchange is tried once, because a request token works only once.
4. Shut the listener down.

The fetcher checks `expires_at` before each batch and stops cleanly with the message "run `alpha data login`" when the token has expired or the API returns HTTP 403.

## 4. Endpoints used

| Purpose | Request |
| --- | --- |
| Instrument master | `GET /instruments` (CSV dump of all instruments) or `GET /instruments/<exchange>` |
| Historical candles | `GET /instruments/historical/<instrument_token>/<interval>?from=…&to=…&continuous=0|1&oi=0|1` |

No other endpoints are needed. Quotes, WebSocket streaming, orders, holdings and margins are out of scope.

### Historical candles

- `from` and `to` use the format `yyyy-mm-dd hh:mm:ss`.
- Intervals: `minute`, `3minute`, `5minute`, `10minute`, `15minute`, `30minute`, `60minute`, `day`. This project uses `day` and, for robustness, `minute`.
- Response: `{"status": "success", "data": {"candles": [[timestamp, open, high, low, close, volume], …]}}`. With `oi=1`, open interest is appended as a seventh value. Timestamps carry the IST offset, e.g. `2017-12-15T09:15:00+0530`.

### Instrument master

Download once per fetch session and store the raw CSV under `artifacts/data/raw/instruments_<date>.csv`, hashed in the manifest. Map symbols to `instrument_token` from it. Tokens can change (notably for derivatives), so never hard-code them.

## 5. Limits

| Limit | Value | Source |
| --- | --- | --- |
| Historical candle requests | 3 per second | Kite Connect documentation |
| Other endpoints | 10 per second | Kite Connect documentation |
| Max span per request, `day` | 2,000 days | Kite developer forum (staff replies); not in the official docs |
| Max span per request, `minute` | 60 days | Same |
| Rate-limit response | HTTP 429 | Kite Connect documentation |

Because the per-request spans come from forum answers and have changed before, read them from config (`kite.max_days_per_request`), and handle the "interval exceeds max limit" input error by halving the window and retrying.

**Fetch volume estimate.** Daily bars from 2010 to late 2026 are about 6,200 calendar days, so 4 requests per instrument. Roughly 105 instruments means about 420 requests: a few minutes at the rate limit. Minute bars from 2021 are about 36 requests per instrument: around 3,800 requests, roughly half an hour, inside one token's lifetime if started in the morning.

## 6. Fetcher design

```
for each (instrument, interval):
    windows = split [data.start, data.freeze_date] into spans <= max_days_per_request
    for each window not already in the fetch journal:
        wait for rate limiter (token bucket, 2.5 requests/second, below the 3/s limit)
        GET candles
        on 429 or 5xx or network error: exponential backoff with jitter, up to 5 attempts
        on 403: stop, ask for login
        on 400 "exceeds max limit": halve window, retry
        check that every candle lies inside the window
        write raw JSON response to artifacts/data/raw/kite/…  and record in journal
    assemble windows -> dedupe on timestamp -> sort -> report count, first and last date
```

- **Resumable.** The journal (`artifacts/data/raw/fetch_journal.jsonl`) records each completed window. Restarting skips them. A window whose file is missing or altered is fetched again.
- **No price file before the freeze.** The fetch stores raw responses only. They run into the holdout period, so the Parquet files are built by `alpha data freeze`, which splits them at `splits.holdout_start` in the same step.
- **One instrument, one day.** Kite adjusts old prices after a split or bonus, so windows fetched on different days might not fit together. An instrument left incomplete on an earlier day is fetched again from its start; complete ones are kept.
- **Duplicates.** Exact repeats are dropped and counted. Two different candles for one timestamp stop the fetch.
- **Raw responses kept.** Parquet files are built from the stored raw responses, so the transformation can be re-run and audited without calling the API.
- **Error mapping.** HTTP 400 → input error; 403 → session expired; 429 → rate limited; 500/502/503/504 → transient server-side errors, retried. Any other status, a redirect, or a 200 without a candle list is an error at once. Kite's own message is kept in the 403 error, because a missing data subscription may also arrive as a 403.
- **Rate and backoff.** Calls are spaced at least 1 / `kite.requests_per_second` apart, retries included, with no burst after an idle spell. Before retry *k* the client waits between half of and all of 2^(k−1) seconds, capped at 30. `kite.max_attempts` counts the first try.
- **Halving.** Done inside the client: one request for a span may return several consecutive pages, each with its own dates and verbatim body, and each is journaled as its own window.
- **One fetch, then freeze.** `alpha data freeze` splits bars at `splits.holdout_start`, writes `dev/` and `holdout/`, computes SHA-256 per file and writes `manifest.json`. After the freeze, `alpha data fetch` refuses to run without `--refetch`, and a refetch is recorded in the manifest history. `--refetch` starts a new round for that interval and keeps the old files; if it is interrupted, the plain command continues it. The manifest records the round it covers as `fetch_rounds`; an interval that is not listed there was never frozen and can be fetched without `--refetch`.
- **What the freeze does.** It refuses if the holdout ledger exists, or if a data check fails. Once every failure has a written explanation, `--accept-failed-checks` lets it pass, and the manifest records `checks_passed: false`. Every instrument gets a file on both sides of the boundary, empty if it has no bars there. The manifest is written last, so an interrupted freeze does not verify; running it again completes it. Freezing unchanged data again changes nothing, including the manifest hash. When something did change, the replaced manifest's hash, boundary and fetch round go into the history.
- **What the manifest covers.** The raw responses used, the instrument lists, and all `dev/` and `holdout/` files. The manifest hash is the SHA-256 of `manifest.json`. Verifying hashes the holdout files as bytes and shows nothing of their content.

## 7. Instruments

| Class | How to identify | Notes |
| --- | --- | --- |
| Indices | Segment `INDICES`, trading symbols `NIFTY 50` and `NIFTY BANK` on NSE | Expect volume 0 on index candles; exempt from the zero-volume check |
| Stocks | Exchange `NSE`, segment `NSE` (indices also carry type `EQ`), instrument type `EQ`, symbol in the Nifty 100 list | The list comes from NSE's published constituents on the freeze date and is stored in the repo with its source |
| Continuous futures | Exchange `NFO`, instrument type `FUT`, names `NIFTY` and `BANKNIFTY` | Pass a **live** contract's token with `continuous=1`. The contract that expires first is used, and its trading symbol and expiry are recorded. Named `NIFTY-FUT` and `BANKNIFTY-FUT` in the project |

An instrument without exactly one match in the master stops the fetch, with every such instrument named; none is skipped.

### Continuous futures

- Continuous data is available for `day` candles only, which matches the plan ("continuous index futures, daily only").
- The instrument master lists only live contracts. Expired contracts' tokens cannot be looked up later.
- Using a current contract's token with `continuous=1` and older `from`/`to` dates returns the earlier contracts' data.
- The series is **not** back-adjusted (measured 2026-12-17). It switches to the next contract on the day after expiry, with a median jump of about +0.33% against spot. Figures are in `DECISIONS.md`, "Measured 2026-12-17".

## 8. Known data limitations

| Issue | Impact | Handling |
| --- | --- | --- |
| Survivorship bias | The instrument list covers current listings; delisted stocks and past index members are missing | Index-level headline (D4); limitation stated; optional rebuild from NSE archives later |
| Splits and bonuses | Prices are adjusted: nine known events checked, no break. Volume is adjusted too, except for EICHERMOT before 2020-08-24 | Recorded in `artifacts/data/corporate_actions.md`; EICHERMOT is kept as delivered (D48) |
| Demergers | Zerodha's support page says they are adjusted; CGPOWER, ADANIENT, GRASIM and MOTHERSON show breaks of 12% to 190% | Listed in `data.price_breaks`; the stock is left out of eras that contain a break (D47) |
| Dividends | Ordinary dividends are not adjusted. Two large falls that fit big dividends (COALINDIA 2014-01-17, HINDZINC 2016-04-06) are not adjusted either | Limitation stated |
| Odd opening prices | 54 stock-days open more than 12% off and reverse the same day, 47 of them before April 2013. Orders fill at the open, so they can create false gains or losses. The indices have none | Kept as delivered; limitation stated (D48) |
| Expired options | No history | Options are out of scope |
| Session change | Per the research plan: since 3 Aug 2026, closing-auction stocks trade continuously only until 3:15 PM, and F&O runs to 3:40 PM | Daily bars: check for a break in the close definition around that date. Minute bars: treat as a structural break or end the intraday sample before it |
| Daily close definition | Daily bars come from the exchange's bhavcopy, so the close is the official close, not the last trade: the weighted average of the last 30 minutes, or the closing-auction price for stocks in the auction (Zerodha support pages, read 2026-12-17) | Comparable with bhavcopy; differs from the last minute bar |
| Minute history depth | Intraday history starts around 2015 and varies by instrument | Robustness only; record actual coverage in the manifest |
| Missing or late candles | Occasional gaps | Data checks against the NSE trading calendar |
| Special sessions | Muhurat and other special sessions produce short days | Flag in data checks; keep in daily data |

## 9. Data checks run after fetch

1. **Missing days:** every NSE trading day between an instrument's first bar and the freeze date has a bar. Special sessions (Muhurat, budget weekends, system tests) are not required, only noted. A bar on any other closed day is a failure too (`unexpected_days`).
2. **Duplicates:** no day with two daily bars, whatever their times. For days before the holdout the report shows how the bars differ. The freeze keeps the latest bar (D44), or the earliest on the days named in `data.keep_first_bar` (D45), and lists the day in the manifest; it still needs `--accept-failed-checks`, so a new case is not passed over. Exact repeats that were dropped when the raw responses were joined count as well.
3. **Zero volume:** no zero-volume bars for stocks and futures.
4. **OHLC consistency:** `low ≤ open ≤ high`, `low ≤ close ≤ high`, all prices > 0.
5. **Jumps:** flag absolute daily returns above 20% for manual review against corporate actions. A flag is not a failure.
6. **Rows before a listing:** left out where `data.listed_from` gives the listing date (D43), noted in the report and counted in the manifest. The raw responses keep them.
7. **Time of day:** Kite stamps some daily bars with the session's or its own update time instead of 00:00. The report notes them and the freeze sets them to 00:00 IST, as `SDD.md` §5.1 requires.
8. **Coverage:** first and last date per instrument, recorded in the manifest.

A day that is missing or unexpected in every instrument points at the calendar (`configs/calendar/nse_holidays.csv`), not at the data, and is listed separately. Correct the calendar only with a source for the day.

The checks cover the holdout period, because bad holdout data could not be repaired after the freeze. The report therefore holds dates and counts only: no prices, and the size of a jump, or how two bars of one day differ, only before `splits.holdout_start`.

Results go to `artifacts/data/checks.json` and are shown in the dashboard. The data layer is "done" when all checks pass or every failure has a written explanation.

## 10. Security and terms

- Keys and tokens are never logged; the HTTP client redacts the `Authorization` header.
- Raw data is not committed to the repo and is not redistributed. The paper publishes the hash manifest and the fetch code, not the bars. Confirm Zerodha's terms on redistribution before sharing any data file.

## 11. Adapter acceptance

- Unit tests pass against recorded responses (no live calls in CI).
- A live smoke test, run manually, fetches 30 days of `NIFTY 50` daily bars.
- A full fetch can be interrupted and resumed without duplicate or missing windows.
- The manifest verifies: `alpha data verify` recomputes every hash and matches.
