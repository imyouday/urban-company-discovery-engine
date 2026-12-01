# UC Discovery Engine

**Live dashboard:** https://uc-discovery-growth-engine.streamlit.app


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
| 3. Tag | An LLM (Qwen 2.5 7B running locally through Ollama by default: free, no limits) codes each item against the taxonomy (`src/tagging.py`), 8 per call; values forced into the taxonomy; quotes kept only if verbatim | `data/processed/tagged.jsonl` |
| 4. Themes | Stated needs and expectations are embedded locally (free) and clustered (k picked by silhouette); the LLM only names clusters. Verbatim claims pulled from UC documents | `themes.json`, `company_claims.jsonl` |
| 5. Score | Opportunity areas (config.yaml) = reach x link to not returning x product influence x confidence; compared by category, city, household and acquisition channel | dashboard |
| 6. Validate | 20-item golden set labelled by hand, blind; agreement and Cohen's kappa per field; corrections log | `docs/evidence_log.md` |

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
copy .streamlit\secrets.toml.example .streamlit\secrets.toml   # then paste your GROQ_API_KEY
$env:GROQ_API_KEY = "your-key"                                  # only for the dashboard's live "Try it" box
# Local model for tagging (free, unlimited): install Ollama from ollama.com, then
ollama pull qwen2.5:7b
$env:YOUTUBE_API_KEY = "optional-key"
```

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
.venv\Scripts\python run_pipeline.py themes
.venv\Scripts\python run_pipeline.py golden     # then label data\golden\golden_set_to_label.csv by hand
.venv\Scripts\python run_pipeline.py evidence   # writes docs\evidence_log.md
.venv\Scripts\python -m streamlit run app.py
```

**Labelling the golden set.** Open `data/golden/golden_set_to_label.csv`, fill every `human_` column using the
values in `src/tagging.py` (TAXONOMY), without opening `golden_ai_tags.json`. Separate several reason codes with `;`.
Log 2 to 3 cases where you rejected or corrected AI output in `data/golden/corrections.csv`.

## Deploy (public link for mentors)

1. Push this folder to a public GitHub repo, **including `data/processed/` and `data/golden/`**
   (`data/raw/` stays out).
2. share.streamlit.io > New app > pick the repo, main file `app.py`.
3. App settings > Secrets: paste `GROQ_API_KEY = "..."` so the "Try it" tab can tag live text.

## Model choice

Everything is free. Tagging runs on your laptop with Ollama (`llm.provider: ollama`), so there is no daily limit;
it needs about 8 GB of RAM and is slow on a laptop without a GPU (roughly a few hours for 3,000 posts; it resumes
if stopped). The deployed dashboard's "Try it" box uses Groq's free tier (`llm.live_provider`), which a handful of
mentor tests will not exhaust. To tag with Groq or Gemini instead, change `llm.provider` and set that key.
