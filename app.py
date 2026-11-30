"""Urban Company discovery engine: public dashboard.  Run: streamlit run app.py"""
from __future__ import annotations

import pandas as pd
import streamlit as st

from src.analysis import (add_weights, bias_panel, load_tagged, returners_vs_leavers, score_opportunities,
                          segment_table, tag_opportunities)
from src.common import get_secret, read_runlog
from src.evaluate import CORRECTIONS, score_golden, score_holdout
from src.themes import load_company_claims, load_themes

st.set_page_config(page_title="UC Discovery Engine", layout="wide")
st.title("Why customers do or don't book Urban Company again")
st.caption("AI discovery engine over the public app-store reviews collected for this study. "
           "Metric: share of customers who complete another booking within 90 days.")


@st.cache_data(show_spinner=False)
def data():
    df = load_tagged()
    if df.empty:
        return df
    return tag_opportunities(add_weights(df))


df_all = data()
if df_all.empty:
    st.warning("No tagged data yet. Run `python run_pipeline.py all` locally, commit data/processed/, and redeploy.")
    st.stop()

# ---------------------------------------------------------------- filters
with st.sidebar:
    st.header("Filter")
    sources = st.multiselect("Source", sorted(df_all["source"].unique()), default=sorted(df_all["source"].unique()))
    cats = st.multiselect("Service category", sorted(df_all["category"].unique()))
    cities = st.multiselect("City", sorted(c for c in df_all["city"].unique() if c))
    only_nonneg = st.toggle("Only non-negative posts", help="Hide complaints to see what people say when nothing went wrong")
df = df_all[df_all["source"].isin(sources)]
if cats:
    df = df[df["category"].isin(cats)]
if cities:
    df = df[df["city"].isin(cities)]
if only_nonneg:
    df = df[df["valence"].ne("negative")]
rel = df[df["relevant"]]


def quotes(frame: pd.DataFrame, n: int = 6):
    q = frame[frame["evidence_quote"].astype(str).str.len() > 0].sort_values("confidence", ascending=False).head(n)
    for _, r in q.iterrows():
        st.markdown(f"> {r['evidence_quote']}  \n<small>{r['source']} · {r['category']} · "
                    f"[link]({r['url']})</small>", unsafe_allow_html=True)
    if q.empty:
        st.caption("No verified quotes for this view.")


tabs = st.tabs(["Overview", "Opportunities", "Brief's questions", "Themes", "Quality", "Try it"])

# ---------------------------------------------------------------- overview
with tabs[0]:
    log = read_runlog()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Items collected", sum((log.get("collect") or {}).values()))
    c2.metric("Tagged by AI", len(df_all))
    c3.metric("Relevant", int(df_all["relevant"].sum()))
    c4.metric("Quotes verified verbatim", f"{(log.get('tagging') or {}).get('quotes_verified_pct', 0)}%")
    st.subheader("How it works")
    st.markdown(
        "1. **Collect** public data: Play Store (evenly per star), App Store, city subreddits, YouTube comments, "
        "pasted Trustpilot and complaint-forum posts, UC shareholder letters and earnings calls.\n"
        "2. **Prepare**: dedupe, drop one-word reviews, keyword relevance filter, usernames hashed.\n"
        f"3. **Tag** with {(log.get('tagging') or {}).get('model', 'the local model')} against a fixed taxonomy written before seeing data: journey stage, who did the job, "
        "symptom vs service framing, whether they knew who to call, reasons, repeat signal. Every quote is checked "
        "to be verbatim.\n"
        "4. **Themes**: stated needs are embedded and clustered; the AI only names clusters.\n"
        "5. **Score** opportunity areas against the metric breakdown: reach x link to not returning x product "
        "influence x confidence. Price and professional operations are scored 0 (outside the solution space).\n"
        "6. **Validate**: a 20-item golden set labelled by hand, blind; agreement per field shown under Quality.")
    st.subheader("Sources and volume")
    st.dataframe(pd.DataFrame([log.get("collect", {})]).T.rename(columns={0: "items"}), width="stretch")

    st.subheader("Bias checks")
    b = bias_panel(df_all)
    st.markdown("**Negativity bias.** Share of negative, neutral and positive posts per source. Play Store is "
                "reweighted to the app's public rating histogram; the Opportunities tab also scores on non-negative "
                "posts only.")
    st.dataframe(b["valence_by_source"], width="stretch")
    st.markdown(f"**Silent non-returners.** People who drift away leave no complaint. Proxies: "
                f"**{b['need_moments_without_uc']} of {b['need_moments']}** household need moments in public posts "
                f"never mention UC, and **{b['quiet_leavers']}** posts describe leaving UC without a negative tone.")
    if b["need_moments_without_uc"] == 0:
        st.caption("That zero is a property of the sample, not a finding: every post was collected from UC's own "
                   "app-store listing, so by construction none of them is a need moment that never touched UC. "
                   "Community posts and interviews are what fill this gap.")
    if b["need_moments_without_uc"]:
        st.caption("Who handled the need moments that never touched UC:")
        st.bar_chart(b["need_moments_without_uc_providers"])
    claims = load_company_claims()
    if claims:
        st.subheader("What Urban Company says (verbatim, from public documents)")
        st.dataframe(pd.DataFrame(claims), width="stretch", hide_index=True)

# ---------------------------------------------------------------- opportunities
with tabs[1]:
    st.subheader("Opportunity areas, ranked")
    st.caption("Score = reach (avg of all and non-negative posts) × share linked to not returning × product "
               "influence × confidence (source spread and model confidence).")
    opp = score_opportunities(df)
    st.bar_chart(opp.set_index("area")["score"])
    st.dataframe(opp.drop(columns=["id"]), width="stretch", hide_index=True)
    pick = st.selectbox("See the evidence for", opp["area"])
    pid = opp.loc[opp["area"].eq(pick), "id"].iloc[0]
    quotes(rel[rel[f"opp_{pid}"]], 8)

    st.subheader("How it differs by segment")
    seg = st.radio("Compare by", ["category", "city", "household_cue", "acquisition_cue", "source"], horizontal=True)
    st.dataframe(segment_table(df, seg), width="stretch")
    st.caption("Values are the % of relevant posts in that segment showing each area. Segments under 15 posts hidden.")

# ---------------------------------------------------------------- the brief's questions
with tabs[2]:
    def q(title):
        return st.expander(title)

    with q("What do customers expect once a booking is complete?"):
        post = rel[rel["journey_stage"].eq("after")]
        st.write(post["post_service_expectation"].dropna().value_counts().head(15))
        quotes(post)
    with q("How do they decide a home service is needed, and when?"):
        trig = rel[rel["journey_stage"].eq("need")]
        st.write("Symptom vs service framing:", trig["problem_framing"].value_counts())
        st.write("Did they know who to call?", trig["knew_who_to_call"].value_counts())
        quotes(trig)
    with q("Who or what do they turn to for the same or a different service?"):
        nxt = rel[rel["journey_stage"].eq("need") | rel["later_need"]]
        st.bar_chart(nxt["provider_used"].value_counts())
        quotes(nxt)
    with q("Why they did or did not book again, in their own words"):
        r = rel[rel["repeat_signal"].ne("none")]
        st.bar_chart(r.explode("reason_codes")["reason_codes"].value_counts())
        quotes(r, 8)
    with q("What they do outside the app (local providers, neighbours, family, WhatsApp)"):
        out = rel[~rel["provider_used"].isin(["uc", "none"])]
        st.bar_chart(out["provider_used"].value_counts())
        quotes(out)
    with q("What separates customers who return from those who don't"):
        st.dataframe(returners_vs_leavers(df), width="stretch")
        st.caption("% of each group's stated reasons.")
    with q("How patterns differ by category, city, household and how they found UC"):
        st.caption("See 'How it differs by segment' on the Opportunities tab.")
    with q("Unmet needs that come up again and again"):
        for t in load_themes().get("themes", [])[:5]:
            st.markdown(f"**{t['name']}** ({t['size']} mentions, {len(t['sources'])} sources): {t['description']}")

# ---------------------------------------------------------------- themes
with tabs[3]:
    th = load_themes()
    if not th.get("themes"):
        st.info("Run `python run_pipeline.py themes` to build themes.")
    else:
        st.caption(f"{th['k']} clusters from stated needs and expectations (silhouette {th['silhouette']:.2f}). "
                   "Clusters come from embeddings; the AI only names them.")
        for t in th["themes"]:
            with st.expander(f"{t['name']}  ·  {t['size']} mentions  ·  step: {t['step']}"):
                st.write(t["description"])
                st.write("Sources:", ", ".join(t["sources"]))
                st.write("Example phrases:", t["example_phrases"])
                for qq in t["quotes"]:
                    st.markdown(f"> {qq}")

# ---------------------------------------------------------------- quality
with tabs[4]:
    g = score_golden()
    if not g:
        st.info("Golden set not labelled yet (run `python run_pipeline.py golden`).")
    else:
        source = g.get("label_source", "hand labels")
        if source == "hand labels":
            st.metric("Agreement with hand labels", f"{g['overall_agreement_%']}%", help=f"{g['labelled']} items")
        else:
            st.warning(
                "These 20 items were labelled by the **AI assistant**, as recorded in the file's `labelled_by` "
                "column — not by hand. Replace the `human_` values with your own pass, clear `labelled_by`, and "
                "rerun `python run_pipeline.py evidence` to publish a hand-labelled number.")
            st.metric("Agreement with AI labels", f"{g['overall_agreement_%']}%",
                      help=f"{g['labelled']} items, label source: {source}")
        st.dataframe(pd.DataFrame(g["per_field"]).T, width="stretch")
        st.subheader("Where the tags disagreed with the reviewer")
        st.dataframe(pd.DataFrame(g["disagreements"]), width="stretch", hide_index=True)
    h = score_holdout()
    if h:
        st.subheader("Fresh sample, drawn after the fixes")
        st.metric("Agreement on the fresh 20", f"{h['overall_agreement_%']}%",
                  help=f"{h['labelled']} items, label source: {h['label_source']}")
        st.caption("These items are disjoint from the set above and were drawn after the deterministic rules were "
                   "written, so this is the number to quote for the current pipeline. The table above is the frozen "
                   "pre-fix baseline, kept so the change is visible.")
        st.dataframe(pd.DataFrame(h["per_field"]).T, width="stretch")
    if CORRECTIONS.exists():
        st.subheader("Where I rejected or corrected AI output")
        st.dataframe(pd.read_csv(CORRECTIONS), width="stretch", hide_index=True)

# ---------------------------------------------------------------- try it
with tabs[5]:
    from src.common import load_config
    from src.llm import key_name

    def live_status() -> tuple[bool, str]:
        """Whether the live tagger can run here: a key for a hosted provider, or a local Ollama server."""
        cfg = load_config()["llm"]
        provider = cfg.get("live_provider")
        key = key_name(provider)
        if key:
            if get_secret(key):
                return True, ""
            return False, f"The live tagger needs `{key}` in the app's secrets."
        if provider == "ollama":
            import requests as _rq

            try:
                _rq.get(f"{cfg['ollama_url']}/api/tags", timeout=2).raise_for_status()
                return True, ""
            except Exception:
                return False, ("The live tagger runs on a local Ollama model, so it only works on the machine "
                               "that built the engine. Everything else on this dashboard is precomputed and works "
                               "without it.")
        return False, "No live tagger is configured for this deployment."

    ready, why_not = live_status()
    st.write("Paste any review or post about a home service. The engine tags it exactly as it tagged the dataset.")
    if ready:
        text = st.text_area("Text", height=140,
                            placeholder="e.g. Bathroom wall has a damp patch. Is this a plumber or a mason job? "
                                        "Who do you call in Indiranagar?")
        if st.button("Tag it", disabled=not text.strip()):
            from src.tagging import tag_one

            with st.spinner("Tagging"):
                st.json(tag_one(text))
    else:
        st.info(why_not)
