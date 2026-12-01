# Deploy the dashboard

Only the dashboard is deployed. The pipeline (collect → prepare → tag → themes) stays on the laptop, because
tagging runs through Claude Code (see docs/how_the_engine_works.md) and the raw collection takes hours. The app reads the finished files in
`data/processed/` and `data/golden/`, which are committed with the repo.

**No API key or secret is needed.** The "Try it" tab is a keyless similarity search over the tagged posts.

## What must be in the deploy

| Path | Why |
| --- | --- |
| `app.py`, `src/`, `config.yaml` | the app and its taxonomy/rules |
| `data/processed/tagged.jsonl` | 3,346 tagged items, the whole dataset |
| `data/processed/themes.json`, `run_log.json` | themes tab and the volume metrics |
| `data/golden/*.csv`, `golden_ai_tags.json` | quality tab |
| `requirements.txt`, `runtime.txt` | runtime only; the pipeline deps are not needed |
| `.streamlit/config.toml` | theme, headless server, analytics off |

Keep out: `.venv/`, `data/raw/`, `.streamlit/secrets.toml`, `__pycache__/`. The `.gitignore` and
`.dockerignore` in this folder already exclude them.

## Pre-flight (run from `engine/`)

```powershell
.venv\Scripts\python run_pipeline.py evidence     # refresh docs/evidence_log.md
$env:PYTHONIOENCODING='utf-8'
.venv\Scripts\python -m streamlit run app.py      # click through all six tabs once
```

## Route A: Streamlit Community Cloud (free, public URL, easiest)

Live app: **https://uc-discovery-growth-engine.streamlit.app** (Streamlit Community Cloud, Python 3.11, no secrets; redeploys on every push to `main`).

Live repo: **https://github.com/imyouday/urban-company-discovery-engine** (public, branch `main`, app at `app.py`).

1. share.streamlit.io → sign in with GitHub → **Create app** → *Deploy a public app from GitHub*.
2. Repository `imyouday/urban-company-discovery-engine`, branch `main`, main file path `app.py`.
3. Advanced settings → Python **3.11** to match `runtime.txt`.
4. Deploy. First build takes a few minutes; later pushes redeploy automatically.
5. Do **not** add secrets: none are used.

Pushing an update:

```powershell
git add -A; git commit -m "what changed"; git push
```

## Route B: Docker (Render, Hugging Face Spaces, any VM)

```powershell
docker build -t uc-discovery-engine .
docker run -p 8501:8501 uc-discovery-engine
# health check
curl http://localhost:8501/_stcore/health
```

The image already exposes 8501, sets a `HEALTHCHECK`, and runs headless. For Render/HF Spaces, point them at
this `Dockerfile`; nothing else needs configuring.

## Route C: local demo (no host at all)

```powershell
.venv\Scripts\python -m streamlit run app.py      # http://localhost:8501
```

Good enough for a recorded walkthrough or a live screen-share; no build step, no account.

## Post-deploy checks

1. `GET /_stcore/health` returns `ok`.
2. Overview tab shows 2,500 collected, 2,064 tagged, 945 relevant, 100% quotes verified.
3. Quality tab shows the 20-item agreement table and the corrections list.
4. Themes tab shows 12 clusters.
5. Try it tab: on a host without Ollama it shows the explanation, not an error. Locally it tags text.

## Refreshing the data later

Re-run `prepare`/`tag`/`themes`/`evidence` on the laptop, commit the changed files in `data/processed/` and
`data/golden/`, push. The host rebuilds on push (Streamlit Cloud) or on the next image build.
