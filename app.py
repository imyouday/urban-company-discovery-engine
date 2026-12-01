"""Discovery dashboard (draft). Run: streamlit run app_draft.py"""
from __future__ import annotations

import html
import re

import pandas as pd
import streamlit as st

from src.analysis import LEFT, add_weights, bias_panel, load_tagged, score_opportunities, segment_table, \
    tag_opportunities
from src.common import TAGGED, load_config, read_runlog
from src.evaluate import BLIND as GOLDEN_FILE, CORRECTIONS, score_golden
from src.themes import load_company_claims, load_themes

st.set_page_config(page_title="Repeat booking discovery", layout="wide", initial_sidebar_state="collapsed")

INK, ACCENT, MUTED, LINE, SOFT = "#0F0F0F", "#6E42E5", "#6B6B6B", "#E8E8E8", "#F6F6F6"
st.markdown(f"""
<style>
html, body, [class*="css"] {{font-family: Inter, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;}}
.block-container {{padding-top: 1.6rem; max-width: 1100px;}}
h1, h2, h3 {{color:{INK}; letter-spacing:-.01em;}}
.eyebrow {{font-size:.75rem; font-weight:600; letter-spacing:.08em; text-transform:uppercase; color:{ACCENT};}}
.hero h1 {{font-size:2.1rem; margin:.2rem 0 .4rem; line-height:1.2;}}
.hero p {{color:{MUTED}; font-size:1rem; max-width:760px;}}
.card {{background:#fff; border:1px solid {LINE}; border-radius:14px; padding:18px 20px; height:100%;}}
.card .k {{font-size:.75rem; font-weight:600; color:{MUTED}; text-transform:uppercase; letter-spacing:.06em;}}
.card .v {{font-size:1.15rem; font-weight:700; color:{INK}; margin:.45rem 0 .35rem; line-height:1.3;}}
.card .d {{font-size:.92rem; color:#3d3d3d; line-height:1.45;}}
.big {{font-size:1.2rem; font-weight:600; color:{INK}; line-height:1.45; margin:.2rem 0 1rem;}}
.big b {{color:{ACCENT};}}
.n {{font-size:.85rem; color:{MUTED}; margin:-.6rem 0 1rem;}}
.rk {{display:grid; grid-template-columns: minmax(180px, 34%) 1fr 120px; gap:14px; align-items:center;
      padding:7px 0; border-bottom:1px solid #f1f1f1; font-size:.95rem;}}
.rk .l {{color:{INK};}} .rk .v {{color:{MUTED}; font-size:.88rem; text-align:right; white-space:nowrap;}}
.rk .b {{background:{SOFT}; border-radius:6px; height:12px; overflow:hidden;}}
.rk .b span {{display:block; height:12px; border-radius:6px;}}
.pair .b {{height:8px; margin:2px 0;}} .pair .b span {{height:8px;}}
.legend {{font-size:.85rem; color:{MUTED}; margin-bottom:.4rem;}}
.dot {{display:inline-block; width:10px; height:10px; border-radius:3px; margin:0 6px 0 12px; vertical-align:middle;}}
.quote {{background:{SOFT}; border-radius:12px; padding:14px 16px; font-size:.95rem; color:{INK}; height:100%;
         line-height:1.45;}}
.quote small {{display:block; color:{MUTED}; margin-top:8px; font-size:.8rem;}}
.quote a {{color:{ACCENT}; text-decoration:none;}}
.note {{border-left:3px solid {ACCENT}; background:#F4F0FE; border-radius:8px; padding:12px 16px; font-size:.93rem;
        color:#2b2b2b; line-height:1.5;}}
.tag {{display:inline-block; font-size:.75rem; font-weight:600; padding:2px 8px; border-radius:20px; margin-right:6px;}}
.yes {{background:#EAF7EF; color:#1B7F3B;}} .part {{background:#FFF4E0; color:#8A5A00;}}
.no {{background:#F1F1F1; color:#6B6B6B;}}
.step {{display:grid; grid-template-columns: 44px 1.3fr 1fr; gap:16px; padding:16px 0; border-bottom:1px solid {LINE};}}
.step .num {{width:36px; height:36px; border-radius:50%; background:{INK}; color:#fff; display:flex;
             align-items:center; justify-content:center; font-weight:700;}}
.step h4 {{margin:0 0 4px; font-size:1.02rem;}} .step p {{margin:0; font-size:.92rem; color:#3d3d3d; line-height:1.5;}}
.step .h {{font-size:.75rem; font-weight:600; color:{MUTED}; text-transform:uppercase; letter-spacing:.05em;
          margin-bottom:4px;}}
[data-testid="stHeaderActionElements"], h1 a, h2 a, h3 a, h4 a {{display:none !important;}}
.foot {{color:{MUTED}; font-size:.8rem; margin-top:2.5rem; padding-top:1rem; border-top:1px solid {LINE};}}
</style>""", unsafe_allow_html=True)

# ------------------------------------------------------------------ plain labels
LABEL = {
    "playstore": "Play Store", "appstore": "App Store", "reddit": "Reddit", "youtube": "YouTube",
    "routine_care": "Routine care", "planned_maintenance": "Planned maintenance",
    "reactive_repairs": "Reactive repairs", "one_off": "One-off projects",
    "uc": "Urban Company", "diy": "Did it themselves", "other_platform": "Another app",
    "local_handyman": "Local handyman", "brand_service_centre": "Brand service centre", "landlord": "Landlord",
    "society_staff": "Society staff", "referral_neighbour_or_whatsapp": "Neighbour or WhatsApp referral",
    "family_or_friend": "Family or friend",
    "app_or_support_issue": "App or support problem", "good_experience": "Good experience",
    "price_perception": "Price felt high", "pro_no_show_or_delay": "Professional late or no-show",
    "quality_issue": "Quality of the work", "slot_unavailable": "No slot available", "trust_safety": "Trust or safety",
    "small_job_mismatch": "Too much for a small job", "prefers_known_person": "Prefers someone they know",
    "need_not_recurring": "No reason to book again", "didnt_think_of_uc": "Didn't think of UC",
    "landlord_handles": "Landlord handles it", "wants_same_pro_direct": "Wants the same pro directly",
    "symptom": "Described what's wrong", "service": "Named the service needed", "both": "Both",
    "yes": "Knew who to call", "no": "Didn't know who to call",
}
SHORT = {"post_service_void": "After-job follow-through", "diagnosis_gap": "Unsure who fixes it",
         "informal_default": "Informal network comes first", "not_recalled": "UC not remembered next time",
         "small_job_mismatch": "UC feels too much for small jobs", "no_trigger": "No reason to come back",
         "landlord_absorbs": "Landlord handles repairs", "price": "Price", "service_quality": "Service quality"}
AREAS = {a["id"]: a for a in load_config()["opportunity_areas"]}
NEEDS = ["routine_care", "planned_maintenance", "reactive_repairs", "one_off"]
EXPECT_RULES = [
    ("Money back when a job fails", r"refund|money back|reimburs|compensat|charge|bill|invoice"),
    ("Warranty honoured", r"warrant|guarantee|amc"),
    ("Product installed, repaired or replaced", r"replac|install|purifier|filter|product|device"),
    ("Job finished properly, or redone", r"revisit|re-visit|redo|re-do|come back|fix|repair|rectif|complete|finish|"
                                         r"working|recur|last|resolution|clean|deliver|done"),
    ("Someone to reach who keeps them updated", r"support|customer care|customer service|complain|respon|reach|"
                                                 r"contact|human|call back|executive|help|update|track|inform"),
]


def lab(x) -> str:
    return LABEL.get(x, str(x).replace("_", " ").capitalize())


def esc(x) -> str:
    return html.escape(str(x))


def expectation_kind(text: str) -> str:
    for name, pat in EXPECT_RULES:
        if re.search(pat, str(text), re.I):
            return name
    return "Something else"


# ------------------------------------------------------------------ building blocks
def ranked(s: pd.Series, total: int | None = None, color: str = INK, top: int = 8, pct: bool = False,
           unit: str = "posts"):
    """Readable ranked list: label, bar, count."""
    s = s[s > 0].sort_values(ascending=False).head(top)
    if s.empty:
        st.caption("Not enough posts for this view.")
        return
    tot, mx = total or int(s.sum()), s.max()
    val = (lambda v: f"{v:.0f}%") if pct else (lambda v: f"{int(v)} {unit if int(v) != 1 else unit[:-1]}")
    st.markdown("".join(
        f"<div class='rk'><div class='l'>{esc(lab(k))}</div><div class='b'><span style='width:{100 * v / mx:.0f}%;"
        f"background:{color}'></span></div><div class='v'>{val(v)}</div></div>" for k, v in s.items()),
        unsafe_allow_html=True)


def paired(a: pd.Series, b: pd.Series, la: str, lb: str, na: int, nb: int):
    """Two groups per reason (people counts), sorted by how much more the first group says it (by share)."""
    idx = (a / max(1, na) - b / max(1, nb)).sort_values(ascending=False).index
    mx = max(a.max(), b.max(), 1)
    st.markdown(f"<div class='legend'><span class='dot' style='background:{INK};margin-left:0'></span>{la} "
                f"({na} people)<span class='dot' style='background:{ACCENT}'></span>{lb} ({nb} people)</div>",
                unsafe_allow_html=True)
    st.markdown("".join(
        f"<div class='rk pair'><div class='l'>{esc(lab(k))}</div><div>"
        f"<div class='b'><span style='width:{100 * a[k] / mx:.0f}%;background:{INK}'></span></div>"
        f"<div class='b'><span style='width:{100 * b[k] / mx:.0f}%;background:{ACCENT}'></span></div></div>"
        f"<div class='v'>{int(a[k])} vs {int(b[k])}</div></div>" for k in idx), unsafe_allow_html=True)


def quotes(frame: pd.DataFrame, n: int = 3):
    ql = frame["evidence_quote"].astype(str).str.len()
    q = frame[ql.between(40, 220)] if ql.between(40, 220).sum() >= n else frame[ql > 12]
    q = q.sort_values("confidence", ascending=False).drop_duplicates("evidence_quote").head(n)
    if q.empty:
        return
    st.markdown("<div class='eyebrow' style='margin:1.2rem 0 .5rem'>In their words</div>", unsafe_allow_html=True)
    for c, (_, r) in zip(st.columns(len(q)), q.iterrows()):
        where = lab(r["source"]) + (f" · {r['city']}" if r.get("city") else "")
        c.markdown(f"<div class='quote'>“{esc(r['evidence_quote'])}”<small>{esc(where)} · "
                   f"<a href='{esc(r['url'])}' target='_blank'>source</a></small></div>", unsafe_allow_html=True)




def opp_signals(o: pd.DataFrame, frame: pd.DataFrame) -> pd.DataFrame:
    """Plain-language signals per opportunity area instead of a score."""
    out = []
    for _, r in o.iterrows():
        m = frame[frame[f"opp_{r['id']}"]]
        said = m[m["repeat_signal"].ne("none") | m["journey_stage"].eq("next_need")]
        gone = said["repeat_signal"].isin(LEFT) | (said["journey_stage"].eq("next_need")
                                                    & ~said["provider_used"].isin(["uc", "none"]))
        share = gone.sum() / len(said) if len(said) else 0
        link = ("Too few to tell" if len(said) < 5 else "Strong" if share >= .65 else "Moderate" if share >= .4
                else "Weak")
        out.append({**r, "posts": len(m), "said": len(said), "gone": int(gone.sum()), "link": link,
                    "can": {1.0: "Yes", 0.5: "Partly", 0.0: "No"}[r["influence"]]})
    return pd.DataFrame(out)

def card(col, k, v, d):
    col.markdown(f"<div class='card'><div class='k'>{k}</div><div class='v'>{v}</div><div class='d'>{d}</div></div>",
                 unsafe_allow_html=True)


def headline(text: str, n: int, what: str):
    st.markdown(f"<div class='big'>{text}</div><div class='n'>Based on {n:,} posts {what}.</div>",
                unsafe_allow_html=True)


# ------------------------------------------------------------------ data + filters
@st.cache_data(show_spinner=False)
def data(version: int):  # version = data file size, so new data always reloads after a deploy
    return tag_opportunities(add_weights(load_tagged()))


df_all = data(TAGGED.stat().st_size)
with st.sidebar:
    st.markdown("**Filters**")
    src_opts = sorted(df_all["source"].unique())
    sources = st.multiselect("Source", src_opts, default=src_opts, format_func=lab)
    segs = st.multiselect("Type of need", NEEDS, format_func=lab,
                          help="Routine care: regular cleaning, salon. Planned maintenance: AC service, deep "
                               "cleaning, pest control, purifier. Reactive repairs: plumbing, electrical, AC and "
                               "appliance repair, carpentry, waterproofing. One-off: painting, installation.")
    no_complaints = st.toggle("Leave out complaints", help="See what people say when nothing went wrong")
df = df_all[df_all["source"].isin(sources)]
if segs:
    df = df[df["need_segment"].isin(segs)]
if no_complaints:
    df = df[df["valence"].ne("negative")]
rel = df[df["relevant"]]
rel_all = df_all[df_all["relevant"]]
themes = load_themes().get("themes", [])
pats = [t for t in themes if t.get("pattern", len(t["sources"]) >= 2)]
opp = score_opportunities(df)
LEAVE = rel["repeat_signal"].isin(LEFT)
BACK = rel["repeat_signal"].isin(["returned_to_uc", "intends_to_return"])
n_left, n_back = int(LEAVE.sum()), int(BACK.sum())


def reasons(mask) -> pd.Series:
    r = rel[mask].explode("reason_codes")["reason_codes"].dropna()
    return r[r.ne("other")].value_counts()


bias = bias_panel(df_all)

st.markdown("<div class='hero'><div class='eyebrow'>Consumer growth · discovery</div>"
            "<h1>Why do customers book again, or not?</h1>"
            "<p>What public conversations say about the goal: more customers completing another booking within 90 "
            "days of a completed core-category booking. Filters are in the sidebar (top left).</p></div>",
            unsafe_allow_html=True)
VIEWS = ["Summary", "The 8 questions", "Opportunities", "Bias", "Method", "Quality"]
qp = st.query_params  # ?view=Quality&q=6 opens a section directly (shareable links)
_v = qp.get("view", VIEWS[0]).replace("+", " ")
view = st.segmented_control("Section", VIEWS, default=_v if _v in VIEWS else VIEWS[0],
                            label_visibility="collapsed") or VIEWS[0]
if qp.get("clean"):  # screenshot mode: no toolbar
    st.markdown("<style>header, [data-testid='stToolbar'], [data-testid='stDecoration'] {display:none !important;}"
                ".block-container {padding-top:1.2rem !important;}</style>", unsafe_allow_html=True)
st.write("")

# ================================================================== SUMMARY
if view == "Summary":
    addr = opp[opp["influence"] > 0].sort_values("score", ascending=False)
    lv, bk = reasons(LEAVE) / max(1, n_left) * 100, reasons(BACK) / max(1, n_back) * 100
    both = pd.concat([lv.rename("l"), bk.rename("b")], axis=1).fillna(0)
    gap = (both["l"] - both["b"]).sort_values(ascending=False)
    c1, c2 = st.columns(2, gap="medium")
    if not addr.empty:
        t = addr.iloc[0]
        card(c1, "Biggest opportunity a product can move", SHORT.get(t["id"], t["area"]),
             f"In {t['reach_all_%']}% of posts. Of those that mention booking again, "
             f"{int(round(t['return_link'] * 100))}% did not.")
    if len(gap):
        g = gap.index[0]
        nl, nb = round(both.loc[g, 'l'] * n_left / 100), round(both.loc[g, 'b'] * n_back / 100)
        card(c2, "What leavers mention far more", lab(g),
             f"Named by {nl} of {n_left} people who didn't come back, and {nb} of {n_back} who did.")
    st.write("")
    c3, c4 = st.columns(2, gap="medium")
    if pats:
        card(c3, "Most repeated unmet need", pats[0]["name"],
             f"{pats[0]['size']} mentions, seen in {len(pats[0]['sources'])} different sources.")
    alt_p = bias["need_moments_without_uc_providers"].drop(labels=["none"], errors="ignore")
    card(c4, "Needs that never reach UC", f"{bias['need_moments_without_uc']} of {bias['need_moments']}",
         "posts where someone needed a home service never mention UC" +
         (f". Where they say, most {lab(alt_p.index[0]).lower()}." if len(alt_p) and alt_p.index[0] == "diy"
          else "."))
    st.markdown("### Opportunities a customer-side product can move")
    st.markdown("<div class='n' style='margin-top:-.4rem'>In priority order. Why each is ranked where it is: "
                "see Opportunities.</div>", unsafe_allow_html=True)
    sig = opp_signals(addr[addr["items"] > 0], rel)
    st.markdown("".join(
        f"<div class='rk' style='grid-template-columns:40px 1fr 160px 200px'><div class='v' style='text-align:left;"
        f"font-weight:700;color:{INK}'>#{i}</div><div class='l'>{esc(SHORT.get(r['id'], r['area']))}</div>"
        f"<div class='v'>{r['posts']} post{'s' if r['posts'] != 1 else ''}</div><div class='v'>{r['link'] if r['link'] == 'Too few to tell' else r['link'] + ' link to not returning'}</div></div>"
        for i, (_, r) in enumerate(sig.iterrows(), 1)), unsafe_allow_html=True)
    ex = opp[opp["influence"] == 0].sort_values("reach_all_%", ascending=False).head(2)
    st.write("")
    st.markdown("<div class='note'><b>Big, but outside the brief.</b> " + " and ".join(
        f"{SHORT.get(r['id'])} ({r['reach_all_%']}% of posts)" for _, r in ex.iterrows()) +
        " are the most common complaints. Pricing and how professionals are managed are off-limits, so they are "
        "shown but not ranked.</div>", unsafe_allow_html=True)

# ================================================================== THE 8 QUESTIONS
elif view == "The 8 questions":
    QS = ["1. After the job", "2. Deciding it's needed", "3. Who they turn to", "4. Why or why not",
          "5. Outside the app", "6. Returners vs leavers", "7. By segment", "8. Unmet needs"]
    _q = qp.get("q", "1")
    _qd = QS[int(_q) - 1] if _q.isdigit() and 1 <= int(_q) <= len(QS) else QS[0]
    qv = st.pills("Question", QS, default=_qd, label_visibility="collapsed") or QS[0]
    st.write("")

    if qv == QS[0]:
        st.markdown("## What do customers expect once a booking is complete?")
        post = rel[rel["journey_stage"].eq("post_service") & rel["post_service_expectation"].fillna("").astype(bool)]
        kinds = post["post_service_expectation"].map(expectation_kind)
        vc = kinds.value_counts()
        if len(vc):
            headline(f"The most common expectation: <b>{vc.index[0].lower()}</b>.", len(post),
                     "that say what the writer expected after the job")
            ranked(vc, len(post), ACCENT)
            pick = st.selectbox("Read what people said about", vc.index.tolist())
            quotes(post[kinds.eq(pick)])

    elif qv == QS[1]:
        st.markdown("## How do they decide a home service is needed, and when?")
        trig = rel[rel["journey_stage"].eq("need_trigger")]
        k = trig[trig["source"].isin(["reddit", "youtube"])]["knew_who_to_call"].value_counts()
        said = int(k.get("yes", 0) + k.get("no", 0))
        fr = trig["problem_framing"].value_counts().drop(labels=["none"], errors="ignore")
        headline(f"People notice a <b>symptom</b> first: {int(fr.get('symptom', 0))} of {int(fr.sum())} describe "
                 f"what's wrong rather than the service they need. Of {said} who say, {int(k.get('no', 0))} didn't "
                 f"know who fixes it.", len(trig), "written when someone noticed a problem")
        a, b = st.columns(2, gap="large")
        with a:
            st.markdown("**How they describe it**")
            ranked(fr)
        with b:
            st.markdown("**Did they know who fixes it?**")
            ranked(k.drop(labels=["unclear"], errors="ignore"))
        quotes(trig)

    elif qv == QS[2]:
        st.markdown("## Who or what do they turn to for the same or a different service?")
        nxt = rel[rel["journey_stage"].isin(["next_need", "choosing_provider"]) & rel["provider_used"].ne("none")]
        vc = nxt["provider_used"].value_counts()
        other = vc.drop(labels=["uc"], errors="ignore")
        headline(f"Outside UC, the most common choice: <b>{lab(other.index[0]).lower()}</b>." if len(other)
                 else "Not enough posts.", len(nxt), "where someone chose who to use")
        ranked(vc)
        quotes(nxt[nxt["provider_used"].ne("uc")])

    elif qv == QS[3]:
        st.markdown("## Why they did or did not book again, in their own words")
        lv, bk = reasons(LEAVE), reasons(BACK)
        if len(lv) and len(bk):
            headline(f"People who left most often cite <b>{lab(lv.index[0]).lower()}</b>. People who came back most "
                     f"often cite <b>{lab(bk.index[0]).lower()}</b>.", n_left + n_back,
                     f"that say whether they booked again ({n_back} did, {n_left} didn't)")
        a, b = st.columns(2, gap="large")
        with a:
            st.markdown("**Didn't come back**")
            ranked(lv, n_left, INK, unit="people")
        with b:
            st.markdown("**Came back**")
            ranked(bk, n_back, ACCENT, unit="people")
        st.markdown("<div class='n' style='margin-top:.6rem'>A post can give more than one reason.</div>",
                    unsafe_allow_html=True)
        quotes(rel[LEAVE])

    elif qv == QS[4]:
        st.markdown("## What do they do outside the app?")
        out = rel[~rel["provider_used"].isin(["uc", "none"])]
        vc = out["provider_used"].value_counts()
        if len(vc):
            headline(f"The most common alternative: <b>{lab(vc.index[0]).lower()}</b>.", len(out),
                     "where someone other than UC did the job")
        ranked(vc)
        quotes(out)

    elif qv == QS[5]:
        st.markdown("## What separates customers who return from those who don't?")
        both = pd.concat([reasons(LEAVE).rename("l"), reasons(BACK).rename("b")], axis=1).fillna(0)
        both = both[(both["l"] >= 2) | (both["b"] >= 2)]
        gap = (both["l"] / max(1, n_left) - both["b"] / max(1, n_back)).sort_values(ascending=False)
        if len(gap):
            headline(f"<b>{lab(gap.index[0])}</b> is the clearest dividing line between the two groups.",
                     n_left + n_back, f"({n_left} who didn't come back, {n_back} who did)")
            paired(both["l"], both["b"], "Didn't come back", "Came back", n_left, n_back)
            st.markdown("<div class='n' style='margin-top:.6rem'>Number of people in each group naming the reason. "
                        "The groups are similar in size, so the numbers compare directly. Reasons at the top are said "
                        "much more by people who left; a reason both groups mention equally doesn't explain who comes "
                        "back.</div>", unsafe_allow_html=True)

    elif qv == QS[6]:
        st.markdown("## How do patterns differ by service, city, household and how they found UC?")
        seg = segment_table(df_all[~df_all["category"].isin(["instahelp", "other"])], "need_segment")
        st.markdown("<div class='big'>Each type of need has a different top problem a product could address.</div>",
                    unsafe_allow_html=True)
        addr_ids = [k for k, v in AREAS.items() if v["influence"] > 0]
        needs = [n for n in NEEDS if n in seg.index]
        for i in range(0, len(needs), 2):
            cols = st.columns(2, gap="medium")
            for col, need in zip(cols, needs[i:i + 2]):
                row = seg.loc[need]
                tops = row[[c for c in addr_ids if c in row.index]].sort_values(ascending=False).head(3)
                items = "".join(f"<div class='rk' style='grid-template-columns:1fr 80px'><div class='l'>"
                                f"{esc(SHORT[k])}</div><div class='v'>{round(v * row['n'] / 100):.0f} "
                                f"post{'s' if round(v * row['n'] / 100) != 1 else ''}</div>"
                                f"</div>" for k, v in tops.items())
                col.markdown(f"<div class='card'><div class='k'>{lab(need)} · {int(row['n'])} posts</div>"
                             f"{items}</div>", unsafe_allow_html=True)
            st.write("")
        st.markdown("<div class='n'>Posts in that type of need showing each problem. InstaHelp is left out "
                    "(not part of the metric).</div>", unsafe_allow_html=True)
        st.markdown("### By city: who people turn to")
        rd = rel_all[rel_all["source"].eq("reddit")].copy()
        rd["sub"] = rd["context"].str.split(" \|").str[0].str[2:].str.capitalize()
        named = rd[rd["provider_used"].ne("none")]
        g = named.groupby("sub")["provider_used"]
        tab = pd.DataFrame({"n": g.size(), "hm": g.apply(lambda s: (s == "local_handyman").sum()),
                            "diy": g.apply(lambda s: (s == "diy").sum()), "uc": g.apply(lambda s: (s == "uc").sum())})
        tab = tab[tab["n"] >= 15].assign(share=lambda x: x["hm"] / x["n"]).sort_values("share", ascending=False)
        st.markdown(f"<div class='n' style='margin-top:-.4rem'>Reddit city communities, posts that name who did the "
                    f"job. Bar = local handyman.</div>", unsafe_allow_html=True)
        mx = tab["share"].max() if len(tab) else 1
        st.markdown("".join(
            f"<div class='rk' style='grid-template-columns:120px 1fr 330px'><div class='l'>{esc(c)}</div>"
            f"<div class='b'><span style='width:{100 * r['share'] / mx:.0f}%;background:{INK}'></span></div>"
            f"<div class='v'>handyman {int(r['hm'])} · did it themselves {int(r['diy'])} · UC {int(r['uc'])} "
            f"<span style='color:#aaa'>of {int(r['n'])}</span></div></div>" for c, r in tab.iterrows()),
            unsafe_allow_html=True)
        st.write("")
        st.markdown(
            f"<div class='note'><b>Household and how they found UC.</b> Public posts rarely say these: household type "
            f"in {int(rel_all['household_cue'].ne('unknown').sum())} of {len(rel_all):,} posts, how they found UC in "
            f"{int(rel_all['acquisition_cue'].ne('unknown').sum())}. Too few to compare fairly, so these cuts come "
            f"from the survey and interviews.</div>", unsafe_allow_html=True)

    elif qv == QS[7]:
        st.markdown("## What unmet needs come up again and again?")
        headline(f"<b>{len(pats)}</b> needs repeat across at least two independent sources.",
                 sum(t["size"] for t in pats), "stating a need nobody met")
        ranked(pd.Series({t["name"]: t["size"] for t in pats}), color=ACCENT)
        st.write("")
        for t in pats:
            with st.expander(t["name"]):
                st.write(t["description"])
                st.caption("Seen in: " + ", ".join(lab(s) for s in t["sources"]))
                for qq in t["quotes"][:3]:
                    st.markdown(f"<div class='quote' style='margin-bottom:8px'>“{esc(qq)}”</div>",
                                unsafe_allow_html=True)

# ================================================================== OPPORTUNITIES
elif view == "Opportunities":
    st.markdown("## Opportunity areas")
    st.markdown("<div class='n' style='margin-top:-.4rem'>Each area is a reason someone might not book again. "
                "They are ranked on three plain questions: how often it comes up, how strongly it's linked to people "
                "not coming back, and whether a product on the customer's side could change it.</div>",
                unsafe_allow_html=True)
    o = opp[opp["items"] > 0].assign(movable=lambda x: x["influence"] > 0)
    sig = opp_signals(o.sort_values(["movable", "score", "items"], ascending=[False, False, False]), rel)
    rank = 0
    for _, r in sig.iterrows():
        movable = r["influence"] > 0
        rank += movable
        cls = {"Yes": "yes", "Partly": "part", "No": "no"}[r["can"]]
        with st.container(border=True):
            st.markdown(
                f"<div style='display:flex;justify-content:space-between;align-items:baseline'>"
                f"<div style='font-size:1.1rem;font-weight:700'>{('#' + str(rank) + '  ') if movable else ''}"
                f"{esc(SHORT.get(r['id'], r['area']))}</div>"
                f"<span class='tag no'>Affects: {esc(r['step'])}</span></div>"
                f"<div style='color:{MUTED};font-size:.9rem;margin:.2rem 0 .8rem'>{esc(r['area'])}</div>",
                unsafe_allow_html=True)
            c1, c2, c3 = st.columns(3)
            c1.markdown(f"<div class='k' style='font-size:.75rem;color:{MUTED};font-weight:600'>HOW OFTEN</div>"
                        f"<div style='font-size:1.05rem;font-weight:600'>{r['posts']} post{'s' if r['posts'] != 1 else ''}</div>"
                        f"<div style='font-size:.85rem;color:{MUTED}'>from {int(r['sources'])} of 4 sources</div>",
                        unsafe_allow_html=True)
            c2.markdown(f"<div class='k' style='font-size:.75rem;color:{MUTED};font-weight:600'>LINK TO NOT COMING "
                        f"BACK</div><div style='font-size:1.05rem;font-weight:600'>{r['link']}</div>"
                        f"<div style='font-size:.85rem;color:{MUTED}'>"
                        + (f"{r['gone']} of {r['said']} who say whether they booked again didn't"
                           if r['said'] >= 5 else ("none of these posts say whether they booked again" if r['said'] == 0
                                                   else f"only {r['said']} of these posts say whether they booked again"))
                        + "</div>", unsafe_allow_html=True)
            c3.markdown(f"<div class='k' style='font-size:.75rem;color:{MUTED};font-weight:600'>CAN A PRODUCT MOVE "
                        f"IT?</div><div><span class='tag {cls}' style='font-size:.9rem'>{r['can']}</span></div>"
                        f"<div style='font-size:.85rem;color:{MUTED}'>"
                        f"{esc(r['excluded']) if r['can'] == 'No' else 'from the customer side'}</div>",
                        unsafe_allow_html=True)
            with st.expander("What people said"):
                quotes(rel[rel[f"opp_{r['id']}"]])

elif view == "Bias":
    st.markdown("## Two biases, and what's done about them")
    a, b = st.columns(2, gap="large")
    with a:
        st.markdown("### Complaints are over-represented")
        st.markdown("Unhappy customers write more, so raw counts overstate problems.\n\n"
                    "- Play Store reviews are pulled evenly from 1 to 5 stars, then weighted back to the app's real "
                    "rating mix (86% five-star).\n- Every opportunity is also measured on non-complaint posts.\n"
                    "- Praise is kept: it shows why people come back.")
        vb = bias["valence_by_source"]
        st.markdown("**Complaints as a share of each source**")
        if "negative" in vb:
            ranked((vb["negative"] * 100).round(0), color=INK, pct=True)
    with b:
        st.markdown("### People who quietly leave leave no trace")
        st.markdown(f"Someone who simply stops booking never writes a review. So the data includes conversations "
                    f"where people need a home service and never mention UC: city subreddits and comments under "
                    f"home-repair videos. **{bias['need_moments_without_uc']} of {bias['need_moments']}** of these "
                    f"need moments never mention UC.")
        st.markdown("**Who they used instead**")
        ranked(bias["need_moments_without_uc_providers"].drop(labels=["none"], errors="ignore"))

# ================================================================== METHOD
elif view == "Method":
    st.markdown("## Method")
    st.markdown("<div class='n' style='margin-top:-.4rem'>How the evidence was gathered, read and checked. AI reads "
                "posts at scale; the questions, rules and checks are set by hand.</div>", unsafe_allow_html=True)
    coll = read_runlog().get("collect") or {}
    cities = sorted(df_all.loc[df_all["source"].eq("reddit"), "city"].replace("", pd.NA).dropna().unique())
    steps = [
        ("Gather public conversations",
         f"Play Store ({coll.get('playstore', 0):,}) and App Store ({coll.get('appstore', 0):,}) reviews; Reddit "
         f"city communities ({coll.get('reddit', 0):,} posts and replies from {', '.join(cities)}); YouTube "
         f"comments ({coll.get('youtube', 0):,}) on UC videos and on home-repair videos that never mention UC; UC's "
         f"public shareholder letters and earnings calls.",
         "Public sources only. No logged-in pages. Usernames never stored. Trustpilot and complaint forums skipped "
         "because their terms forbid automated collection."),
        ("Keep what's relevant",
         f"Duplicates and off-topic posts removed, leaving {len(df_all):,} posts, of which {len(rel_all):,} are "
         f"about getting a home service done.",
         "Excluded: professionals talking about their own jobs, spam, one-word reviews."),
        ("Read every post against fixed questions",
         "Each post is labelled with the service, the moment in the customer journey, who did the job, the reasons "
         "given for booking again or not, and a word-for-word quote.",
         "The label list was written before reading the data. Labels outside it are rejected. A quote is kept only if "
         "it appears exactly in the post."),
        ("Find needs nobody asked about",
         "Needs people state in their own words are grouped by similarity of meaning.",
         "A group counts as a pattern only if it shows up in at least 2 independent sources."),
        ("Turn it into opportunities",
         "Labels map to opportunity areas tied to the steps of the 90-day repeat metric, then scored and compared "
         "across types of need.",
         "Pricing and how professionals are managed are excluded, per the brief."),
        ("Check the quality",
         "Quotes checked against the original post, a hand-labelled sample, and a log of every mistake fixed.",
         "Details under Quality."),
    ]
    st.markdown("".join(
        f"<div class='step'><div class='num'>{i}</div><div><h4>{esc(h)}</h4><p>{esc(w)}</p></div>"
        f"<div><div class='h'>Rule</div><p>{esc(c)}</p></div></div>" for i, (h, w, c) in enumerate(steps, 1)),
        unsafe_allow_html=True)

    st.markdown("### Limits")
    st.markdown("- Public posts show what people say and how often, not the share of all UC customers who feel it. "
                "The survey and interviews size it.\n"
                "- City is compared on Reddit only (9 city communities). Household type and how people found UC are "
                "rarely stated, so they aren't compared.\n"
                "- App Store reviews aren't reweighted; only the Play Store rating mix is public.\n"
                "- Need groups overlap; read them as broad patterns, not sharp categories.")
    claims = load_company_claims()
    if claims:
        with st.expander("What UC's own filings say about repeat customers"):
            for c in claims[:10]:
                st.markdown(f"<div class='quote' style='margin-bottom:8px'>“{esc(c['quote'])}”"
                            f"<small>{esc(c['where'])}</small></div>", unsafe_allow_html=True)

# ================================================================== QUALITY
if view == "Quality":
    st.markdown("## How we know the results can be trusted")
    st.markdown("<div class='n' style='margin-top:-.4rem'>AI read the posts, so every step has a check a person "
                "can verify.</div>", unsafe_allow_html=True)
    q_ok = int(rel_all["quote_verified"].sum()) if "quote_verified" in rel_all else 0
    golden = pd.read_csv(GOLDEN_FILE) if GOLDEN_FILE.exists() else pd.DataFrame()
    hcols = [c for c in golden.columns if c.startswith("human_")]
    done = int(golden[hcols].notna().any(axis=1).sum()) if hcols else 0
    g = score_golden()
    c1, c2, c3 = st.columns(3, gap="medium")
    card(c1, "Check 1 · Quotes are real", f"{q_ok:,} of {len(rel_all):,}",
         "quotes appear word for word in the original post. A quote that didn't match was deleted automatically, "
         "so no quote on this site is made up.")
    card(c2, "Check 2 · Labels from a fixed list", "Set before reading",
         "Every label (service, journey moment, reason...) must come from a list written before looking at the "
         "data. Anything else is rejected.")
    n_lab = g["labelled"] if g else 0
    n_dis = len(g["disagreements"]) if g else 0
    card(c3, "Check 3 · Hand-labelled sample",
         f"{n_lab * len(g['per_field']) - n_dis} of {n_lab * len(g['per_field'])}" if g
         else f"{done} of {len(golden) or 20} labelled",
         (f"labels match. {n_lab} posts, 5 from each source, were labelled by hand without seeing the AI's answer, "
          "then compared question by question.") if g else
         "20 posts, 5 from each source, labelled by hand without seeing the AI's answer, then compared field by "
         "field. Result appears here once labelling is finished.")
    if g:
        st.markdown("### Hand labels vs AI, question by question")
        st.markdown(f"<div class='n' style='margin-top:-.4rem'>Out of {n_lab} posts, how many got the same answer. "
                    "Where they differ most is shown underneath, so you can judge whose reading is better.</div>",
                    unsafe_allow_html=True)
        names = {"relevant": "Is it about a home service?", "category": "Which service",
                 "need_segment": "Type of need", "journey_stage": "Moment in the journey",
                 "repeat_signal": "Did they say they'd book again", "provider_used": "Who did the job",
                 "problem_framing": "Describes the problem or names the service",
                 "knew_who_to_call": "Knew who to call", "reason_codes": "Reasons given (all must match)"}
        plain = {"True": "yes", "False": "no", "none": "not said", "uc": "Urban Company", "unclear": "can't tell",
                 "general": "general", "service_day": "the visit", "need_trigger": "noticing the problem",
                 "choosing_provider": "choosing who to call", "post_service": "after the job",
                 "service": "names the service", "symptom": "says what's wrong", "": "nothing"}
        dis = pd.DataFrame(g["disagreements"])
        if not dis.empty:
            dis[["you", "ai"]] = dis[["you", "ai"]].map(lambda v: plain.get(v, v.replace("_", " ")))
        rows = []
        for f in g["per_field"]:
            d = dis[dis["field"] == f] if not dis.empty else dis
            top = ""
            if len(d):
                (you, ai), k = d.groupby(["you", "ai"]).size().idxmax(), d.groupby(["you", "ai"]).size().max()
                if k > 1:
                    top = (f"Most common difference ({k} posts): hand said “{esc(you or 'nothing')}”, "
                           f"AI said “{esc(ai or 'nothing')}”")
            rows.append((names.get(f, f), n_lab - len(d), top))
        rows.sort(key=lambda r: -r[1])
        st.markdown("".join(
            f"<div class='rk' style='grid-template-columns:1fr 120px'><div class='l'>{esc(nm)}"
            + (f"<br><span style='color:{MUTED};font-size:.85rem'>{top}</span>" if top else "")
            + f"</div><div class='v'>{same} of {n_lab}</div></div>" for nm, same, top in rows),
            unsafe_allow_html=True)

    st.markdown("### Mistakes caught and fixed")
    st.markdown("<div class='n' style='margin-top:-.4rem'>What went wrong along the way, and what changed because of "
                "it.</div>", unsafe_allow_html=True)
    fixes = [
        ("Trial run, 50 posts read by hand",
         "Before reading all posts, a 50-post trial was checked by hand. Four fixes followed: posts by service "
         "professionals about their own jobs don't count; a missing category (wall seepage and waterproofing) was "
         "added; 'did they know who to call' is only judged on Reddit and YouTube, since app reviews never say; and a "
         "new reason was added for wanting the same professional directly, outside the app."),
        ("Happy reviews were being thrown away",
         "A spot check showed 103 of 194 five-star app reviews marked 'not relevant' because they were short praise. "
         "That would have made the data look even more negative. The rule was fixed and the reviews re-read: now "
         "180 count, 14 don't."),
        ("A counting error doubled one opportunity",
         "Posts with no stated expectation were counted as having one, which inflated 'after-job follow-through' "
         "from 133 to 263 posts. Fixed before ranking."),
        ("A career-video gap in YouTube",
         "Some searches pulled videos about becoming an electrician or plumber. Those comments were correctly "
         "excluded, but it means the non-UC YouTube data is thinner than its raw count."),
    ]
    st.markdown("".join(
        f"<div class='step' style='grid-template-columns:44px 1fr'><div class='num'>{i}</div><div><h4>{esc(h)}</h4>"
        f"<p>{esc(d)}</p></div></div>" for i, (h, d) in enumerate(fixes, 1)), unsafe_allow_html=True)
    if CORRECTIONS.exists():
        corr = pd.read_csv(CORRECTIONS)
        if not corr.empty:
            with st.expander(f"Individual labels corrected by hand ({len(corr)})"):
                st.markdown("".join(
                    f"<div class='rk' style='grid-template-columns:1fr'><div class='l'><b>{esc(r['ai_output'])} → "
                    f"{esc(r['your_correction'])}</b><br><span style='color:{MUTED};font-size:.88rem'>"
                    f"{esc(r['why'])}</span></div></div>" for _, r in corr.iterrows()), unsafe_allow_html=True)

st.markdown("<div class='foot'>Independent product discovery project built on public data. Not affiliated with or "
            "endorsed by Urban Company.</div>", unsafe_allow_html=True)
