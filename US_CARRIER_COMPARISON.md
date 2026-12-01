# Manual U.S. carrier comparison

Save a domestic shipment, then copy its summary on Carrier Rate Comparison. The saved summary is also available on Shipment Input. It includes ZIPs, package weight and dimensions, shipping date, shipping mode and preference. The app collects no street address.

Open the official carrier calculators separately and enter the required details there. In RouteWise AI, select the carrier to record its official calculator as the claimed source, then enter the service, total USD, applicable shipping date, date obtained, estimate type, and any conditions. Prices and guarantees are user-entered claims. The app does not fetch, refresh or verify them. Recheck totals, terms and commitments with the carrier before buying. Carrier sites may require extra details or sign-in. [USPS calculator](https://postcalc.usps.com/) · [UPS calculator](https://wwwapps.ups.com/ctc/request?loc=en_US) · [FedEx calculator](https://www.fedex.com/en-us/online/rating.html)

Use the same comparison group label only for quotes with matching conditions, such as the same packed parcel, pickup or drop-off arrangement, discounts and included add-ons. Leave the group blank if uncertain. Mark a USD total complete only if it includes the applicable fees. Record any carrier-stated guarantee conditions in the qualifications field. Keep personal and account details out of notes.

- All rankings use the saved shipment date, equivalent conditions groups and matching guarantee statuses. Quotes with different shipping dates remain visible and unranked. A group needs at least two eligible quotes.
- **Cheapest** sorts complete USD totals. Quotes without a delivery estimate may still be ranked.
- **Fastest** compares like estimate types only. Delivery dates are ordered by date. Windows are ordered by latest transit, then earliest transit. Business-day windows, calendar-day windows and delivery dates are separate groups because counting and service calendars can differ.
- **Balanced** uses 60% min-max normalized total and 40% min-max normalized latest transit. For a delivery date, transit means calendar days from the shared ship date. Otherwise use the documented upper end of the window. Equal inputs contribute zero, lower scores are better, and ties share a rank. Both measures must be available. Balanced has no automatic price-only fallback.
- Even when two sets qualify separately, there is no overall ranking across groups. The app preserves unsupported rows with a reason. Ranking is only as trustworthy as the source details and user grouping.
- Quotes stay in session memory, up to 30 per saved shipment. Editing package, ZIPs, mode or date clears quotes. Changing only the preference reranks them. Remove individual quotes from the table using the selector below it. There is no persistent quote history or carrier purchase flow.

AI Recommendations explains the saved preference and the same computed comparisons, including qualified group winners or missing inputs. Historical PRC statistics, Olist estimates and Amazon route-sequence research remain separately labeled. Those datasets do not fill missing U.S. carrier fields.

## Private deployment checklist

1. Review the PR and its checks, then merge only when you are ready to release. The Streamlit app tracks `main`, so a merge can trigger a hosted rebuild. Keep the app private and use the existing deployment.
2. In your authorized Streamlit workspace, verify that the app uses the existing private repository, branch `main`, entry point `app.py` and Python 3.12. Confirm the hosted build completes with the root requirements file. The checked-in Olist artifact, route bundle and PRC CSV must remain present. This release requires no service secrets.
3. In the deployed app with an authorized account, confirm **Shipment Input** is the landing page. Submit a domestic shipment, copy the summary, open each calculator and add two comparable test quotes you obtained. Check the ranking, unranked reasons, and offline follow-up. Remove test quotes afterward.
4. Visit both Historical ML Demo research views, USPS Business Analytics and AI Recommendations. Confirm the U.S. ranker's weaker Kendall tau is shown and the assistant is offline. Check signed-out access in a separate browser context if you want to verify existing private restrictions. Leave sharing settings unchanged.

A local Streamlit check does not establish the state of the private hosted deployment. The owner can review hosted build logs if the app fails to start. For local verification, install `requirements-dev.txt` and run `python -m pytest`. Runtime startup uses `requirements.txt` and `python -m streamlit run app.py`.
