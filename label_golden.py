"""Blind labelling page for the golden set. Run: .venv\\Scripts\\python -m streamlit run label_golden.py

Plain-language questions, one post at a time. It never reads the AI's tags (golden_ai_tags.json);
it only writes your answers into data/golden/golden_set_to_label.csv, using the engine's codes.
"""
import pandas as pd
import streamlit as st

from src.evaluate import BLIND
from src.tagging import NEED_SEGMENT

st.set_page_config(page_title="Golden set labelling", layout="centered")

# field -> (plain question, {code: plain answer})
Q = {
    "category": ("Which service is the post mainly about?", {
        "home_cleaning_regular": "Regular cleaning / house maid", "deep_cleaning": "Deep cleaning (full home, one-time)",
        "salon_spa": "Salon or spa at home", "ac_service": "AC servicing (routine clean)",
        "ac_repair": "AC repair (not cooling, leak, gas)", "pest_control": "Pest control",
        "water_purifier": "Water purifier / RO", "plumbing": "Plumbing", "electrical": "Electrical",
        "carpentry": "Carpentry", "appliance_repair": "Appliance repair (fridge, washing machine...)",
        "waterproofing": "Wall seepage / waterproofing", "painting": "Painting",
        "installation": "Installing something (TV, fan, geyser...)", "instahelp": "UC InstaHelp / insta maid",
        "other": "Some other home service", "none": "No service mentioned"}),
    "journey_stage": ("Which moment is the writer talking about?", {
        "need_trigger": "Noticing something needs fixing / doing", "choosing_provider": "Deciding who to call",
        "booking": "Booking in the app (slots, payment)", "service_day": "The visit itself",
        "post_service": "After the job (follow-up, warranty, fixes)", "next_need": "A later or repeat need",
        "general": "General / can't tell"}),
    "repeat_signal": ("Does the writer say whether they used / will use Urban Company again?", {
        "returned_to_uc": "Yes, they booked UC again", "intends_to_return": "They say they will book again",
        "did_not_return": "They stopped using UC", "intends_not_to_return": "They say they won't book again",
        "none": "Not said"}),
    "provider_used": ("Who actually did (or will do) the job?", {
        "uc": "Urban Company", "local_handyman": "A local handyman / shop", "society_staff": "Society / building staff",
        "landlord": "Landlord", "referral_neighbour_or_whatsapp": "Someone a neighbour or WhatsApp group suggested",
        "family_or_friend": "Family or friend", "diy": "Did it themselves", "brand_service_centre": "Brand service centre",
        "other_platform": "Another app / platform", "none": "Not said"}),
    "problem_framing": ("How does the writer describe the problem?", {
        "symptom": "Says what's wrong ('tap dripping', 'AC not cooling')",
        "service": "Names the trade or service ('need a plumber', 'booked AC service')",
        "both": "Both", "none": "Neither"}),
    "knew_who_to_call": ("Did the writer know what the problem was and who fixes it?", {
        "yes": "Yes, clearly", "no": "No, they're asking what it is or who to call", "unclear": "Can't tell from the post"}),
}
REASONS = {
    "price_perception": "Price felt high", "quality_issue": "Work quality was poor",
    "pro_no_show_or_delay": "Professional late / didn't show", "trust_safety": "Trust or safety worry",
    "small_job_mismatch": "UC felt too much for a small job", "slot_unavailable": "No slot available",
    "prefers_known_person": "Prefers someone they know", "local_is_faster": "Local person is faster",
    "didnt_think_of_uc": "Didn't think of UC", "need_not_recurring": "No reason to book again",
    "landlord_handles": "Landlord handles it", "wants_same_pro_direct": "Wants the same pro directly, outside the app",
    "good_experience": "Had a good experience", "app_or_support_issue": "App or customer support problem",
    "other": "Some other reason"}
IRRELEVANT_DEFAULTS = {"category": "none", "journey_stage": "general", "repeat_signal": "none",
                       "provider_used": "none", "problem_framing": "none", "knew_who_to_call": "unclear"}


def load():
    return pd.read_csv(BLIND, dtype=str).fillna("")


df = load()
n = len(df)
done = df["human_category"].str.strip().ne("")

if "i" not in st.session_state:
    st.session_state.i = int((~done).idxmax()) if (~done).any() else 0
i = st.session_state.i
row = df.iloc[i]

st.markdown("### Label 20 posts")
st.caption("Answer from what the post says, as you read it. There's no answer to match: the point is to see "
           "where your reading and the AI's differ. If you're unsure, pick the closest one and add a note.")
st.progress(int(done.sum()) / n, text=f"{int(done.sum())} of {n} done  ·  this is post {i + 1} ({row['source']})")
st.info(row["text"])

rel = st.radio("**1. Is this post about getting a home service done, or about Urban Company?**",
               ["Yes", "No (spam, off-topic, or a worker talking about their own job)"],
               index=1 if row["human_relevant"] == "false" else 0, key=f"rel{i}")
relevant = rel == "Yes"

with st.form(f"f{i}"):
    vals = {}
    if relevant:
        for k, (field, (question, opts)) in enumerate(Q.items(), 2):
            codes = list(opts)
            cur = row[f"human_{field}"]
            pick = st.radio(f"**{k}. {question}**", codes, format_func=opts.get,
                            index=codes.index(cur) if cur in codes else None, key=f"{field}{i}")
            vals[field] = pick
        cur_rc = [x for x in row["human_reason_codes"].split(";") if x in REASONS]
        rc = st.multiselect("**8. Reasons the writer gives (pick any, or leave empty)**", list(REASONS),
                            default=cur_rc, format_func=REASONS.get, key=f"rc{i}")
    else:
        rc = []
        st.write("Nothing else to answer for this one.")
    notes = st.text_input("Note (optional)", value=row["notes"], key=f"n{i}")
    saved = st.form_submit_button("Save and next →", type="primary")

if saved:
    if relevant and any(v is None for v in vals.values()):
        st.error("Answer every question. Use 'Not said' / 'Can't tell' where the post doesn't say.")
    else:
        vals = vals if relevant else IRRELEVANT_DEFAULTS
        df = load()
        df.loc[i, "human_relevant"] = "true" if relevant else "false"
        for c, v in vals.items():
            df.loc[i, f"human_{c}"] = v
        df.loc[i, "human_need_segment"] = NEED_SEGMENT.get(vals["category"], "none")
        df.loc[i, "human_reason_codes"] = ";".join(rc)
        df.loc[i, "notes"] = notes
        df.to_csv(BLIND, index=False)
        st.session_state.i = min(i + 1, n - 1)
        st.rerun()

c1, c2, _ = st.columns([1, 1, 3])
if c1.button("← Back", disabled=i == 0):
    st.session_state.i = i - 1
    st.rerun()
if c2.button("Skip →", disabled=i == n - 1):
    st.session_state.i = i + 1
    st.rerun()

if done.all():
    st.success("All 20 done. Go back to Claude and type: score it")
