# Coffee shop: a tiny web app with OpenTelemetry → Splunk O11y

This is a beginner-sized Python web app. You click a drink, the app handles the
request like a small script would, and **OpenTelemetry** sends a picture of
that work (a *trace*) to **Splunk Observability Cloud**.

You do not need to be a software engineer. If you can run a Python or Perl
script and edit a config file, you can run this.

## The idea in one picture

```mermaid
flowchart LR
  browser[Your browser] --> flask[Python Flask app]
  flask --> otel[OpenTelemetry SDK]
  otel --> splunk[Splunk Observability Cloud APM]
```

| Piece | Everyday meaning |
| --- | --- |
| Flask app | A Python script that answers HTTP requests (`GET /`, `POST /api/order`) |
| Span | One timed step, like a subroutine: `check-inventory` |
| Trace | All spans for one click, sharing one **trace ID** |
| OTLP | The wire format Splunk understands |
| Realm + ingest token | Which Splunk org to send to, and permission to send |

## What you need

1. **Python 3.10+** (`python3 --version`).
2. A **Splunk Observability Cloud** org you can log into.
3. About ten minutes.

You do **not** need Docker or an OpenTelemetry Collector for this demo. The app
sends traces **directly** to Splunk ingest over HTTPS.

## Step 1 — Get your realm and an ingest token

Do this in Splunk Observability Cloud. Do not paste the token into chat.

**Realm** (looks like `eu0` or `us1`):

1. Open **Settings**.
2. Click **your user name**.
3. Open the **Organizations** tab.
4. Copy the realm.

**Ingest token**:

1. **Settings → Access Tokens → New Token**.
2. Give it a name such as `coffee-shop-demo`.
3. Choose authorization scope **Ingest**.
4. Copy the token once and store it in a password manager.

Official docs:

- [View your realm](https://help.splunk.com/en/splunk-observability-cloud/administer/org-reference-info/view-your-realm-api-endpoints-and-organization)
- [Org access tokens](https://help.splunk.com/en/splunk-observability-cloud/administer/authentication-and-security/authentication-tokens/org-access-tokens)
- [Instrument Python for Splunk APM](https://help.splunk.com/en/splunk-observability-cloud/manage-data/instrument-back-end-services/instrument-back-end-applications-to-send-spans-to-splunk-apm/instrument-a-python-application/instrument-your-python-application)

## Step 2 — Configure the app (like a `.ini` file)

In this folder:

```bash
cp .env.example .env
```

Edit `.env` with a text editor. Fill in **only** these two:

```
SPLUNK_REALM=eu0
SPLUNK_ACCESS_TOKEN=paste-the-ingest-token-here
```

Use your real realm, not `eu0`, unless that is actually yours.

`.env` is gitignored. Never commit it.

## Step 3 — Install and run (venv is a private Perl `local::lib`)

From this folder:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

On Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

You should see:

```
Starting coffee-shop service=coffee-shop mode=splunk realm=eu0
```

If it says `mode=console`, the token or realm is missing. Traces then print in
the terminal instead of going to Splunk — the web page still works.

Open [http://127.0.0.1:5000](http://127.0.0.1:5000).

## Step 4 — Click around

1. Click **Latte** (or Espresso / Tea).
2. Copy the **Trace ID** shown on the page.
3. Click **Simulate payment failure** once so you also have an error trace.

## Step 5 — Find it in Splunk APM

1. Splunk Observability Cloud → **APM**.
2. Service name: `coffee-shop`.
3. Open a trace, or paste the trace ID into APM search.

A successful order looks like:

```
POST /api/order
  ├─ validate-order
  ├─ check-inventory
  └─ charge-payment
```

The failure button marks `charge-payment` as an error.

If nothing appears after a minute:

- Confirm `mode=splunk` in the terminal and on the web page banner.
- Confirm the token has **Ingest** scope (a 401 in logs means the token is wrong).
- Confirm the realm matches the org you are looking at.
- In APM, set the time range to the last 15 minutes and environment `demo`.

## How the files map to a script

| File | Role |
| --- | --- |
| `app.py` | The script: routes, fake inventory, fake payment |
| `telemetry.py` | Starts OpenTelemetry and points it at Splunk |
| `templates/index.html` | The HTML page |
| `static/app.js` | Browser clicks → `fetch('/api/order')` |
| `.env` | Secrets and realm (not in git) |
| `.env.example` | Empty template you can copy |

`telemetry.py` is the interesting part. When both realm and token are set it
exports OTLP/HTTP to:

`https://ingest.<realm>.signalfx.com/v2/trace/otlp`

with header `X-SF-Token`. That is the same ingest path the Splunk OpenTelemetry
Collector uses. If your org already shows the newer host
`ingest.<realm>.observability.splunkcloud.com`, set `SPLUNK_INGEST_HOST` in
`.env`.

This demo uses **upstream OpenTelemetry Python** so you can see the endpoint and
header. For a customer production service, Splunk’s usual path is:

1. Run the [Splunk Distribution of the OpenTelemetry Collector](https://help.splunk.com/en/splunk-observability-cloud/manage-data/opentelemetry) on the host.
2. Instrument the app with [`splunk-opentelemetry`](https://help.splunk.com/en/splunk-observability-cloud/manage-data/instrument-back-end-services/instrument-back-end-applications-to-send-spans-to-splunk-apm/instrument-a-python-application/instrument-your-python-application) and `opentelemetry-instrument python app.py`.
3. The app sends to `localhost:4317`; the collector forwards to Splunk.

Direct ingest (this demo) is fine for a laptop proof. A collector is better in
production: retries, extra metadata, host metrics, and the token stays on the
collector instead of in every app.

## Run the tests

```bash
source .venv/bin/activate
python -m unittest tests.test_app
```

Tests never talk to Splunk. They keep spans in memory.

## Security notes

- The ingest token stays in the environment. It is not printed, not returned by
  `/api/status`, and not sent to the browser.
- The app listens on `127.0.0.1` only (your machine, not the network).
- Drink names are allow-listed. There is a small per-IP rate limit on POSTs.
