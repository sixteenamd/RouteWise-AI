# Ask RouteWise · conversational analytics

## Start with your records

Open **My Shipments** and record actual payments. For a practice run select **Demo Mode → Load Demo History**. Then open **Ask RouteWise**. Ask a question, inspect **Calculation details & CSV**, or ask a follow-up. Only the visible profile is analyzed. A demo answer carries a fictional Summit Goods label. Clear conversation resets context. Changing accounts or switching demo mode clears the thread. A changed parcel invalidates the scenario. History charts are snapshots, so ask again after editing a payment.

## What failed and what changed

On main at bd96908, PRs #54, #55 and #56 were merged. The app picked a local topic before contacting OpenAI. The spending expressions missed “average spending on shipping packages” and the general shipping helper returned “Compare carriers using the package's packed dimensions and weight, destination, and delivery deadline.” The generic evidence contained no payment calculation. Even a connected model could not recover the viewer's answer, and the numerical validator could reject a paraphrased figure. The defect reproduced offline. It does not establish a hosted authentication or quota failure. No separate patch was available.

**After**, the same question yields “$52.32 per paid shipment across 246 shipments with payments (total $12,869.87). 248 matching shipments · 2 excluded without payments.” These figures come from the fictional profile. Personal history starts empty. The previous generic shipping advice no longer accompanies this calculation.

Try “What about UPS?” followed by “How does that compare to FedEx?” UPS averages $42.46 across 80 payments. FedEx averages $52.18 across 57. Using unrounded means, UPS is $9.72 lower, or 18.6% of the FedEx mean. The same paid subsets have 76 and 56 timed deliveries respectively. FedEx has shorter observed average transit in this mix. Compare eligible quotes for equivalent packages and deadlines before switching. “How much could I save annually?” requires matched alternatives and annual volume.

## Two read-only tools

1. In authorized private mode, a filtered question, active-parcel flag, recent online context, profile type and relevant prior filters go to the [Responses API](https://developers.openai.com/api/docs/guides/function-calling/). The first request requires one strict function call with parallel calls disabled. The second carries the validated call and its matching function_call_output. No further tools are offered. Both requests specify store=false. No conversation identifier is held at the provider by this app.
2. [Tool selection](src/education/analyst_tools.py) validates the completed call, argument names, enums, dates, comparisons and scenario bounds. **analyze_history** takes a metric, grouping, carrier pair, service, origin and destination states, ship-date window, status, sorting and a bounded hypothetical. **routewise** selects one approved local topic for a parcel, deadline, cost comparison, weather, tracking, project evidence or Lab lesson. No argument supplies an identity, row identifier, database query, path, URL or executable. A model cannot change a saved decision.
3. [Local analytics](src/education/business.py) reuse [My Shipments evidence](src/education/analytics.py). The app supplies the viewer store. Aggregate findings go back as named claims. Unrecognized claims, unsupported prices, fabricated picks and invalid responses trigger a labeled local fallback. Valid wording is preserved around verified claims. Strict checks can still reject correct paraphrases, and qualitative advice requires human review.
4. [The page](app_pages/recommendations.py) renders the explanation and remaining evidence once. Tables and charts use only local results. The CSV includes source and filters. Exact shipment details, identifiers, stored ZIPs, raw events and notes stay local. A narrow aggregate can represent a single record. Keep confidential information out of questions and protect downloaded files.
5. Without a provider, the local parser composes the same metric and filter operations. It handles common phrases and follow-ups but has less language coverage. Check the applied filters before acting. Direct project answers use the [knowledge index](src/education/assistant_knowledge.py), including 16 chapters, How RouteWise AI Predicts, reviewed synthetic results, historical research and navigation. The academic dataset, simulation, observed user history and fictional demo have different evidence scopes.
6. Public research remains a separate opt-in capability. Only fixed public topics and approved domains go to web search. Private messages, calculations and records stay out of that request. Open the validated citation links before relying on a policy.

## How to interpret the numbers

| Measure | Evidence and assumptions |
| --- | --- |
| Spend, mean, median, extrema | USD payments marked User-recorded payment, including zero. Divide by paid count for the mean. Exclude blanks, quotes and educational estimates. Ask explicitly for quotes or estimates to inspect those separately. |
| Time | Group by shipping date. Demo reference date is December 8, 2026. Personal history uses the server date. Monthly average divides by months containing payments, including partial months. Trend comparisons use the last two observed groups. Missing months do not imply zero. |
| Distribution and concentration | Group by carrier, service, state, state pair, season, month, stage, modeled weather or payment band. Outliers exceed the inclusive third quartile plus 1.5 times the interquartile range, minimum four observations. Cost per pound divides payments by their matched weight, in pounds. Box dimensions are in inches. |
| Transit and reliability | Valid ordered acceptance and delivery scans support elapsed days. Compare recorded delivery date with requested date for customer misses. A carrier commitment needs its own timestamp and delivery evidence. No score is inferred for a missing commitment. |
| Prediction quality | MAE averages absolute errors on paired predictions and actual durations. Coverage needs an original interval too. Mean modeled risk concerns a synthetic service deadline. Neither customer misses nor observed carrier reliability can be inferred from that score. |
| Comparisons | Difference is first minus second, relative to second. A zero denominator has no relative change. Weights, routes, promised dates, service mix and small samples limit comparisons. The table retains groups outside the short answer. |
| Scenarios | Percent changes hold volume fixed. Additional packages use the paid mean. Per-package cuts stop at zero. Carrier and ground switches lack matched alternative invoices. No annual savings are inferred. Earlier dates, priority, weather and lower packed weight reuse the existing chat-only parcel workflow. |

## Acceptance results

These are local results on the fictional fixture. The [30-question sequence](tests/test_business.py) checks content across demo, empty, personal paid and incomplete profiles with and without a parcel. The same calculations pass through simulated tool calls and response verification. This tests transport and evidence handling. It cannot measure live language understanding. A separate Streamlit test uses a provider-selected operation for an unfamiliar phrase. Active shipment dates below are relative to the test date.

| # | Question or follow-up | Observed result |
| --- | --- | --- |
| 1 | Average spending on packages | $52.32, 246 paid of 248 |
| 2 | Total spent | $12,869.87 |
| 3 | Largest carrier spend | USPS $6,498.82 |
| 4 | UPS mean | $42.46 on 80 payments |
| 5 | Compare to FedEx | FedEx $52.18 on 57, UPS −$9.72 (−18.6%) |
| 6 | Most expensive | $386.70, matching shipment details local |
| 7 | Highest destination spend | CO $2,251.87 |
| 8 | Last month | November $1,547.33, 40 payments |
| 9 | Previous month | October $2,238.57, November down $691.24 |
| 10 | Why the increase? | Corrects the premise for those periods, no invented cause |
| 11 | Late percentage | 78 of 240 missed customer dates, 32.5% |
| 12 | Reliability | FedEx met 73.2% of 56 requested dates, carrier promises unavailable |
| 13 | Average delivery time | 4.66 days on 240 timed deliveries |
| 14 | Reduce expenses | Audit CA → CO packaging and eligible ground quotes |
| 15 | History recommendation | Reconcile invoices and capture commitments |
| 16 | Hypothetical 10% reduction | $1,286.99 less at fixed volume |
| 17 | Chart expenses | Seven ship months, partial December flagged |
| 18 | Three problems | Lane concentration, missed dates, missing evidence |
| 19 | Two days earlier | Recomputed window eligibility or requested missing parcel fields |
| 20 | Choose a carrier | Balanced comparison for the current chat scenario |
| 21 | Explain choice | Local ranking rationale and modeled windows |
| 22 | How predictions work | Ridge duration and separate logistic risk |
| 23 | Why Ridge | Selection MAE 0.889 vs 0.938 days on synthetic data |
| 24 | Accuracy | Synthetic holdout MAE 0.921 days, RMSE 1.276 days |
| 25 | MAE versus RMSE | Absolute misses vs greater sensitivity to large errors |
| 26 | Limits | Synthetic outcomes, illustrative routes and pricing, manual tracking |
| 27 | Find history | My Shipments and demo separation |
| 28 | Improve recommendations | Packed size, weight, ZIPs, dates, priority, comparable quotes |
| 29 | Executive summary | Volume, payments, highest-spend lane and misses |
| 30 | Department changes | Audit the high-spend lane, cutoffs and invoice coverage |

[Desktop average](docs/analytics/average-1440.png) · [Carrier comparison](docs/analytics/compare-1280.png) · [Monthly chart](docs/analytics/trend-1440.png) · [Mobile](docs/analytics/compare-390.png)

## Configuration, troubleshooting and bounded live verification

See [API setup](API_SETUP.md). Existing authorized conversation settings with a positive tool limit suffice. The documented [GPT-4.1 mini](https://developers.openai.com/api/docs/models/gpt-4.1-mini/) and [GPT-5.4 mini](https://developers.openai.com/api/docs/models/gpt-5.4-mini/) capabilities include Responses and function calling. Check [deprecations](https://developers.openai.com/api/docs/deprecations/) and project access before any live test. This change selects no new model.

- AI ready means configured. AI connected requires an accepted response. Check the individual answer label. If offline, check owner authorization and the viewer's Offline mode. If unavailable, check sanitized diagnostics, ledger access, model availability and context size. If limited, stop and review provider quota and instance reservations. There are no automatic retries.
- With separate spending approval only, use an invited private session with fictional Summit Goods and public research off. Record the starting local ledger and provider usage. Check the deployed branch. Skip connection testing. Allow at most three private submissions, six provider requests, within the owner's existing cap. Stop on any error or unexpected cost.
- Submit questions 1, “What about UPS?” and 5. Verify the answers, counts, chart and CSV above. Confirm the local-calculation OpenAI label, coherent explanation, response time in diagnostics, two completed requests per turn in authorized provider activity and no extra request after a rerun. Compare the reserved cents and provider accounting. Record request status and latency without copying prompts, credentials or personal records.
- Live API requests, natural response quality, hosted authentication, hosted rendering, live research, latency and actual billing remain unverified in this review. Tests use network blocking and mocks. No credits were consumed.
