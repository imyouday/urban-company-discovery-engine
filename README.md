# UC Discovery Engine

An AI discovery engine that reads public conversations about home services in India and finds out why
Urban Company customers do or don't book again within 90 days. Built for Part 1 of the graduation project.

**It goes beyond sentiment.** Every post is coded against a fixed taxonomy tied to the metric breakdown:
journey stage, who actually did the job, symptom vs service framing, whether the person knew who to call,
stated reasons, and repeat signals. Stated needs are clustered into themes, and opportunity areas are scored
against the business metric.

## Pipeline

| Step | What happens | Output |
| --- | --- | --- |
| 1. Collect | Play Store (evenly per star), App Store RSS, 11 city and India subreddits (posts + comment threads), YouTube comments, pasted Trustpilot / complaint-forum / X posts, UC shareholder letters and earnings calls | `data/raw/*.jsonl` |
| 2. Prepare | Dedupe, drop one-word reviews, keyword relevance filter, usernames hashed | `data/processed/items.jsonl` |
| 3. Tag | A local LLM (Qwen 2.5 3B through Ollama: free, no limits, reproducible) codes each item against the taxonomy (`src/tagging.py`), 4 per call; values forced into the taxonomy; quotes kept only if verbatim, otherwise lifted deterministically from the source text | `data/processed/tagged.jsonl` |
| 3b. Post-rules | Deterministic rules over the tagged rows (`src/postrules.py`, no model): relevance for app-store posts, category from the service actually named, one reason code per supporting phrase, provider attribution, `unclear` instead of a guessed who-to-call, and five journey stages instead of seven. Re-runnable, idempotent | `tagged.jsonl` + `tagged_pre_rules.jsonl` |
| 4. Themes | Stated needs and expectations are embedded locally (free) and clustered (k picked by silhouette); the LLM only names clusters. Verbatim claims pulled from UC documents | `themes.json`, `company_claims.jsonl` |
| 5. Score | Opportunity areas (config.yaml) = reach x link to not returning x product influence x confidence; compared by category, city, household and acquisition channel | dashboard |
| 6. Validate | A frozen 20-item baseline, plus a fresh 20 drawn after the rules were written; agreement and Cohen's kappa per field; the labelling file records who filled it (`labelled_by`), so AI-filled numbers can never pass as hand labels; corrections log | `docs/evidence_log.md` |

**Bias handling.** Negativity: Play Store is sampled evenly per star and reweighted to the app's public rating
histogram, and every opportunity is also scored on non-negative posts only. Silent non-returners: household need
moments that never mention UC, and people who left UC without complaining, are tracked as separate signals;
the rest of that gap is covered by interviews and the survey.

**Rules followed.** Public endpoints only. Nothing logs into Urban Company or reads its app. Usernames are hashed.
Trustpilot and similar sites are added by hand to `data/manual/`, not scraped.

## Setup (Windows, PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-pipeline.txt
# Local model for tagging (free, unlimited): install Ollama from ollama.com, then
ollama pull qwen2.5:3b
$env:YOUTUBE_API_KEY = "optional-key"   # only if you enable the YouTube collector
```

No API key is needed for tagging, themes or the dashboard. `.streamlit/secrets.toml` is only for the optional
Gemini provider or the YouTube collector; it is gitignored.

Before running, edit `config.yaml`:
- `sources.appstore.app_id`: the number in the Urban Company app's apps.apple.com URL.
- `sources.playstore.app_id`: confirm it matches the Play Store URL.
- `playstore_rating_distribution`: the percentages per star from the Play Store listing.

Optional inputs:
- `data/manual/*.csv` with columns `source,url,date,rating,city,about_uc,text` (see `_template.csv`).
- `data/docs/*.pdf`: UC shareholder letters and earnings-call transcripts.

## Run

```powershell
.venv\Scripts\python run_pipeline.py collect    # ~20-40 min, mostly Reddit politeness delays
.venv\Scripts\python run_pipeline.py prepare
.venv\Scripts\python run_pipeline.py tag        # resumable; free tier is rate-limited, so it takes a while
.venv\Scripts\python run_pipeline.py postrules  # deterministic corrections; re-runnable, no model
.venv\Scripts\python run_pipeline.py themes
.venv\Scripts\python run_pipeline.py golden     # frozen baseline sample, labelled once
.venv\Scripts\python run_pipeline.py holdout    # fresh sample drawn after the rules; label it and rescore
.venv\Scripts\python run_pipeline.py evidence   # writes docs\evidence_log.md
.venv\Scripts\python -m streamlit run app.py
```

**Labelling the golden set.** Open `data/golden/golden_set_to_label.csv`, fill every `human_` column using the
values in `src/tagging.py` (TAXONOMY), without opening `golden_ai_tags.json`. Separate several reason codes with `;`.
Log 2 to 3 cases where you rejected or corrected AI output in `data/golden/corrections.csv`.
The file currently carries the assistant's labels with `labelled_by` set, so the Quality tab and the evidence log
report them as AI labels. Overwrite them with your own and clear `labelled_by` to get a hand-labelled number.

## Deploy (public link for mentors)

See **`DEPLOY.md`** for the full checklist. Short version: push this folder to a public GitHub repo including
`data/processed/` and `data/golden/` (`data/raw/` stays out), then share.streamlit.io > New app > main file
`app.py`. No secrets required; the "Try it" tab explains itself when no local model is attached.

## Model choice

Everything is free. Tagging runs on the laptop with Ollama (`llm.provider: ollama`, `qwen2.5:3b`), so there is
no daily limit. The 7B model was tried first and does not fit this machine's RAM; the hosted free tier (Groq) was
abandoned after sustained throttling, and its 664 tagged rows are kept in
`data/processed/tagged_groq_partial.jsonl` as a backup. The whole corpus was re-tagged with one model so that
model and source are not confounded. The dashboard's "Try it" box uses the same local model
(`llm.live_provider: ollama`). To use a hosted provider instead, change `llm.provider` and set that key.
