# Phase 3 carrier rate integration plan

## Scope and request flow

Start with domestic U.S. single-parcel quotes for USPS, UPS, and FedEx. Keep the existing shipment summary and add a comparison below it. Limit this phase to quotes. Label purchases, tracking, and model training are future work.

1. Extend the Shipment Input form and shared validation. Preserve the existing ZIP, package dimensions, weight, priority, and shipping date fields. Keep addresses and responses in the current Streamlit session.
2. Call a server-side EasyPost adapter using the Python SDK. Create a Shipment with `from_address`, `to_address`, `parcel`, and an explicit allowlist of configured `carrier_accounts`. Read `rates` and carrier `messages` from the response. Guard against an empty allowlist so the request cannot fall back to all accounts. A quote request should run only on explicit submission or refresh, since Streamlit reruns on interaction. Clear stale quotes whenever the shipment changes. [EasyPost Shipment API](https://docs.easypost.com/docs/shipments), [Carrier messages](https://docs.easypost.com/docs/shipments/messages)
3. Normalize provider rates behind a shared contract and pass them to the comparison page. Keep the provider SDK and response objects out of the UI. Set a bounded timeout. Preserve partial results, distinguish no rates from a provider failure, and retry transient errors only within a defined budget. Avoid blind retries on ambiguous shipment creation timeouts. Provide a user-initiated retry and sanitized error messages.

## Carrier readiness

| Carrier | Initial setup | Verify before release |
| --- | --- | --- |
| USPS | Check the pre-enabled USPS Wallet account and select its account ID. | Confirm successful quotes for representative domestic lanes and parcels with all dimensions present. |
| UPS | Enable the UPS Wallet option or connect a team-owned UPS account if negotiated pricing is needed. | Verify account setup, representative services, and whether residential classification affects the returned rate. |
| FedEx | Complete Wallet activation or connect a team-owned FedEx account. | Verify activation, eligible services, and representative parcel and residential rates. |

EasyPost supports all three carriers. Actual availability depends on enabled accounts, services, route, parcel, and environment. Use test mode for contract checks, then run an owner-approved, quote-only production smoke test with permitted addresses to validate real availability and account pricing. Test responses can differ from production pricing. Confirm plan terms and fees before that production check. Report carriers with no quote separately from carriers returning a provider error or missing configuration. [Wallet setup](https://support.easypost.com/hc/en-us/articles/34551302344077-Wallet-Carrier-Accounts), [Bring your own account](https://support.easypost.com/hc/en-us/articles/25246240687373-Bring-Your-Own-Carrier-Account-to-EasyPost), [Test environment](https://support.easypost.com/hc/en-us/articles/360044353331-Test-Environment)

## Shipment and address data

| Data | Proposed contract |
| --- | --- |
| Origin and destination | Street line 1, optional street line 2 or unit, city, two-letter U.S. state, five-digit ZIP stored as text, and country fixed to `US`. ZIP-only inputs are insufficient for the proposed street-level comparison. |
| Address classification | Residential status when known or reliably verified. Preserve unknown status and document carrier-specific handling. Surface address corrections for confirmation before rating. |
| Contact details | Omit name, company, phone, and email by default. Add only a field that testing shows a supported quote path requires. |
| Parcel | Positive length, width, and height in inches and weight in pounds in the form. Convert pounds to ounces for EasyPost and retain dimensions in inches. Use a standard box initially. |
| Ship date and priority | Keep both for planning and ranking. Scope the first live result to current quotes. For future ship dates, identify the result as a current estimate unless carrier-specific date support has been verified. |

[EasyPost Addresses](https://docs.easypost.com/docs/addresses), [EasyPost Parcels](https://docs.easypost.com/docs/parcels)

## Rate comparison contract

Capture carrier, service, account identifier for internal diagnostics, provider rate ID, quoted amount and currency, quote timestamp, mode, and nullable delivery days, delivery date, and guarantee status. Parse money as decimal, compare only like currencies, and sort U.S. quotes by the returned `rate` amount by default. Keep `list_rate` and `retail_rate` as distinct optional reference prices. Let users sort comparable delivery estimates, put unknown transit times last, and display the provider guarantee separately. Keep Balanced as an explicit product decision for team review before assigning a ranking formula. Show test results as test data and present live results as timestamped quotes. [EasyPost Rate API](https://docs.easypost.com/docs/shipments/rates)

## Credentials and data collection

- Keep separate EasyPost test and production keys in server-side Cloud environment secrets or Streamlit app secrets. Give production access to the minimum set of maintainers. Default development and CI to mocked responses with no production access. Redact keys, authorization headers, full addresses, and raw provider responses from logs. Missing or mismatched configuration should fail closed with a clear status. Rotate keys if exposed. [Streamlit secrets management](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management)
- Confirm EasyPost and carrier terms, the class project's data permissions, access controls, and retention policy before persisting quote data. Avoid storing street addresses, names, emails, or phone numbers in the training dataset. Start with synthetic or team-approved locations and coarse geographic features such as ZIP3 or a derived distance band. Treat short or rare lanes as potentially identifying when exporting data.
- Collect one versioned record per carrier/service quote, grouped under an opaque request ID. Record quote timestamp, mode, carrier/service, route features, residential status if known, weight, dimensions, quoted cost and currency, and any transit estimate. Capture carrier outcomes per request, including unavailable services and errors, so missing rates can be analyzed. Keep test and production records distinct.
- Treat quoted cost as the target for a quote-estimation model. Actual billed cost and observed transit time would need separate, permissioned outcome data. Split evaluation chronologically and keep all rows from a single request together. Exclude post-quote fields from features when they would leak the prediction target.

## Team ownership and release gates

| Workstream | Owner responsibilities |
| --- | --- |
| Carrier API and collection | Confirm account availability and quote costs, build the EasyPost adapter, and own error handling and test fixtures. |
| ML cost prediction | Define the approved quote dataset, target, feature contract, and evaluation plan. |
| Optimization and recommendations | Own deterministic comparison rules and cases for ties, unknown transit, partial rates, and mixed currencies. Propose a Balanced rule for review. |
| Streamlit and AI integration | Own address input UX, session state, rate comparison, and the private deployment smoke test. Coordinate the UI contract with the adapter and ranking owners. |

Before coding, agree on wallet versus carrier-owned accounts, approved quote budget, address validation and future-date behavior, and whether quote data can be retained. Give each workstream a separate feature branch and review the shared contracts first. Before releasing to the private app, require mocked tests for success, partial results, empty rates, timeouts, malformed responses and missing credentials. Follow with test-mode validation and an approved production comparison for each enabled carrier. Record which carriers and services actually returned quotes.
