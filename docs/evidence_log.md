# AI Evidence Log: Urban Company discovery engine

## 1. Sources and volume analysed

| Stage | Count |
| --- | --- |
| Collected: playstore | 2000 |
| Collected: appstore | 500 |
| Collected: reddit | 0 |
| Collected: youtube | 0 |
| Collected: manual | 0 |
| Collected: company_docs | 0 |
| after dedup | 2064 |
| after relevance filter | 2064 |
| Tagged by qwen2.5:3b | 2064 |
| Judged relevant by the model | 945 |
| Evidence quotes verified verbatim | 100.0% |

## 2. Golden set

20 items. Label source: **AI labels (not hand labels)**. Overall agreement: **54.0%**.

The labelling file records who filled it, in its `labelled_by` column: these are AI labels, so the number above compares the tagger with the assistant's reading of the same 20 items, not with human judgement, and the per-item rationale is in `notes`. Replace the `human_` values with your own pass, clear `labelled_by`, and rerun `evidence` to publish a hand-labelled number.

| Field | Agreement | Cohen's kappa |
| --- | --- | --- |
| relevant | 75.0% | 0.47 |
| category | 50.0% | 0.36 |
| journey_stage | 40.0% | 0.26 |
| repeat_signal | 95.0% | 0.0 |
| provider_used | 55.0% | 0.22 |
| problem_framing | 65.0% | 0.32 |
| knew_who_to_call | 0.0% | -0.01 |
| reason_codes | 52.1% | set overlap |

Where it failed:

- relevant: the reviewer said `True`, the tagger said `False`. "Delayed technicians Every time tensions are delayed..." AI said irrelevant; it is a UC service-delay review.
- relevant: the reviewer said `True`, the tagger said `False`. "Instahelp is overrated and flawed at many levels ,  Other services are good and convenient. Newly categorisation, gold and standard has   Made the price double ..." Whole post dropped by the InstaHelp keyword rule, though it carries non-InstaHelp evidence.
- relevant: the reviewer said `True`, the tagger said `False`. "Instant help I've noticed a steady drop in service quality lately. Even after booking well ahead of time, the booking is frequently left unfulfilled, with no pr..." Title 'Instant help' triggered the InstaHelp rule; body is about UC bookings.
- relevant: the reviewer said `True`, the tagger said `False`. "The service is very good but the rate is very High my suggestion is go for local..." AI marked it irrelevant although it describes UC service, price and a local alternative.
- relevant: the reviewer said `True`, the tagger said `False`. "I have purchased a pack with multiple services. But while book in the second service they didn't show the remaining service, instead I had to pay again. they ar..." AI marked irrelevant; it is a paid pack and re-booking failure.
- category: the reviewer said `none`, the tagger said `appliance_repair`. "Good service Professional service..." AI invented category appliance_repair; no service named.
- category: the reviewer said `none`, the tagger said `cleaning`. "Poor service Helper has not come even after rescheduling service twice. No update no call..." AI invented category cleaning and provider local_handyman.
- category: the reviewer said `cleaning`, the tagger said `electrical`. "Instahelp is overrated and flawed at many levels ,  Other services are good and convenient. Newly categorisation, gold and standard has   Made the price double ..." Whole post dropped by the InstaHelp keyword rule, though it carries non-InstaHelp evidence.
- category: the reviewer said `salon_spa`, the tagger said `appliance_repair`. "Charged cancellation charged on beautician when I did just rescheduling. I rescheduled booking, and for that they cancel they charged cancellation charge twice ..." Text is about a beautician; AI said appliance_repair and did_not_return.
- category: the reviewer said `none`, the tagger said `cleaning`. "Instant help I've noticed a steady drop in service quality lately. Even after booking well ahead of time, the booking is frequently left unfulfilled, with no pr..." Title 'Instant help' triggered the InstaHelp rule; body is about UC bookings.
- category: the reviewer said `none`, the tagger said `appliance_repair`. "The service is very good but the rate is very High my suggestion is go for local..." AI marked it irrelevant although it describes UC service, price and a local alternative.
- category: the reviewer said `none`, the tagger said `electrical`. "as soon as they become famous they increase the prices only to fool customer they charge minimum initially..." AI invented category electrical.
- category: the reviewer said `cleaning`, the tagger said `water_purifier`. "I have purchased a pack with multiple services. But while book in the second service they didn't show the remaining service, instead I had to pay again. they ar..." AI marked irrelevant; it is a paid pack and re-booking failure.
- category: the reviewer said `none`, the tagger said `electrical`. "the service workers are well trained and reliable. but their support is incredibly bad - so I hope that everything goes well 100% of the time. because if it doe..." AI invented category electrical and both reason codes (price, recall).
- category: the reviewer said `none`, the tagger said `electrical`. "they have increased the price of every service..." AI invented category electrical.

## 3. Where I rejected or corrected AI output

- **appstore:88ad9b69819722d7 · category** (2026-12-01): the tagger said `appliance_repair`. Corrected to `salon_spa`. Why: The review is about a beautician's cancellation charge; no appliance was involved.
- **appstore:702a6db53b0943b3 · relevant** (2026-12-01): the tagger said `false (title 'Instant help' tripped the InstaHelp keyword rule)`. Corrected to `true`. Why: The body is about UC bookings left unfulfilled and cancelled at the last minute; the keyword rule threw away usable evidence.
- **playstore:79aee2bc714da5ec · reason_codes** (2026-12-01): the tagger said `didnt_think_of_uc;price_perception`. Corrected to `good_experience;app_or_support_issue`. Why: The text praises the trained workers and blames support; it says nothing about price and nothing about not thinking of UC.

## 4. How bias was handled

- Negativity bias: Play Store reviews pulled evenly per star and reweighted to the app's public rating histogram; every opportunity is also scored on non-negative posts only.
- Silent non-returners: quiet leavers (stopped using UC without a negative tone) are counted separately. Need moments without any UC mention are a proxy the design tracks, but this dataset has none: every collected post came from UC's own app-store listings, so the `without_uc` signal is 0. That gap is not filled by public app-store data; it needs community posts and interviews.

## 5. Known limitations

- The whole corpus was tagged by a 3B local model, chosen because the hosted free tier throttled it and the 7B model does not fit this machine's RAM. Section 2 shows what that costs field by field, so any claim built on a weak field can be discounted.
- Every post comes from UC's own app-store listings, so the corpus cannot say what people do when UC is never mentioned, and cannot separate UC from its app.
- The InstaHelp filter is a keyword rule over the whole post, so a mixed post that also contains non-InstaHelp evidence gets dropped. Corrected case logged in section 3.
- App-store reviews are written after a booking, so pre-booking fields are nearly empty: just 1 of 945 relevant items name a symptom rather than a service, so the 'unsure what the problem is or who fixes it' area cannot be judged from this corpus.
- Cities and household details are self-reported or absent, so segment cuts rely on the small share of posts that name them.