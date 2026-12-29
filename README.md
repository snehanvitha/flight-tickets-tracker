# ✈️ FarePulse — Flight Price Comparison System

**FarePulse** is an end-to-end **flight price comparison & fare analytics engine** built with **Scrapy**, **BeautifulSoup**, **DuckDB**, **Scikit-learn**, **Plotly**, and **Streamlit**. It collects publicly accessible flight offers, normalizes currencies & durations into DuckDB, compares **prices, routes, airlines, and flexible travel dates**, and trains cross-validated ML models for *"Book Now vs. Monitor"* recommendations.

---

## Key Features

1. **Ticket-Booking Search Interface (`🎫 Search & Book Flights` tab)**
   - **From / To** airport selectors with city names, **`⇄` swap button**, **One-way / Round-trip**, **Passengers (1–9)**, **Cabin Class**, and **Currency (`INR ₹`, `USD $`, `EUR €`, `GBP £`)**.
   - **Flexible `±3 days` cheapest-fare strip** — click any nearby day to jump to a cheaper travel date.
   - Airline-style flight cards showing departure/arrival times, duration, stops, baggage/refundability, seats-left alerts, deal badges (`STEAL DEAL` / `GOOD DEAL`), and explicit provenance badges (`LIVE AMADEUS API`, `HTML / JSON-LD SCRAPE`, `DEMO SEED`, `ESTIMATED DEMO`).
   - Interactive **Demo Checkout & PNR E-Ticket** simulator (optional extra bag, meal, and seat add-ons — no real payment charged).
2. **Multi-Source Polite Data Collection (`farepulse/scraping/`)**
   - **Scrapy HTML / Schema.org JSON-LD Spider (`public_fares.py`)** — parses publicly accessible pages containing semantic HTML fare tables or Schema.org `Flight` JSON-LD blocks, with `ROBOTSTXT_OBEY`, `AutoThrottle`, retries on `429/5xx`, and RFC2616 `ETag` HTTP caching.
   - **Optional Official Amadeus API Connector (`amadeus.py`)** — zero-dependency (`urllib`) client for the free-tier Amadeus Self-Service Flight Offers API (`AMADEUS_CLIENT_ID` / `AMADEUS_CLIENT_SECRET`).
   - **Offline Fixture + Daily Two-Way Seed** — includes `data/public_fares_sample.html` and a 30-day bidirectional 24-route dataset explicitly tagged `DEMO SEED`.
3. **Embedded DuckDB Time-Series Warehouse (`farepulse/db.py`)**
   - Stores every observed snapshot (`flight_offers`, `crawl_runs`, `eval_runs`) with strict provenance (`seed`, `html_scrape`, `amadeus_api`).
   - Fast DataFrame bulk upserts and SQL window deduplication (`latest_only=True`).
4. **Comprehensive Comparison Analytics (`farepulse/analytics.py`)**
   - **Route comparison:** Min / median / avg / P90 USD fare, savings spread, nonstop %, and **cost per km** (`USD/km`).
   - **Airline competitiveness:** Price per km, average duration, nonstop share, checked baggage %, and refundable share.
   - **Flexible travel-date calendar:** Route × Departure Date cheapest-fare heatmap, day-of-week index, and booking lead-time curve (`0–3d` → `30d+`).
   - **Best-Value Itinerary Ranker:** User-tunable multi-objective scoring balancing price, duration, stops, baggage, and refundability.
5. **ML Fare Timing Estimator (`farepulse/forecaster.py`)**
   - Compares **Ridge Regression** vs. **Random Forest Regressor** via K-fold cross-validation (`MAE`, `RMSE`, `R²`, `MAPE`).
   - Outputs *"Buy Now (Underpriced)" / "Buy Soon" / "Fair Price" / "Wait / Monitor"* signals.

---

## Project Structure

```text
flight_price_comparison/
├── config/routes.yaml                # Monitored IATA routes, distances & public HTML targets
├── data/public_fares_sample.html     # Sample public page (Schema.org JSON-LD + HTML table)
├── farepulse/
│   ├── config.py                     # YAML loader, paths & multi-currency FX normalizer
│   ├── models.py                     # FlightOffer dataclass & deterministic offer IDs
│   ├── db.py                         # DuckDB schema, upserts, snapshot window SQL
│   ├── analytics.py                  # Route/airline/date/lead-time/best-value analytics
│   ├── forecaster.py                 # Ridge vs. RandomForest CV & booking advisor
│   ├── booking.py                    # Day search, nearby-date fares & demo PNR generator
│   ├── seed_data.py                  # Daily two-way 24-route multi-snapshot dataset
│   ├── cli.py                        # CLI: seed, scrape, fetch-amadeus, eval, stats, dashboard
│   └── scraping/
│       ├── items.py                  # Scrapy FlightOfferItem
│       ├── parsers.py                # JSON-LD Flight + HTML fare table parsers
│       ├── pipelines.py              # Normalization, FX->USD & DuckDB batch upsert
│       ├── settings.py               # Polite Scrapy settings (robots.txt, AutoThrottle, cache)
│       ├── amadeus.py                # Optional Amadeus OAuth2 REST API client
│       └── spiders/public_fares.py   # Configurable Scrapy spider
├── dashboard/app.py                  # 7-tab Streamlit booking & comparison dashboard
├── scripts/
│   ├── launch_farepulse.py           # Auto-setup & browser launcher
│   └── run_pipeline.py               # One-command offline runner
├── start_farepulse.bat               # Windows double-click launcher
└── tests/                            # Offline parser, booking, analytics, ML & DuckDB tests
```

---

## Quickstart

### Option A: Windows Double-Click Launcher (Easiest)
Double-click **`start_farepulse.bat`**. It automatically creates `.venv`, installs packages, seeds the 30-day two-way demo flights + HTML/JSON-LD fixture, and opens `http://localhost:8501` in your browser.

### Option B: Manual CLI

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install -e .

# 1. Run tests
pytest

# 2. Seed demo routes + scrape sample HTML/JSON-LD fixture + train/eval fare ML
python scripts/run_pipeline.py

# 3. Launch the 7-tab interactive dashboard
farepulse dashboard
```

### Optional: Fetch Live Fares via Official Amadeus Self-Service API (Free Test Tier)

```powershell
$env:AMADEUS_CLIENT_ID="your_client_id"
$env:AMADEUS_CLIENT_SECRET="your_client_secret"
farepulse fetch-amadeus --origin DEL --destination BOM --date 2027-01-15
```

### Optional: Scrape Your Own Permitted Public HTML / JSON-LD Page

Add the URL under `public_scrape_targets` in [`config/routes.yaml`](config/routes.yaml) (or pass `--url`):

```powershell
farepulse scrape --url https://example.com/public-flight-fares.html
```

---

## Compliance & Data Provenance Note

Major consumer flight aggregators (Google Flights, Skyscanner, Kayak) actively block automated scrapers with anti-bot protections and restrictive terms. **FarePulse intentionally avoids bypassing any anti-bot/CAPTCHA controls** and instead focuses on:
1. Permitted public HTML / Schema.org `Flight` JSON-LD pages (respecting `robots.txt` & rate limits).
2. Official public/free-tier flight APIs (Amadeus Self-Service connector included).
3. Transparently labeled `DEMO SEED` vs. `HTML / JSON-LD SCRAPE` vs. `LIVE AMADEUS API` provenance badges inside the dashboard.
