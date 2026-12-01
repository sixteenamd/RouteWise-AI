# Manual U.S. carrier comparison

Save a domestic shipment, then copy its summary on Carrier Rate Comparison. The saved summary is also available on Shipment Input. It includes ZIPs, package weight and dimensions, shipping date, shipping mode and preference. The app collects no street address.

Open the official carrier calculators separately and enter the required details there. In RouteWise AI, select the carrier to record its official calculator as the claimed source, then enter the service, total USD, applicable shipping date, date obtained, estimate type, and any conditions. Prices and guarantees are user-entered claims. The app does not fetch, refresh or verify them. Recheck totals, terms and commitments with the carrier before buying. Carrier sites may require extra details or sign-in. [USPS calculator](https://postcalc.usps.com/) · [UPS calculator](https://wwwapps.ups.com/ctc/request?loc=en_US) · [FedEx calculator](https://www.fedex.com/en-us/online/rating.html)

## Paste, confirm and rank

Paste one quote at a time. The local parser recognizes supported carrier and service names and labeled values such as `Total: $12.50`, ISO dates, or `Transit: 2–4 business days`. It can also extract recognized terms such as `Pricing tier: Retail`, `Tender: Drop-off` and `Required fees: All included`. Unsupported layouts, multiple totals and conflicting fields need correction in the editor. The parser clears the paste widget on extraction and does not save the raw text, addresses, account IDs or tracking numbers. Remove personal information before pasting. Inspect the results and confirm the quote covers the saved ZIPs, package and shipping mode. Existing quotes can be edited or removed.

RouteWise builds automatic comparison sets from the saved shipment and ship date, known retail/commercial/account tier, drop-off or pickup, destination type, and discount and surcharge conditions. Users do not name comparison groups. Missing material conditions keep a quote unranked. A comparable set needs two or more options. Older session records lacking these confirmations remain visible and can be edited to supply them.

- **Cheapest** ranks complete USD totals, with all required fees included. Delivery estimates are optional.
- **Fastest** compares dates against dates and windows against matching time units and documented calendar conventions. Tender cutoff assumptions must agree. Rank a window by latest transit first, then earliest transit. Unspecified and differing business calendars remain unranked or separate. No conversion is inferred.
- **Balanced** adds 60% min-max normalized total to 40% min-max normalized latest transit. Both weighted contributions appear in the comparison table and offline explanation. Lower is better, equal inputs contribute zero, and ties share a rank.
- A user-supplied guarantee can be carrier-stated but unverified, explicitly not guaranteed, or unknown. An estimate is never evidence of a guarantee. The optional verified-only view excludes every manually entered quote. Future authenticated offers require a source reference and a check of actual applicability before qualifying.
- Quotes stay in session memory, up to 30 per saved shipment. Editing package, ZIPs, mode or date clears quotes. Changing only the preference reranks them. No purchase flow or persistent quote history is included. Recheck quote validity with the carrier.

Offline guidance uses the same ranking, guarantee filter and stored facts. Unsupported rows remain visible with their reasons. Olist, Amazon routing and USPS historical statistics stay separate from these comparisons.

## Follow-up PR for disabled carrier adapters

This milestone adds the `CarrierAdapter`, `QuoteRequest` and `QuoteResponse` interfaces. The normalized quote carries shipment identity, service, cost currency and fee-completeness, conditions, optional fee lines, timing and provenance (channel, verification, reference, recorded time and optional expiry). Guarantee evidence carries a terms reference, conditions, exclusions and an applicability check. Amounts use USD decimals, and documented expiry is enforced by the ranker. User input cannot mark a record as authenticated. Quote freshness is unknown when the source provides no expiry.

1. Write synthetic fixtures and separate normalizers for USPS Shipping Options/Domestic Prices, UPS Rating/Time in Transit, and FedEx Rates and Transit Times. Match supplements by carrier service identifier and shipment assumptions. Preserve partial successes, alternate pricing tiers, missing fees, incompatible calendars, cutoff and residential conditions, and contradictory commitment evidence.
2. Use a fake transport in tests for schema changes, authentication errors, 429s, timeout, partial responses, missing fees, expired quotes, and guarantee exclusions or suspensions. Keep all provider flags off and omit credential-dependent tests from default CI.
3. Before a separate owner-approved activation, confirm eligibility, permission to display and compare results, $0 quote-only usage, and actual quotas. USPS would need a Business Account and app OAuth consumer credentials. UPS needs a developer app and OAuth client credentials with any applicable linked shipper account. FedEx needs an authorized developer organization/project, linked account and appropriate project credentials. Use server-side secrets only after approval. Keep OpenAI disabled and separate.

## Private deployment checklist

1. Review the PR and its checks, then merge only when you are ready to release. The Streamlit app tracks `main`, so a merge can trigger a hosted rebuild. Keep the app private and use the existing deployment.
2. In your authorized Streamlit workspace, verify that the app uses the existing private repository, branch `main`, entry point `app.py` and Python 3.12. Confirm the hosted build completes with the root requirements file. The checked-in Olist artifact, route bundle and PRC CSV must remain present. This release requires no service secrets.
3. In the deployed app with an authorized account, confirm **Shipment Input** is the landing page. Submit a domestic shipment, copy the summary, open each calculator and add two comparable test quotes you obtained. Check the ranking, unranked reasons, and offline follow-up. Remove test quotes afterward.
4. Visit both Historical ML Demo research views, USPS Business Analytics and AI Recommendations. Confirm the U.S. ranker's weaker Kendall tau is shown and the assistant is offline. Check signed-out access in a separate browser context if you want to verify existing private restrictions. Leave sharing settings unchanged.

A local Streamlit check does not establish the state of the private hosted deployment. The owner can review hosted build logs if the app fails to start. For local verification, install `requirements-dev.txt` and run `python -m pytest`. Runtime startup uses `requirements.txt` and `python -m streamlit run app.py`.
