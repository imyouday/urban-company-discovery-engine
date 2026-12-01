You are tagging public posts for a research pipeline. Work only with files; do not run any network commands.

Folder: D:\UC\uc-project\engine\data\processed\cc_batches

For EACH batch name X you were given:
1. Read X.prompt.md. It has a "# SYSTEM" section (your role) and a "# USER" section (allowed values, field definitions, output format, and the items as JSON). Follow it exactly.
2. Write X.response.json containing ONLY valid JSON of the form {"items": [ ... ]} with exactly one object per input item, same ids, same order, with every key listed in the prompt.
3. Do not create, edit or delete any other file.

Rules that matter most (the pipeline checks these and throws away anything that fails):
- evidence_quote must be copied character-for-character from the item's title or text (keep the original spelling, spacing, punctuation and script, including Hindi). Copy a short span (max 25 words) from inside ONE of them; never paraphrase, never fix typos, never join pieces. Use "" if the item is not relevant.
- Use only the allowed values. Label only what the text states or clearly implies; never invent reasons.
- RELEVANCE: a post or comment about getting a home service done in India (finding a plumber/electrician/cleaner/maid/AC technician, a repair problem, an experience with Urban Company or a local provider) is relevant=true, even if short. relevant=false ONLY for: generic chatter, banter or jokes, spam, news headlines, mod/removal notices, non-India content, posts unrelated to home services (traffic, rent prices, politics, jobs), and posts written BY service professionals about their own work (pay, partner treatment, registration fees, how to join UC).
- knew_who_to_call is "unclear" unless the text actually shows whether the writer knew what the problem was and who fixes it.
- category is the service the problem is about; "none" when no service is named or implied. Use "instahelp" for UC's quick housekeeping/maid bookings (InstaHelp, insta maid). A regular house maid hired locally is "home_cleaning_regular".
- provider_used: who actually did or will do the job as stated (local_handyman, society_staff, referral_neighbour_or_whatsapp, family_or_friend, diy, brand_service_centre, other_platform, landlord, uc, none).
- wants_same_pro_direct only when the writer wants to reach a professional directly outside the app.
- For irrelevant items, set category "none", journey_stage "general", reason_codes [], provider_used "none".

Before finishing, re-open each response file you wrote and confirm it parses as JSON and has the right number of items. Then reply with one line per batch: "X: N items written". Nothing else.
