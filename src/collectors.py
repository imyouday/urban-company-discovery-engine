"""Collectors for public sources. Each returns a list of items in one shared shape:

    id, source, source_type, url, date, rating, title, text, city, author_hash, context, uc_specific

Only public endpoints are used. Nothing logs into Urban Company or reads its app.
"""
from __future__ import annotations

import csv
import time
from datetime import datetime, timezone

import requests

from .common import DOCS, MANUAL, anon, get_secret, item_id

CITY_SUBS = {
    "bangalore": "Bengaluru", "mumbai": "Mumbai", "delhi": "Delhi", "pune": "Pune",
    "hyderabad": "Hyderabad", "chennai": "Chennai", "gurgaon": "Gurugram", "noida": "Noida",
    "kolkata": "Kolkata",
}


def _item(source, source_type, native_id, text, **kw) -> dict:
    return {
        "id": item_id(source, str(native_id)),
        "source": source,
        "source_type": source_type,
        "url": kw.get("url", ""),
        "date": kw.get("date", ""),
        "rating": kw.get("rating"),
        "title": kw.get("title", ""),
        "text": (text or "").strip(),
        "city": kw.get("city", ""),
        "author_hash": anon(kw.get("author")),
        "context": kw.get("context", ""),
        "uc_specific": kw.get("uc_specific", False),
    }


# ---------------------------------------------------------------- Play Store
def collect_playstore(cfg: dict, log=print) -> list[dict]:
    from google_play_scraper import Sort, reviews

    out = []
    for star in (1, 2, 3, 4, 5):  # stratified by star so ratings can be reweighted later
        got, token = [], None
        while len(got) < cfg["per_star"]:
            batch, token = reviews(
                cfg["app_id"], lang=cfg["lang"], country=cfg["country"], sort=Sort.NEWEST,
                count=min(200, cfg["per_star"] - len(got)), filter_score_with=star, continuation_token=token,
            )
            if not batch:
                break
            got.extend(batch)
            if token is None:
                break
        log(f"  play store {star} star: {len(got)}")
        for r in got:
            out.append(_item(
                "playstore", "app_review", r["reviewId"], r.get("content"),
                date=r["at"].isoformat() if r.get("at") else "", rating=r.get("score"),
                author=r.get("userName"), context=f"app version {r.get('reviewCreatedVersion') or 'unknown'}",
                url=f"https://play.google.com/store/apps/details?id={cfg['app_id']}", uc_specific=True,
            ))
    return out


# ---------------------------------------------------------------- App Store
def collect_appstore(cfg: dict, log=print) -> list[dict]:
    if not cfg.get("app_id"):
        log("  app store skipped: set sources.appstore.app_id in config.yaml")
        return []
    out = []
    for page in range(1, cfg["pages"] + 1):
        url = (f"https://itunes.apple.com/{cfg['country']}/rss/customerreviews/page={page}"
               f"/id={cfg['app_id']}/sortby=mostrecent/json")
        resp = requests.get(url, timeout=20)
        if resp.status_code != 200:
            break
        entries = resp.json().get("feed", {}).get("entry", [])
        if isinstance(entries, dict):
            entries = [entries]
        reviews = [e for e in entries if "im:rating" in e]
        if not reviews:
            break
        for e in reviews:
            out.append(_item(
                "appstore", "app_review", e["id"]["label"], e.get("content", {}).get("label"),
                title=e.get("title", {}).get("label", ""), rating=int(e["im:rating"]["label"]),
                date=e.get("updated", {}).get("label", ""), author=e.get("author", {}).get("name", {}).get("label"),
                url=f"https://apps.apple.com/{cfg['country']}/app/id{cfg['app_id']}", uc_specific=True,
            ))
        time.sleep(1)
    log(f"  app store: {len(out)}")
    return out


# ---------------------------------------------------------------- Reddit
def _reddit_get(url: str, ua: str, params: dict | None = None):
    """Public PullPush mirror: reddit.com JSON blocks this host (403/429)."""
    resp = requests.get("https://api.pullpush.io/reddit/search/" + url, params=params, timeout=30)
    if resp.status_code == 429:
        time.sleep(30)
        resp = requests.get("https://api.pullpush.io/reddit/search/" + url, params=params, timeout=30)
    resp.raise_for_status()
    return resp.json().get("data", [])


def _walk_comments(children, post, sub, out, depth=0):
    for c in children:
        if c.get("kind") != "t1":
            continue
        d = c["data"]
        body = d.get("body", "")
        if body and body not in ("[deleted]", "[removed]"):
            out.append(_item(
                "reddit", "forum_comment", d["id"], body,
                date=datetime.fromtimestamp(d.get("created_utc", 0), tz=timezone.utc).isoformat(),
                author=d.get("author"), city=CITY_SUBS.get(sub.lower(), ""),
                url="https://www.reddit.com" + d.get("permalink", ""),
                context=f"r/{sub} | reply to: {post.get('title', '')[:140]}",
            ))
        replies = d.get("replies")
        if isinstance(replies, dict) and depth < 3:
            _walk_comments(replies["data"]["children"], post, sub, out, depth + 1)


def collect_reddit(cfg: dict, log=print) -> list[dict]:
    ua, out, seen = cfg["user_agent"], [], set()
    for sub in cfg["subreddits"]:
        for q in cfg["queries"]:
            try:
                posts = _reddit_get("submission/", ua,
                                    {"q": q, "subreddit": sub, "size": cfg["posts_per_query"], "sort": "desc"})
            except Exception as e:  # missing or private subreddit, rate limit, etc.
                log(f"  reddit r/{sub} '{q}': skipped ({e})")
                continue
            for rank, p in enumerate(posts):
                if p["id"] in seen:
                    continue
                seen.add(p["id"])
                out.append(_item(
                    "reddit", "forum_post", p["id"], p.get("selftext", ""), title=p.get("title", ""),
                    date=datetime.fromtimestamp(p.get("created_utc", 0), tz=timezone.utc).isoformat(),
                    author=p.get("author"), city=CITY_SUBS.get(sub.lower(), ""),
                    url="https://www.reddit.com" + p.get("permalink", ""), context=f"r/{sub} | search: {q}",
                ))
                if rank < cfg["comments_for_top_posts"] and p.get("num_comments", 0) > 0:
                    try:
                        comments = _reddit_get("comment/", ua, {
                            "link_id": p.get("name") or "t3_" + p["id"], "size": 200,
                        })
                        for c in comments:
                            out.append(_item(
                                "reddit", "forum_comment", c["id"], c.get("body", ""),
                                date=datetime.fromtimestamp(c.get("created_utc", 0), tz=timezone.utc).isoformat(),
                                author=c.get("author"), city=CITY_SUBS.get(sub.lower(), ""),
                                url="https://www.reddit.com" + c.get("permalink", ""),
                                context=f"r/{sub} | reply to: {p.get('title', '')[:140]}",
                            ))
                    except Exception as e:
                        log(f"  reddit comments {p['id']}: skipped ({e})")
                    time.sleep(cfg["seconds_between_requests"])
            time.sleep(cfg["seconds_between_requests"])
        log(f"  reddit r/{sub}: running total {len(out)}")
    return out


# ---------------------------------------------------------------- YouTube
def collect_youtube(cfg: dict, log=print) -> list[dict]:
    key = get_secret("YOUTUBE_API_KEY")
    if not key:
        log("  youtube skipped: set YOUTUBE_API_KEY")
        return []
    out = []
    for q in cfg["queries"]:
        s = requests.get("https://www.googleapis.com/youtube/v3/search", timeout=20, params={
            "part": "snippet", "q": q, "type": "video", "maxResults": cfg["videos_per_query"],
            "regionCode": "IN", "relevanceLanguage": "en", "key": key,
        }).json()
        for v in s.get("items", []):
            vid, vtitle = v["id"]["videoId"], v["snippet"]["title"]
            c = requests.get("https://www.googleapis.com/youtube/v3/commentThreads", timeout=20, params={
                "part": "snippet", "videoId": vid, "maxResults": cfg["comments_per_video"],
                "textFormat": "plainText", "order": "relevance", "key": key,
            }).json()
            for t in c.get("items", []):
                sn = t["snippet"]["topLevelComment"]["snippet"]
                out.append(_item(
                    "youtube", "video_comment", t["id"], sn.get("textDisplay"), date=sn.get("publishedAt", ""),
                    author=sn.get("authorDisplayName"), url=f"https://www.youtube.com/watch?v={vid}",
                    context=f"video: {vtitle[:140]}",
                ))
    log(f"  youtube: {len(out)}")
    return out


# ---------------------------------------------------------------- Manual CSVs
def collect_manual(log=print) -> list[dict]:
    """Any CSV in data/manual/ with columns: source, url, date, rating, text (rating optional).

    Use this for Trustpilot, consumer complaint forums, X posts, Quora answers or anything you copy by hand
    from pages you are allowed to read.
    """
    out = []
    for path in sorted(MANUAL.glob("*.csv")):
        if path.name.startswith("_template"):
            continue
        with open(path, encoding="utf-8-sig") as f:
            for i, row in enumerate(csv.DictReader(f)):
                text = (row.get("text") or "").strip()
                if not text:
                    continue
                src = (row.get("source") or path.stem).strip().lower()
                rating = row.get("rating")
                out.append(_item(
                    src, "manual", f"{path.name}:{i}", text, url=row.get("url", ""), date=row.get("date", ""),
                    rating=int(rating) if rating and rating.strip().isdigit() else None,
                    city=row.get("city", ""), context=f"manual: {path.name}",
                    uc_specific=(row.get("about_uc", "").strip().lower() in ("1", "yes", "true")),
                ))
    log(f"  manual CSVs: {len(out)}")
    return out


# ---------------------------------------------------------------- Company documents
def collect_company_docs(log=print) -> list[dict]:
    """Shareholder letters and earnings-call transcripts saved as PDFs in data/docs/. Split into paragraphs."""
    from pypdf import PdfReader

    out = []
    for path in sorted(DOCS.glob("*.pdf")):
        reader = PdfReader(str(path))
        for page_no, page in enumerate(reader.pages, start=1):
            text = page.extract_text() or ""
            chunks, buf = [], ""
            for para in text.split("\n\n") if "\n\n" in text else text.split(". "):
                buf += para.strip() + " "
                if len(buf) > 700:
                    chunks.append(buf.strip())
                    buf = ""
            if buf.strip():
                chunks.append(buf.strip())
            for j, ch in enumerate(chunks):
                out.append(_item("company_doc", "company_doc", f"{path.name}:{page_no}:{j}", ch,
                                 context=f"{path.name} p.{page_no}", uc_specific=True))
    log(f"  company documents: {len(out)} passages from {len(list(DOCS.glob('*.pdf')))} PDFs")
    return out
