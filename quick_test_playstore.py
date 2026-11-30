"""
STEP 1 of the discovery engine: collect Urban Company Play Store reviews.

What it does
- Confirms the app ID by printing the app's title and its overall rating histogram.
- Pulls the same number of reviews for each star rating (1 to 5), so complaints
  don't drown out everything else. The histogram is saved so we can reweight later.
- Saves everything to data/playstore_reviews.csv. No usernames are stored.

Run:  python step1_collect_playstore.py
"""
import csv
import os

from google_play_scraper import Sort, app, reviews

APP_ID = "com.urbanclap.urbanclap"   # check: the printed title must say Urban Company
PER_STAR = 300                      # reviews per star rating; 5 x 300 = 1,500 total
OUT = "data/playstore_reviews.csv"

os.makedirs("data", exist_ok=True)

# 1. Confirm we have the right app
info = app(APP_ID, lang="en", country="in")
print("App:", info["title"])
print("Overall rating:", info["score"], "from", info["ratings"], "ratings")
print("Rating histogram (1 to 5 stars):", info["histogram"])
with open("data/rating_histogram.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["star", "count"])
    for star, count in zip(range(1, 6), info["histogram"]):
        w.writerow([star, count])

# 2. Pull reviews evenly per star
rows = []
for star in range(1, 6):
    batch, _ = reviews(APP_ID, lang="en", country="in", sort=Sort.NEWEST,
                       count=PER_STAR, filter_score_with=star)
    print(f"{star} star: {len(batch)} reviews")
    for r in batch:
        rows.append({
            "review_id": r["reviewId"],
            "date": r["at"].date().isoformat() if r.get("at") else "",
            "rating": r["score"],
            "thumbs_up": r.get("thumbsUpCount", 0),
            "app_version": r.get("reviewCreatedVersion") or "",
            "text": (r.get("content") or "").replace("\n", " ").strip(),
        })

# 3. Save
with open(OUT, "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)
print(f"Saved {len(rows)} reviews to {OUT}")
