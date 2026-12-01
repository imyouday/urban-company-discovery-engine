"""Collectors for public sources. Each returns a list of items in one shared shape:

    id, source, source_type, url, date, rating, title, text, city, author_hash, context, uc_specific

Only public endpoints are used. Nothing logs into Urban Company or reads its app.
"""
from __future__ import annotations

import csv
import time
from datetime import datetime, timezone

import requests

from .common import DOCS, MANUAL, RAW, anon, get_secret, item_id, read_jsonl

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
    # Apple serves a different set of empty pages on each run, so sweep all pages a few times,
    # keep every page that comes back, and add to what earlier runs saved (deduplicated by id).
    prev = RAW / "appstore.jsonl"
    out = read_jsonl(prev) if prev.exists() else []
    seen, done = {r["id"] for r in out}, set()
    for _ in range(cfg.get("passes", 3)):
        for page in range(1, cfg["pages"] + 1):
            if page in done:
                continue
            got = _appstore_page(cfg, page)
            if got:
                done.add(page)
            for item in got:
                if item["id"] not in seen:
                    seen.add(item["id"])
                    out.append(item)
            time.sleep(1)
    missing = sorted(set(range(1, cfg["pages"] + 1)) - done)
    log(f"  app store: {len(out)} (pages never returned: {missing or 'none'})")
    return out


def _appstore_page(cfg: dict, page: int) -> list[dict]:
    """One page of Apple's public review feed (the sortby URL variant always comes back empty)."""
    url = (f"https://itunes.apple.com/{cfg['country']}/rss/customerreviews/page={page}"
           f"/id={cfg['app_id']}/json")
    reviews = []
    for _ in range(3):
        resp = requests.get(url, timeout=20)
        if resp.status_code == 200:
            entries = resp.json().get("feed", {}).get("entry", [])
            if isinstance(entries, dict):
                entries = [entries]
            reviews = [e for e in entries if "im:rating" in e]
        if reviews:
            break
        time.sleep(2)
    return [_item(
        "appstore", "app_review", e["id"]["label"], e.get("content", {}).get("label"),
        title=e.get("title", {}).get("label", ""), rating=int(e["im:rating"]["label"]),
        date=e.get("updated", {}).get("label", ""), author=e.get("author", {}).get("name", {}).get("label"),
        url=f"https://apps.apple.com/{cfg['country']}/app/id{cfg['app_id']}", uc_specific=True,
    ) for e in reviews]


# ---------------------------------------------------------------- Reddit
# Anonymous reddit.com JSON returns 403 from this machine and new API apps can't be created on the
# account, so we read Reddit's public archive (PullPush). It is slow and flaky: long timeout, 4 tries.
def _pullpush(kind: str, params: dict) -> list[dict]:
    """PullPush allows only a few requests a minute: back off hard on 429 (too many requests)."""
    for attempt in range(4):
        try:
            resp = requests.get(f"https://api.pullpush.io/reddit/search/{kind}/", params=params, timeout=90)
            if resp.status_code == 200:
                return resp.json().get("data", [])
            wait = 90 * (attempt + 1) if resp.status_code == 429 else 15 * (attempt + 1)
        except (requests.RequestException, ValueError):
            wait = 15 * (attempt + 1)
        time.sleep(wait)
    raise RuntimeError(f"pullpush {kind} failed 4 times")


def _utc(ts) -> str:
    return datetime.fromtimestamp(float(ts or 0), tz=timezone.utc).isoformat()


def collect_reddit(cfg: dict, log=print, checkpoint=None) -> list[dict]:
    # Resume: keep what an earlier (interrupted) run saved and skip subreddits it finished.
    partial = RAW / "reddit.partial.jsonl"
    out = read_jsonl(partial) if partial.exists() else []
    seen = {r["id"] for r in out}  # hashed ids, see item_id()
    # A subreddit appears in the partial file only after it finished (checkpoint runs per subreddit).
    finished = {r["context"].split(" |")[0][2:] for r in out}
    pause = cfg["seconds_between_requests"]
    for sub in cfg["subreddits"]:
        if sub in finished:
            log(f"  reddit r/{sub}: already collected, skipping")
            continue
        for q in cfg["queries"]:
            try:
                posts = _pullpush("submission", {"q": q, "subreddit": sub, "size": cfg["posts_per_query"]})
            except Exception as e:
                log(f"  reddit r/{sub} '{q}': skipped ({e})")
                continue
            posts.sort(key=lambda p: p.get("num_comments", 0), reverse=True)
            for rank, p in enumerate(posts):
                if item_id("reddit", p["id"]) in seen:
                    continue
                seen.add(item_id("reddit", p["id"]))
                body = p.get("selftext", "")
                out.append(_item(
                    "reddit", "forum_post", p["id"], "" if body in ("[deleted]", "[removed]") else body,
                    title=p.get("title", ""), date=_utc(p.get("created_utc")), author=p.get("author"),
                    city=CITY_SUBS.get(sub.lower(), ""),
                    url="https://www.reddit.com" + p.get("permalink", ""), context=f"r/{sub} | search: {q}",
                ))
                if rank < cfg["comments_for_top_posts"] and p.get("num_comments", 0) > 0:
                    try:
                        for c in _pullpush("comment", {"link_id": p["id"], "size": 200}):
                            body = c.get("body", "")
                            if body and body not in ("[deleted]", "[removed]") and item_id("reddit", c["id"]) not in seen:
                                seen.add(item_id("reddit", c["id"]))
                                out.append(_item(
                                    "reddit", "forum_comment", c["id"], body, date=_utc(c.get("created_utc")),
                                    author=c.get("author"), city=CITY_SUBS.get(sub.lower(), ""),
                                    url="https://www.reddit.com" + (c.get("permalink") or p.get("permalink", "")),
                                    context=f"r/{sub} | reply to: {p.get('title', '')[:140]}",
                                ))
                    except Exception as e:
                        log(f"  reddit comments {p['id']}: skipped ({e})")
                    time.sleep(pause)
            time.sleep(pause)
        log(f"  reddit r/{sub}: running total {len(out)}")
        if checkpoint:
            checkpoint(out)  # partial save after every subreddit, so a crash never loses hours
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
