# Legal Time Docket

A Streamlit app where a lawyer enters rough notes about a task, the LLM
polishes them into a formal billable narrative, and at end of day/week the
app assembles a clean docket grouped by matter that can be copied or emailed.

Built as a single-user prototype for fast feedback. Real auth, multi-user,
and confidentiality features are intentionally deferred — see the plan in
`.cursor/plans/legal-docket-app_*.plan.md` for the roadmap.

## Local setup

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt

cp .env.example .env
# edit .env — at minimum set the key for the provider you use:
#   OPENAI_API_KEY  (OpenAI)   or   GEMINI_API_KEY  (Gemini)
# Set LLM_PROVIDER=openai or gemini, or pick the provider in Settings.

streamlit run app.py
```

The app opens at <http://localhost:8501>. On first run it creates
`data/docket.db` and seeds 3 sample matters + 5 example entries so the demo
is not a cold start. Once you create your first matter, the seed data hides.

## How it works

1. **Quick Entry** — pick a matter, date, duration in 0.1-hour increments,
   type rough notes, hit *Polish*. The LLM returns a formal narrative
   following the rules in [`conventions.md`](conventions.md). Edit if needed,
   then *Save*.
2. **Today** — review entries for any date, edit the narrative, mark
   thumbs-up/down, delete. The raw notes and the original LLM draft are
   kept on every entry so the prompt can be tuned later.
3. **Matters** — add, edit, archive matters.
4. **Generate Docket** — pick a date range, preview as plain text or HTML,
   download as CSV / HTML, or open a pre-filled email in your mail client.
5. **Settings** — lawyer profile, **OpenAI vs Gemini** for the polish step
   (each with its own model id), full data export (CSV + JSON), and the
   feedback log.

### Gemini setup

1. Create an API key in [Google AI Studio](https://aistudio.google.com/apikey).
2. Put it in `.env` as `GEMINI_API_KEY=...` (or `GOOGLE_API_KEY` — both work).
3. Set `LLM_PROVIDER=gemini` and optionally `GEMINI_MODEL=gemini-2.5-flash`,
   or open **Settings** in the app and choose **gemini** there.
4. You only need **one** provider’s key at a time; the other can stay blank.

## Feedback capture

Every saved entry stores three fields:

- `raw_notes` — what was typed
- `polished_draft` — what the LLM returned
- `final_text` — what was saved (after any manual edits)

The diff between `polished_draft` and `final_text` is the highest-signal
data for tuning the prompt. There's also a *Send Feedback* widget in every
page's sidebar that drops free-form notes into a `FeedbackEvent` table,
visible on the Settings page.

## Deploy to a shared link (Render)

Render is the simplest path that gives you HTTPS plus a persistent disk so
the SQLite file survives redeploys. (Streamlit Community Cloud does not —
its filesystem is ephemeral, so don't use it here.)

1. Push this repo to GitHub.
2. On <https://render.com>, create a **Web Service** from the repo.
3. Settings:
   - **Runtime**: Python
   - **Build command**: `pip install -r requirements.txt`
   - **Start command**:
     `streamlit run app.py --server.port $PORT --server.address 0.0.0.0 --server.headless true`
   - **Environment variables** (set the pair for the provider you use):
     - `LLM_PROVIDER` — `openai` or `gemini`
     - `OPENAI_API_KEY` + `OPENAI_MODEL` — if using OpenAI
     - `GEMINI_API_KEY` + `GEMINI_MODEL` — if using Gemini (e.g. `gemini-2.5-flash`)
     - `DOCKET_DB_PATH` — `/var/data/docket.db`
   - **Disks**: add one mounted at `/var/data` (1 GB is overkill but cheap).
4. Deploy. Render gives you a `https://<service-name>.onrender.com` URL.
   Send that to your tester.

### Alternative: Fly.io

```bash
fly launch
fly volumes create docket_data --size 1
# In fly.toml mount the volume at /var/data and set DOCKET_DB_PATH=/var/data/docket.db
fly secrets set OPENAI_API_KEY=sk-...
fly deploy
```

## Project structure

```
legal-docket-app/
  app.py                     # Quick Entry (home)
  pages/
    1_Today.py               # Today's entries: edit / rate / delete
    2_Matters.py             # Matters CRUD
    3_Generate_Docket.py     # Range -> preview -> mailto / CSV / HTML
    4_Settings.py            # Profile / model / exports / feedback log
  db.py                      # SQLModel schema + CRUD + seed
  ai.py                      # LLM polish call with graceful fallback
  docket.py                  # Build + render docket (text / HTML / CSV)
  ui_common.py               # Beta banner + sidebar feedback widget
  conventions.md             # System prompt: legal narrative rules
  requirements.txt
  .env.example
  data/                      # SQLite lives here (gitignored)
```

## What's intentionally not built yet

- Real authentication / multi-user. The app is single-user behind an
  obscure URL.
- Anonymization toggle / local-LLM mode. All raw notes go to OpenAI.
- UTBMS task/activity codes (LEDES e-billing).
- Block-billing detector, travel half-rate, no-charge flag.
- PDF export, Whisper voice transcription, weekly summary email.
- Audit log of entry revisions.

These are scoped in the plan and added once the core loop is validated.

## Tuning the prompt

`conventions.md` is the system prompt. After your tester has used the app
for a few days:

1. Open the Settings page → download all entries as CSV.
2. Look at rows where `polished_draft` differs from `narrative` (the final
   text), or where `rating` is `-1`.
3. Add 1-3 of those raw → final pairs as new examples in `conventions.md`.
4. Redeploy. The prompt improves with every iteration.
