# DelhiOpps

Finds **VLSI-first, then embedded / edge-AI / semiconductor** internships, hackathons and events in
**Delhi-NCR** (plus remote and pan-India ones open to students) and publishes them as one JSON file,
`data/listings.json`, refreshed 4x a day by GitHub Actions. The Android app in `/app` reads that
file from:

```
https://raw.githubusercontent.com/<your-username>/delhi-opps/main/data/listings.json
```

## How it works

```
sources ──► dedupe by URL ──► keyword prefilter ──► extract cache ──► LLM (free tier) ──► merge ──► listings.json
 (search,     (stable ID)       (free)               (skip unchanged)   (filter + fields)    (first/last seen,
  platforms,                                                                                  new flag, expiry)
  careers)
```

| Stage | What happens |
|---|---|
| **Sources** | Tavily web search (rotating query bank), Internshala, Unstop, Devfolio and Hack2skill listing pages, and career sites of Intel, Qualcomm, TI, NXP, ST, Synopsys, Cadence, Samsung, Micron, MediaTek and Renesas. |
| **Politeness** | robots.txt is checked before every direct fetch. Requests to the same host are at least 3 s apart, the User-Agent is an honest bot UA, and there are at most 6 pages per site per run. A 401/403/429, a captcha page or a robots.txt disallow means the site is **skipped for that run**, never worked around. |
| **Fallback** | When a platform is blocked or renders only with JavaScript, up to 2 platforms per run get a site-restricted Tavily search instead. Company career sites (mostly Workday/Eightfold single-page apps) are *only* reached that way, 2 companies per run, rotated. |
| **Prefilter** | A free keyword match (VLSI, RTL, Verilog, FPGA, embedded, firmware, edge AI, …) drops obviously unrelated items and senior roles before anything is sent to the LLM. |
| **Extract cache** | `data/extract_cache.json` stores a content hash per listing, so unchanged items are not sent to the LLM again. |
| **LLM** | **Free by default.** Uses whichever AI key you've added: **Groq** (free tier, recommended) or **Google Gemini** (free tier). Either way the model gets batches of 8 candidates with **structured outputs** (JSON schema), decides relevance for your profile and extracts the fields. The pipeline asks the provider which models it currently serves and picks one, so a retired model name doesn't break the run. Requests are spaced out, short rate limits are waited out, and a daily limit just defers the remaining items to the next run. **No AI key at all?** It falls back to free keyword-only matching (rough: no deadlines or stipends), and those items are re-checked automatically once a key is added. *Optional paid upgrade:* an `ANTHROPIC_API_KEY` secret switches to Claude Haiku 5.5 (about $1/month). |
| **Merge** | Stable ID = sha1 of the normalised URL (tracking params, `www.`, `http`, trailing slashes and fragments removed). `first_seen` is kept, `last_seen` is updated, and `is_new` is true only on the run an item first appears. |
| **Expiry** | Items whose deadline is before today (IST) are dropped. Items without a deadline are dropped after 21 days unseen, and any item is dropped after 45 days unseen. |
| **Isolation** | A crashing or blocked source is logged and the run continues. The run is marked **failed** (and `listings.json` left untouched) only if *every* source errors or the Anthropic key is rejected. |

## Output: `data/listings.json`

```jsonc
{
  "schema_version": 1,
  "generated_at": "2026-12-13T00:30:05Z",
  "run_id": "20261213T003005Z",
  "count": 42,
  "new_count": 5,
  "items": [{
    "id": "3f9a1c0b7e2d4a61",          // stable across runs
    "title": "RTL Design Intern",
    "org": "Example Semi",
    "type": "internship",               // internship | hackathon | event
    "location": "Noida",
    "mode": "onsite",                   // onsite | remote | hybrid | null
    "deadline": "2027-01-15",           // YYYY-MM-DD | null
    "stipend": "₹15,000/month",         // free text | null
    "link": "https://…",
    "summary": "≤300 chars",
    "domain": "vlsi",                   // vlsi | embedded | edge_ai | semiconductor_other
    "relevance": 92,                    // 0-100 for your profile; items < 40 aren't published
    "source": "internshala",
    "first_seen": "2026-12-13T00:30:05Z",
    "last_seen": "2026-12-13T00:30:05Z",
    "is_new": true,
    "checked_by": "ai"                  // "ai" | "keyword" (rough match, not yet AI-checked)
  }]
}
```

Items are sorted with AI-checked ones first, then by relevance, then by deadline. Keyword-only matches are capped at relevance 55.

## Run logs

Every run writes `data/runs/latest.json` and appends to `data/runs/history.jsonl` (last 200 runs). Each entry records:
- each source's status (`ok` / `fallback` / `skipped` / `error`), the number of items it found and a note (e.g. *"robots.txt disallows …; used site-restricted search"*)
- counts at every stage: raw → unique → after prefilter → cache skipped → sent to LLM → published
- LLM requests, tokens and estimated cost, and the number of Tavily searches and HTTP requests
- errors, and the outcome (`ok` / `degraded` / `failed`)

A source marked `skipped` because of robots.txt or a 403 is the intended behaviour, not a bug.

## Setup

### 1. Repository secrets
In GitHub, open **the repo → Settings → Secrets and variables → Actions → New repository secret** and add:

| Name | Needed? | Where to get it |
|---|---|---|
| `TAVILY_API_KEY` | **yes** | app.tavily.com → API keys (the free tier of 1,000 searches/month is enough) |
| `GROQ_API_KEY` | recommended (free) | console.groq.com → API Keys → Create API Key. No card needed. |
| `GEMINI_API_KEY` | alternative (free) | aistudio.google.com → Get API key. Only needed if you don't use Groq. |
| `ANTHROPIC_API_KEY` | no (optional paid upgrade) | platform.claude.com → API keys. About $1/month; used instead of the free options if present. |

> GitHub Models, which this project briefly used, was retired by GitHub on July 30, 2026, so it isn't an option any more.

### 2. First run
Go to **Actions → pipeline → Run workflow**. After it finishes, check `data/runs/latest.json` and `data/listings.json`. After that, the workflow runs on its own at **06:00, 12:00, 18:00 and 23:00 IST**. GitHub cron can start 5–30 minutes late.

### 3. Local development
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pytest -q                              # unit + end-to-end tests, no network
python -m pipeline.main --dry-run      # offline run with fixtures → data-dryrun/
cp .env.example .env                   # fill in TAVILY_API_KEY and GROQ_API_KEY (or another AI key), then:
python -m pipeline.main                # real run → data/
```

## Tuning

Everything adjustable lives in `pipeline/config.py`: search queries, career domains, keywords, batch size, LLM cap, minimum relevance and expiry windows. These environment variables override settings without code changes:

| Variable | Default | Effect |
|---|---|---|
| `DELHIOPPS_TAVILY_BUDGET` | 8 | max Tavily searches per run (8 × 120 runs ≈ 960/month) |
| `DELHIOPPS_LLM_MAX` | 60 | max candidates sent to the LLM per run |
| `DELHIOPPS_LLM_MODEL` | (auto) | force a specific model on the free provider |

## Cost (estimate)

| Item | Monthly |
|---|---|
| AI step: Groq or Gemini free tier (default) | **$0**: rate limited; about 4–8 requests per run, ~30/day |
| Tavily | **$0** within the free tier |
| GitHub Actions | **$0** (public repo) |
| *Optional:* Claude Haiku 5.5 instead | about $1/month (under $1.50 at the 60-item cap every run) |

**Default total: $0/month.** Each run's log shows which provider was used and the estimated cost (`llm.provider`, `llm.est_cost_usd`).

## Android app (`/app`)

An Expo (React Native, TypeScript) app that works offline.

- **Install:** on your phone, open this repo's **Releases** page → *DelhiOpps app (latest)* → download `DelhiOpps.apk` and open it. Android asks once to allow installs from your browser; allow it. Install a newer APK the same way and it updates in place, keeping your saved items.
- **Builds:** `.github/workflows/build-apk.yml` runs on every push that touches `app/`, or when started manually. It runs the type check and tests, runs `expo prebuild` and `gradlew assembleRelease`, then replaces the `app-latest` release. No Expo account or EAS is needed. The APK is signed with the template's debug key, which is fine for personal installs but not for the Play Store.
- **Offline:** each download of `listings.json` is stored in SQLite (`src/db.ts`). With no connection the app shows the saved copy and an "offline copy" note.
- **Features:** two categories, **India** (on-site or hybrid anywhere in India) and **Remote**. Listings that are neither, such as ones with no location or on-site abroad, are ignored (`regionOf` in `src/logic.ts`). Also: a *New* badge (first seen since your last visit), type chips (internship / hackathon / event), sorting by best match / deadline / newest, Feed / Saved / Applied in the bottom bar (stored on the device), and tap a card to open the listing.
- **Unverified items:** listings only the keyword fallback has checked (`checked_by: "keyword"`) are hidden until the AI checks them. Settings → *Show unverified listings* shows them.
- **Alerts (optional):** Settings → *New-listing alerts*. A background task (`expo-background-task`, about every 6 h, with timing decided by Android) downloads the file and posts a local notification when new AI-checked listings appear. No push server or account is involved.

Local development: `cd app && npm install && npm test && npx tsc --noEmit`.

## Project layout

```
pipeline/
  main.py         orchestrator + --dry-run
  config.py       queries, domains, keywords, limits
  http.py         polite fetcher (robots.txt, rate limit, block detection)
  normalize.py    URL normalisation, stable IDs
  prefilter.py    free keyword filter + prioritisation
  extract.py      LLM extraction: Groq / Gemini free tiers, Claude Haiku 5.5 (optional), keyword fallback
  store.py        merge / dedupe / expiry / persistence
  runlog.py       run logs
  sources/        tavily.py, platforms.py, careers.py, base.py
tests/            pytest suite + fixtures (synthetic, not copies of real sites)
data/             listings.json, extract_cache.json, runs/
.github/workflows/pipeline.yml   4x/day data pipeline
.github/workflows/build-apk.yml  Android APK → Releases
app/              Expo app: App.tsx, src/{db,sync,alerts,logic}.ts, src/components/
```
