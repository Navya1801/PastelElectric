# PastelElectric

<img align="right" width="220" src="assets/scout-for-light-mode.gif#gh-light-mode-only" alt="Scout, a little ferret detective in a cap and scarf, waves, hugs a heart, reads a note, searches with a magnifying glass, cheers and curls up to sleep"><img align="right" width="220" src="assets/scout-for-dark-mode.gif#gh-dark-mode-only" alt="Scout, a little ferret detective in a cap and scarf, waves, hugs a heart, reads a note, searches with a magnifying glass, cheers and curls up to sleep">

**Excel, but better: the spreadsheet that fills itself in.**

Type a company into a row, or add it to the Google Sheet. An agent reads its website in a real browser, checks three other sources, decides whether it is a fit and fills in the rest of the row. It keeps itself running.

**Live app:** https://pastelelectric.onrender.com (free plan: the first visit after a quiet spell can take about a minute to wake up)

<br clear="right">

## What it does

| # | Requirement | How it's done |
|---|---|---|
| 1 | **Source** | A Google Sheet (`Company`, `Website`, `Notes`), or a name typed straight into the grid, which saves it to the Sheet. The app reads the Sheet every 5 minutes, so new rows are picked up with no restart. |
| 2 | **Enrich** | Four independent signals per company: the company's **own website read in a real headless Chromium browser (Playwright)**, Wikipedia + Wikidata, GitHub organisation activity and Hacker News mentions. Public pages only; a login wall or bot check is recorded, never bypassed. |
| 3 | **Persist** | Postgres (Neon free tier). Companies, raw signals, every verdict ever made, and every run are stored. |
| 4 | **Judge** | Gemini Flash returns a structured verdict (JSON schema enforced): fit call, confidence, four criteria, evidence tied to named signals, reasoning and a follow-up question. Code then checks the answer (see below). |
| 5 | **Sync back** | Verdicts are written to the Sheet with a Google Cloud service account (no personal login, no keys in URLs). |
| 6 | **Run itself** | An in-app scheduler runs every 5 minutes. `POST /api/run` starts a run on demand and `GET /api/companies` answers queries. |
| 7 | **Ship** | One Dockerfile, deployed on Render's free tier. |
| 8 | **GitHub** | `ci.yml` lints, tests (including a real browser test) and builds the container on every push. `scheduled-run.yml` starts the pipeline on the live app every 30 minutes with nobody clicking anything. |

## The spreadsheet

PastelElectric looks and works like a basic Excel sheet, with the agent built in.

- **Formulas:** `SUM`, `AVERAGE`, `IF`, `COUNTIF`, `SUMIF` and the other common ones, plus sort, copy and paste, and a Count / Sum / Average bar for any selection.
- **Type a company, get a row:** write a name in column A and the agent fills Fit, Confidence, Reasoning, Evidence and a follow-up question. Every edit is saved to the Google Sheet, so both stay in step.
- **Your own columns:** add a column like `Founded`, `Headquarters` or `CEO` and the agent fills it for every company from what the column is called.
- **Images in, rows out:** upload a photo or screenshot of a list, a card or a slide, and Gemini reads it into rows under the columns you have.
- **Files and sheets, like Google Sheets:** a File menu to make a new file, open saved ones, make a copy, rename and delete, with sheet tabs (+ to add, double-click to rename, right-click to duplicate or delete). Files save as you type and are kept in the database, so they are still there next time.
- **A home page, like Excel's start screen:** a greeting, a New row (blank workbook, lead list, budget, trip and planner templates, plus the company research notebook for its owner) and your recent files with search.
- **Accounts and sharing, like Google Sheets:** everyone signs in with an email and password, and every file is private to its owner. Share a file or your notebook with someone's email as a Viewer or an Editor, or turn on "Anyone with the link". A new account starts blank; the company research notebook belongs only to its owner until they share it.
- **Download:** any file as Excel (.xlsx, formulas kept and worked out by Excel) or one sheet as CSV.
- **Case file:** click any row to see the full reasoning, every piece of evidence and where it came from.
- **Scout:** a small detective ferret who lives in the corner. He naps when nothing is happening, hugs a heart when you hover over him, searches with his magnifier while rows fill, cheers when one finishes, and reads his notes while answering questions. Click him to ask about your sheet ("which companies are a strong fit?", "what's the average confidence?"). He answers from the sheet only.
- **Two themes:** Pastel (beige, cream and lavender) and Electric (black, plum and coral).

![PastelElectric in the Pastel theme](assets/dashboard.png)

![PastelElectric in the Electric theme](assets/electric.png)

## How it works

```mermaid
flowchart LR
    S[(Google Sheet)] -->|new or changed rows| P[Pipeline run]
    T1[In-app scheduler<br/>every 5 min] --> P
    T2[GitHub Actions<br/>every 30 min] -->|POST /api/run| P
    T3[Run now button / API] --> P
    P --> W[Website<br/>headless Chromium]
    P --> K[Wikipedia + Wikidata]
    P --> G[GitHub API]
    P --> H[Hacker News API]
    W & K & G & H --> D[(Postgres<br/>signals)]
    D --> J[Gemini judge<br/>+ grounding checks]
    J --> D2[(Postgres<br/>verdicts)]
    D2 -->|service account| S
    D2 --> UI[PastelElectric grid + JSON API]
    UI -->|typed rows, new columns, images| S
```

1. **Read the Sheet.** Each row gets a fingerprint of its input. A row is worked on only if it is new, its input changed, it failed last time, or its verdict is older than 7 days.
2. **Collect signals.** Wikipedia runs first and often gives the official website (Wikidata). Then the browser, GitHub and Hacker News run side by side. Each source has its own timeout and error handling.
3. **Save the signals** in the database.
4. **Judge.** The model gets the fit definition and the signals, and must answer in a fixed JSON shape.
5. **Ground the verdict** (plain code, not the model): evidence that doesn't point at a signal that actually worked is dropped, and confidence is capped by how much evidence exists.
6. **Write back** to the Sheet and the database.

## What "fit" means

The agent asks: *would LH2 AI Labs be a good automation partner for this company?* A company is a **fit** when all four hold:

1. **Operating business:** a real company with a working product or service.
2. **Momentum:** signs of activity, such as hiring, recent launches, press or open-source work.
3. **Automation need:** repetitive, people-heavy work (operations, support, sales, content, data entry) where automation saves real time or money.
4. **Within reach:** a startup or mid-sized company, not a tech giant or frontier AI lab that builds everything itself.

It is **not a fit** if it fails 1 or 4, or already sells the same kind of AI automation. Calls are `Strong fit`, `Possible fit`, `Not a fit` or `Insufficient evidence`. The definition is one environment variable (`FIT_DEFINITION`), so the team can change it without touching code.

## Keeping judgment grounded

The model is told to judge each criterion as met, not met or unknown, and to cite the signal behind every fact. After it answers, code enforces:

| Rule | Effect |
|---|---|
| Evidence must name a signal that worked | Anything else is dropped and noted |
| 0 / 1 / 2 / 3+ working signals | Confidence capped at 0.15 / 0.45 / 0.70 / 0.90 |
| Fewer than 2 grounded evidence items | Capped at 0.40 |
| 2+ criteria unknown | Capped at 0.50 |
| 3+ criteria unknown, or no working signals | Call becomes `Insufficient evidence` |
| Website was guessed (not from the Sheet or Wikidata) | Capped at 0.60 |

Every cap that fires is written next to the reasoning in the Sheet ("Checks: confidence lowered from 0.90 to 0.70 ..."), so a reader can see why.

## Surviving failure

- **One bad site or API never stops the run.** Each signal runs in isolation with a timeout. A whole company failing is marked `Error ... (will retry)` on its row and the run moves on.
- **API limits:** short retries with back-off on 429/5xx. If Gemini's free quota is used up, Groq (also free) takes over; if both are down, a rules-only check marks the row and it is retried next run.
- **No duplicates on rerun:** companies are keyed by a normalised name (`Stripe, Inc.` = `stripe`), signals are upserted per source, and unchanged rows are skipped. The same company twice in the Sheet is judged once and both rows are filled.
- **No overlapping runs:** a lock row in the database stops the scheduler, the button and GitHub from running at the same time (stale locks expire after 30 minutes).
- **Bounded runs:** at most 15 companies per run; the rest roll over to the next one.

## Why these tools

| Choice | Why | Trade-off |
|---|---|---|
| **Python + FastAPI** | Fast to build, typed request models, free API docs at `/docs` | |
| **Playwright (Chromium)** | Most company sites render with JavaScript; a plain HTTP call sees an empty page. Playwright is the most reliable headless browser library | Adds ~400 MB to the image |
| **Gemini Flash** | Generous free tier and native JSON-schema output, so verdicts always parse | Free tier has per-minute limits, hence the Groq fallback |
| **Neon Postgres** | Real Postgres, free, survives restarts and redeploys | Cold start of a second or two |
| **gspread + service account** | Proper machine authentication; the Sheet is shared with one robot email | |
| **Jspreadsheet CE** | Free, MIT-licensed spreadsheet grid with formulas, so the page feels like Excel without building one | Fewer functions than Excel |
| **Render (Docker)** | Free, deploys straight from GitHub, runs a container | Free services sleep when idle, which is why GitHub wakes it every 30 minutes |
| **APScheduler + GitHub cron** | In-app polling gives fast pickup while awake; GitHub guarantees runs even after the app sleeps | |

## Run it yourself

### Locally (no accounts needed)

```bash
pip install -r requirements-dev.txt
playwright install chromium
cp .env.example .env          # leave it empty to use a local CSV "sheet" and SQLite
uvicorn app.main:app --reload # open http://localhost:8000 and type a company in column A
pytest -q                     # 49 tests, including a real browser test
```

Without a Gemini key the agent still runs and marks rows as "basic checks only". Image upload needs the key, and Scout then answers only the common questions (fits, counts, averages, follow-ups).

### Deploy (all free tiers)

1. **Google Sheet + service account.** In Google Cloud, create a project, enable the *Google Sheets API*, create a service account and download its JSON key. Make a Sheet with a tab called `Companies` and headers `Company | Website | Notes`, and share it with the service account's email as Editor.
2. **Gemini key** from Google AI Studio (free). Optional: a Groq key as backup.
3. **Neon** free Postgres: copy the connection string.
4. **Render**: New → Blueprint (or Web Service, Docker) from this repo. Set `DATABASE_URL`, `GOOGLE_SHEET_ID`, `GOOGLE_SERVICE_ACCOUNT_JSON` (paste the whole JSON), `GEMINI_API_KEY`, `RUN_TOKEN` and `OWNER_EMAIL` (the email of the account that owns the Google Sheet notebook; only that account can open it until it is shared).
5. **GitHub**: add the repository variable `APP_URL` (the Render URL) and the secret `RUN_TOKEN` (same value as on Render). The scheduled workflow then runs by itself.

## API

| Method | Path | What it does |
|---|---|---|
| GET | `/` | Home page: new file, templates, recent and shared files |
| GET | `/login` | Sign in or create an account |
| POST | `/api/auth/signup`, `/api/auth/login` | Create an account or sign in (`{"email": ..., "password": ...}`) |
| GET | `/logout` | Sign out |
| GET | `/companies` | The company research notebook (`?nb=<id>` for one shared with you) |
| GET | `/runs` | Run history |
| GET | `/health` | Status, scheduler, last run |
| GET | `/api/files` | Your files |
| GET | `/api/files-shared` | Files shared with you |
| POST | `/api/files` | New file (`{"template": "monthly-budget"}` for a template) |
| GET / POST | `/api/files/{id}/sharing` | Who has access, and share with an email as `view` or `edit`, or set link access |
| GET / PUT / DELETE | `/api/files/{id}` | Open, save (name and sheets) or delete a file |
| POST | `/api/files/{id}/copy` | Make a copy |
| GET | `/api/files/{id}/export.xlsx` | Download as Excel |
| GET | `/api/files/{id}/export.csv?sheet=0` | Download one sheet as CSV |
| GET | `/file/{id}` | A saved file's page |
| GET | `/api/companies?fit=strong_fit` | All companies and their latest verdict, optionally filtered |
| GET | `/api/companies/{name}` | One company: verdict, raw signals and verdict history |
| GET | `/api/runs` | Recent runs and what each did |
| POST | `/api/run` | Start a run now (`{"companies": ["Acme"]}` re-judges those). Public calls are limited to one a minute; `Authorization: Bearer <RUN_TOKEN>` skips the limit |
| POST | `/api/add` | Add a company to the Sheet (`{"company": "Acme", "website": "acme.com"}`) |
| GET | `/api/table` | The whole sheet as the grid shows it |
| POST | `/api/cell` | Save one cell (`{"row": 0, "column": "Company", "value": "Acme"}`); a new company starts a run |
| POST | `/api/columns` | Add a column for the agent to fill (`{"name": "Founded"}`) |
| POST | `/api/upload` | Upload a PNG, JPEG or WebP (up to 6 MB); Gemini reads it into rows |
| POST | `/api/ask` | Ask Scout about the sheet (`{"question": "Which are a strong fit?"}`), up to 12 a minute |

## Project layout

```
app/
  main.py         web app, API and scheduler
  pipeline.py     one run: read Sheet → enrich → judge → write back
  enrich.py       runs every signal in isolation
  signals/        website (Playwright), wikipedia, github, hackernews
  judge.py        Gemini / Groq call, JSON schema, grounding rules
  sheets.py       Google Sheet (service account) and a CSV stand-in for local runs
  db.py           SQLAlchemy models, run lock
  workbook.py     the PastelElectric spreadsheet page, themes and Scout
  ask.py          Scout's answers: Gemini over the sheet, with an offline fallback
  files.py        saved files and sheet tabs, Excel and CSV downloads
  book.py         a saved file's page
  filesui.py      the File menu, Open and Share dialogs and tab styles the pages share
  home.py         the home page
  auth.py         accounts, sign-in sessions and the sign-in page
  dashboard.py    run history page and the case file panel
  static/         fonts, the open-source grid (Jspreadsheet CE, MIT) and Scout's poses
tests/            pipeline, judge, signals (real browser on local pages), API
.github/workflows ci.yml (every push) and scheduled-run.yml (every 30 min)
```

No keys or secrets are in this repository; everything is read from environment variables.
