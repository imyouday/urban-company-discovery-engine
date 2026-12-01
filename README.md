<div align="center">

# Repeat Booking Discovery Engine

**Why do customers book a home service again within 90 days, or not?**
An AI-assisted discovery engine built on public conversations about home services in India.

[![Live dashboard](https://img.shields.io/badge/Live%20dashboard-open-0F0F0F?style=for-the-badge)](https://uc-discovery-growth-engine.streamlit.app)
&nbsp;
[![Method](https://img.shields.io/badge/How%20it%20works-read-6E42E5?style=for-the-badge)](docs/how_the_engine_works.md)

<br/><br/>

<a href="https://uc-discovery-growth-engine.streamlit.app">
  <img src="docs/screenshots/summary.png" alt="Dashboard summary: key findings and ranked opportunities" width="900"/>
</a>

</div>

---

## The problem

A customer books a deep clean, an AC service or a plumber. The job gets done and they pay. Some book again within
a few weeks; many don't, and nobody knows what separates the two.

**Goal metric:** the share of customers who complete another booking within 90 days of their first completed
core-category booking in a month. InstaHelp, redos, warranty claims and refunded bookings don't count.

**Constraint on any solution:** no discounts, coupons, memberships or pricing changes, and no changes to what
professionals earn or how they're managed. It has to work from the customer's side.

This repo is **Part 1: discovery**. It doesn't propose a solution; it finds and compares where the opportunity is.

---

## What it answers

| | Question | Where |
|---|---|---|
| 1 | What do customers expect once a booking is complete? | The 8 questions → 1 |
| 2 | How do they decide a home service is needed, and when? | The 8 questions → 2 |
| 3 | Who or what do they turn to for the same or a different service? | The 8 questions → 3 |
| 4 | Why did they or didn't they book again, in their own words? | The 8 questions → 4 |
| 5 | What do they do outside the app? | The 8 questions → 5 |
| 6 | What separates customers who return from those who don't? | The 8 questions → 6 |
| 7 | How do patterns differ by service, city, household and how they found UC? | The 8 questions → 7 |
| 8 | What unmet needs come up again and again? | The 8 questions → 8 |
| + | Which opportunity areas could move the metric, compared side by side? | Opportunities |
| + | How are the two biases in public data handled? | Bias |
| + | How was quality checked? | Quality |

---

## A look inside

<table>
  <tr>
    <td width="50%" valign="top">
      <b>The 8 questions, one at a time</b><br/>
      <sub>Each answer: a plain headline, counts, and real quotes linked to the source post.</sub><br/><br/>
      <img src="docs/screenshots/question-1.png" alt="Question 1: what customers expect after the job"/>
    </td>
    <td width="50%" valign="top">
      <b>What separates returners from leavers</b><br/>
      <sub>Reasons each group gives, sorted by the gap between them.</sub><br/><br/>
      <img src="docs/screenshots/question-6.png" alt="Question 6: returners vs leavers"/>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <b>Opportunity areas, ranked in plain terms</b><br/>
      <sub>How often it comes up, how strongly it's linked to not returning, and whether a product can move it.</sub><br/><br/>
      <img src="docs/screenshots/opportunities.png" alt="Opportunity areas"/>
    </td>
    <td width="50%" valign="top">
      <b>How the results can be trusted</b><br/>
      <sub>Quote check, fixed labels, a blind hand-labelled sample, and every mistake caught and fixed.</sub><br/><br/>
      <img src="docs/screenshots/quality.png" alt="Quality checks"/>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <b>Patterns by type of need and by city</b><br/>
      <sub>Top problem per type of need; who people turn to across 9 cities.</sub><br/><br/>
      <img src="docs/screenshots/question-7.png" alt="Question 7: by segment and city"/>
    </td>
    <td width="50%" valign="top">
      <b>Both biases in public data, handled</b><br/>
      <sub>Complaints are over-represented; people who quietly leave leave no trace.</sub><br/><br/>
      <img src="docs/screenshots/bias.png" alt="Bias handling"/>
    </td>
  </tr>
</table>

> Tip: any section opens directly by link, e.g.
> [`?view=Opportunities`](https://uc-discovery-growth-engine.streamlit.app/?view=Opportunities) or
> [`?view=The+8+questions&q=6`](https://uc-discovery-growth-engine.streamlit.app/?view=The+8+questions&q=6).

---

## How it works

```mermaid
flowchart LR
    A[Gather<br/>public posts] --> B[Keep what's<br/>relevant]
    B --> C[Read each post<br/>against fixed labels]
    C --> D[Group stated needs<br/>by meaning]
    C --> E[Map to opportunity<br/>areas]
    D --> E
    E --> F[Dashboard]
    C -. checks .-> G[Quality:<br/>quotes, labels,<br/>hand sample]
```

| Step | What happens | The rule behind it |
|---|---|---|
| **1. Gather** | Reviews, community posts, video comments and UC's own filings (table below) | Public sources only. No logged-in pages, no scraping the UC app. Usernames never stored. |
| **2. Keep what's relevant** | Duplicates and off-topic posts removed: 12,534 → 11,114 → 5,606 posts | Professionals talking about their own jobs, spam and one-word reviews are excluded. |
| **3. Read** | Each post gets labels: service, moment in the journey, who did the job, reasons for booking again or not, and a word-for-word quote | The label list was written before reading the data. Labels outside it are rejected; quotes not found exactly in the post are deleted. |
| **4. Find patterns** | Needs people state in their own words are grouped by similarity of meaning | A group counts as a pattern only if it appears in **2+ independent sources**. AI names groups; it doesn't form them. |
| **5. Compare opportunities** | Labels map to areas tied to the metric's steps, compared across types of need | Ranked on how often, how strongly linked to not returning, and whether a customer-side product can move it. Price and professional management are shown but not ranked. |
| **6. Check quality** | Quote check, fixed labels, a blind hand-labelled sample, a log of mistakes fixed | See the Quality section of the dashboard. |

### Sources

| Source | Collected | What it adds |
|---|---:|---|
| Play Store reviews | 2,000 | Pulled evenly across 1 to 5 stars, then weighted back to the real rating mix |
| App Store reviews (India) | 450 | iOS customers |
| Reddit city communities | 8,135 | 9 cities (Mumbai, Bengaluru, Delhi, Chennai, Pune, Hyderabad, Gurgaon, Kolkata, Noida): finding a plumber, an electrician, a cleaner, in people's own words |
| YouTube comments | 1,949 | Under UC videos **and** under home-repair videos that never mention UC |
| UC shareholder letters & earnings calls | 5 filings | What the company itself says about repeat customers |

Of the 5,606 posts kept, **3,629** are about getting a home service done. Trustpilot and complaint forums were
skipped: their terms forbid automated collection.

### Handling the two biases

| Bias | What's done about it |
|---|---|
| **Complaints are over-represented** | Play Store sampled evenly by star and reweighted to the public rating mix (86% five-star). Every opportunity also measured on non-complaint posts only. Praise kept as evidence of why people return. |
| **People who quietly leave leave no trace** | Conversations where someone needs a home service and never mentions UC (city subreddits, home-repair video comments) stand in for them. The survey and interviews cover the rest. |

### Quality checks

- **Quotes are real.** Every quote shown is checked against the original post; mismatches are deleted automatically.
- **Labels from a fixed list,** written before reading the data.
- **Blind hand check.** 20 posts (5 per source) labelled by hand without seeing the AI's labels, compared question by
  question: **119 of 180 labels match**. Closest on service, relevance and type of need (15–20 of 20); furthest on
  reasons given (5 of 20 match exactly), who did the job and whether the writer knew who to call (11 of 20 each).
  Labelling page: `label_golden.py`.
- **Mistakes caught and fixed:** a 50-post trial led to 4 rule fixes; five-star reviews wrongly dropped were re-read
  (180 kept, 14 dropped, was 91 / 103); a counting error that doubled one opportunity was fixed before ranking.

---

## Limits

- Public posts show **what people say and how often**, not the share of all UC customers who feel it. The survey
  and interviews size it.
- City is compared on Reddit only (9 city communities). Household type and how people found UC are rarely stated in
  public posts, so they aren't compared here.
- App Store reviews aren't reweighted; only the Play Store rating mix is public.

---

## Run it yourself

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-pipeline.txt
$env:YOUTUBE_API_KEY = "your-key"            # optional, for YouTube comments

.venv\Scripts\python run_pipeline.py collect        # or: collect playstore appstore reddit youtube
.venv\Scripts\python run_pipeline.py prepare
.venv\Scripts\python run_pipeline.py tag-export 5606 # writes prompt files to data/processed/cc_batches/
#   answer each prompt file (Claude Code), saving <batch>.response.json next to it
.venv\Scripts\python run_pipeline.py tag-import     # validates labels and quotes, saves tagged.jsonl
.venv\Scripts\python run_pipeline.py themes         # groups needs; writes themes_to_name.md
.venv\Scripts\python run_pipeline.py themes-name    # reads group names from themes_names.json
.venv\Scripts\python run_pipeline.py golden         # blank 20-post sample to label by hand
.venv\Scripts\python -m streamlit run app.py
```

The dashboard only reads committed files in `data/processed/` and `data/golden/`. It needs no keys or secrets.

### Repo layout

```
app.py                 dashboard
run_pipeline.py        one command per step
config.yaml            sources, keywords, opportunity areas (edit this, not the code)
src/
  collectors.py        Play Store, App Store, Reddit, YouTube, PDFs
  tagging.py           the fixed label list and validation
  handoff_tagging.py   export prompts / import answers
  themes.py            grouping needs, company claims
  analysis.py          bias weights, opportunity areas, comparisons
  evaluate.py          golden set and agreement
data/processed/        tagged posts, themes, prompt files and answers (kept as evidence)
data/golden/           hand-labelled sample and corrections
docs/                  how_the_engine_works.md
```

---

<sub>Independent product discovery project built on public data for a PM fellowship. Not affiliated with or
endorsed by Urban Company.</sub>
