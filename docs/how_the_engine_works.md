# How the discovery engine works (plain words)

Built 1 Dec 2026. All numbers below come from `engine/data/processed/run_log.json`, `tagged.jsonl`,
`themes.json` and the dashboard. Nothing here is estimated.

## What it is for
The engine reads public posts about home services in India and asks one question: **why do customers who
had an acceptable first booking not book again within 90 days?** It does not answer the question for me. It
sorts the evidence so I can see which reasons come up most often, across which sources, and which of them a
customer-side product could change.

## The pipeline, step by step

| Step | What happens | File |
|---|---|---|
| 1. Collect | Pulls public text from 5 places (below). Usernames are hashed straight away. | `src/collectors.py` |
| 2. Prepare | Removes duplicates, drops very short posts, keeps only posts about home services or UC. | `run_pipeline.py prepare` |
| 3. Tag | An AI reads each post and fills in fixed fields (service, journey stage, reasons, quote...). Code then checks every answer. | `src/tagging.py`, `src/handoff_tagging.py` |
| 4. Themes | Groups the "unmet needs" people describe by meaning, using maths, not the AI. The AI only names each group. | `src/themes.py` |
| 5. Score | Turns tags into an opportunity score for each step of the metric's KPI tree. | `src/analysis.py`, `config.yaml` |
| 6. Check | A 20-post golden set I label by hand, blind, to measure how often the AI agrees with me. | `src/evaluate.py` |
| 7. Show | A public Streamlit dashboard, including a "try it" box. | `app.py` |

### 1. Collect: where the data comes from

| Source | Raw items | What it covers |
|---|---|---|
| Google Play reviews of the UC app | 2,000 | 400 per star rating (1 to 5), so every rating is represented |
| Apple App Store reviews (India) | 450 | Apple's public review feed, merged over several runs because the feed is flaky |
| Reddit, 9 city communities | 8,135 | Mumbai, Bengaluru, Delhi, Chennai, Pune, Hyderabad, Gurgaon, Kolkata, Noida: posts and comments from searches like "plumber", "electrician", "maid" and "urban company", via the PullPush archive |
| YouTube comments | 1,949 | Comments on UC review videos **and** on home-problem videos that never mention UC ("AC not cooling what to do", "wall seepage solution") |
| UC's own documents | 493 passages | 3 shareholder letters and 2 earnings-call transcripts from NSE/BSE |

Raw posts (excluding the company documents): **12,534**. After removing duplicates: **11,114**. After the
relevance filter: **5,606**.

The relevance filter keeps a post if its own words mention a home service or UC, or if it has 8+ words and
sits under a video or search that matched. A video about UC's IPO was dropped (investors, not customers).

### 2. Tag: how the AI reads each post

- **Model:** Claude Opus 5.5, run inside Claude Code on my Pro plan, with no API key. The same prompt
  (`tagging.SYSTEM` + `build_prompt`) is written to files in `data/processed/cc_batches/` (143 batch files of
  up to 25 posts, including a 50-post trial and a re-tag), answered by Claude, then read back in. The prompt files and answers are kept as evidence.
- **Fixed taxonomy:** every field has a closed list of allowed values, written before looking at the data:
  service, journey stage, repeat signal, who did the job, symptom vs service framing, whether they knew who
  to call, reasons, tone, household and how they found UC.
- **Code never trusts the AI as-is.** On import, `_clean()`:
  1. forces any value outside the allowed list back into it;
  2. looks up the **need segment** from the service with a fixed table (the AI never picks the segment):
     - routine care = regular cleaning, salon
     - planned maintenance = AC service, deep cleaning, pest control, water purifier
     - reactive repairs = AC repair, plumbing, electrical, carpentry, appliance repair, waterproofing
     - one-off = painting, installation
     - none = InstaHelp (excluded from the metric), other, or no service named;
  3. checks the **evidence quote is word-for-word** in the post. If not, the quote is deleted.
- **Result:** 5,606 posts tagged, **3,629 relevant**, and all 3,629 quotes passed the verbatim check.

### 3. Themes: finding what we didn't think to ask
Every "unmet need" and "what they expected after the job" phrase (906 phrases) is turned into a vector with a
small local model (`all-MiniLM-L6-v2`). K-means then tries 5 to 12 groups and keeps the number that separates
best (8). Claude only **names** each group, from its most central phrases; it does not merge, split or move
anything. A theme counts as a **pattern only if it appears in 2+ independent sources**. All 8 do.

| Theme | Phrases | Sources |
|---|---|---|
| Expect follow-through until the fix holds | 226 | 4 |
| Reachable support and service in their area | 171 | 4 |
| A repair diagnosed and fixed properly | 156 | 4 |
| A trustworthy pro for small, everyday jobs | 127 | 3 |
| Refunds and backup when bookings fail | 82 | 4 |
| Cleaning scoped and done as booked | 74 | 3 |
| Pest control that lasts | 44 | 3 |
| Water purifier that works and gets installed | 26 | 4 |

The separation score (silhouette) is 0.11, which is low: these are rough groupings with fuzzy edges.

Company claims: 31 sentences from UC's documents that mention repeat use, retention, frequency or cohorts.
They are cut straight from the text, so they are verbatim by construction. Example: "Share of retained
users in the NTV" goes from 72.1% (FY22) to 84.9% (H1 FY26).

### 4. Opportunity score
Each opportunity area in `config.yaml` is a rule over the tags (e.g. "symptom framing AND didn't know who to
call" = *Unsure what the problem is or who fixes it*), tied to one step of the KPI tree.

**Score = reach × link to not returning × influence × confidence**

- **reach:** share of relevant posts that match, averaged between all posts and non-negative posts only.
- **link to not returning:** among matching posts that say anything about coming back, the share that did not
  (smoothed so tiny counts don't jump to 0 or 1).
- **influence:** 1 if a customer-side product can move it, 0.5 if partly, 0 if outside the brief (price,
  professional operations). Price and service quality are still shown, with their reach, but score 0.
- **confidence:** how many sources show it (3+ = full) × the AI's own confidence.

The score is also computed **separately inside each need segment**: routine care n=233, planned maintenance
n=414, reactive repairs n=358, one-off n=45. Small segments (one-off) are noisy.

## The two biases and what the engine does about them

**Bias 1: public posts are mostly complaints.** Of relevant posts, 1,958 are negative, 1,103 neutral and 568
positive.
- Play Store is pulled evenly per star, then reweighted to the app's public rating histogram (86.27% five-star),
  so 1-star reviews count only as often as they really occur.
- Every reach number is also computed on non-negative posts only, so a theme that lives only in angry posts
  can't dominate.
- Five-star reviews were deliberately kept as relevant (see "AI-detected fix" below).

**Bias 2: people who quietly stop using UC don't write reviews.** The engine stands in for them with **need
moments that don't mention UC at all**: Reddit and YouTube posts where someone has a home problem and is
deciding what to do. 1,187 relevant posts never mention UC (938 Reddit, 249 YouTube). Of 1,056 need moments, 689
don't involve UC; where a provider is named, it's most often DIY (32) or a local handyman (8).

## Where humans corrected the AI
1. **Trial review (3 rows in `data/golden/corrections.csv`), which led to 4 approved fixes:**
   - posts by professionals about their own work are not relevant;
   - a new `waterproofing` category;
   - "knew who to call" is reported for Reddit and YouTube only (app reviews never say);
   - a new reason code `wants_same_pro_direct`.
2. **AI-detected fix:** in the first full wave, the tagging helpers marked 103 of 194 five-star app reviews "not
   relevant" (short praise, praise of a named professional). That would have deleted the positive side and
   made the data even more negative. The rule was rewritten, 142 reviews were re-tagged, and the result is 180
   relevant vs 14 not. The before-fix file is kept as `data/processed/tagged_wave1_before_fix.jsonl`.
3. **Golden set:** 20 posts (5 per source) in `data/golden/golden_set_to_label.csv`, labelled by hand, blind, on 2 Dec
   with `label_golden.py`. 119 of 180 labels match the AI. Biggest gaps: who did the job (on 9 app reviews the AI said
   Urban Company, the hand label said not stated), knew who to call (9 posts: hand said yes, AI said can't tell),
   and reasons given (5 of 20 match exactly).
   The AI's answers sit in a separate file so the labelling stays blind. Agreement shows on the dashboard's
   Quality tab once labelled.

## Limitations (read before quoting a number)
- **Reddit covers 9 city communities** via the PullPush archive. The archive refused a few Noida searches
  (429 "too many requests"), so Noida is thinner. Reddit skews to younger, urban, tech-working renters.
- **App Store is not reweighted:** only Play Store has a public star histogram in the config, so App Store
  reviews keep weight 1 (their negativity is handled only by the non-negative view).
- **Trustpilot and complaint sites skipped:** their terms forbid scraping.
- **"Knew who to call" is mostly unclear:** of 1,725 relevant Reddit/YouTube posts, 1,043 don't say; 112 no, 570 yes.
- **Some YouTube searches pulled career videos** ("Is being an electrician worth it", plumber job interviews).
  These were correctly tagged not relevant, but they show the non-UC YouTube data is thinner than its raw count.
- **Themes overlap** (silhouette 0.11).
- **Ranking changed when 8 cities were added.** With Bengaluru-only Reddit, *after-job follow-through* ranked
  first. With 9 cities, *informal network comes first* (201 posts, mostly local handymen; score 1.34) ranks first and
  follow-through second (193 posts, 0.61; scored at half influence because warranty and refund handling is
  operations and excluded from the metric). Local handymen dominate in Kolkata, Pune and Chennai.
- **Bug fixed 1 Dec:** posts with no stated expectation were counted as having one, which had doubled the top
  area to 263 posts. Fixed in `analysis._predicate`.
- **Public text is not the customer base.** The engine shows what people say and how often across sources, not
  the share of UC's customers who feel it. The survey and interviews test that.

## How to rerun
```
cd engine
python run_pipeline.py collect      # or: collect playstore appstore youtube reddit
python run_pipeline.py prepare
python run_pipeline.py tag-export 3346    # writes prompt files; Claude Code answers them
python run_pipeline.py tag-import         # validates and saves
python run_pipeline.py themes             # clusters + company claims; writes themes_to_name.md
python run_pipeline.py themes-name        # reads Claude's names from themes_names.json
python run_pipeline.py golden             # blank golden set
streamlit run app.py
```
