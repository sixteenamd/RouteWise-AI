# RouteWise AI educational workflow

## Walkthrough

1. On **Shipment Input**, enter a domestic ZIP pair, packed dimensions and weight, mailing date and ranking preference. Select **Predict delivery (synthetic)**.
2. Confirm both modeled states, choose a service and weather scenario, and set your desired speed. Compare clear weather to the selected disruption. The educational adapter maps the shipping date to an eligible day near the equivalent season in the 2025 simulator. It translates the modeled deadline and an illustrative, rounded arrival window onto the entered calendar while displaying the proxy date. These predictions use the pinned synthetic bundle. A probability is conditional on simulated delivery and the service's modeled deadline. It is not an operational estimate.
3. Compare the three service profiles in the selected category. Prices come from comparable user-entered quote details, if available. The educational comparison does not infer guarantees. The app can recommend the shortest simulated duration or balance modeled duration and risk without pricing. It qualifies price conclusions when any carrier is missing, and it never fills in unknown prices. The desired-speed filter compares the upper end of the synthetic interval against the selected number of calendar days.
4. Save a carrier decision. Optionally record the actual price paid, or keep the eligible user-entered quote price and its label. **Shipment history** provides search, reuse, JSON import/export and a user-reported actual delivery date. Reuse advances a past shipping date to today for a new shipment.
5. **AI Recommendations** can look up previous packages, compare weight and dimensions, recall recorded costs and carriers, describe a synthetic result, rerun a snowstorm scenario, or summarize available advisory context. It can explain a manual quote comparison without online AI.
6. Under **Current shipping conditions**, request official NWS alerts for the confirmed endpoint states. The app caches public state results for five minutes, shows their retrieval and issue times, and omits expired entries. Statewide alerts do not establish route impact. For USPS, open the official service alert page and optionally save a session note for the assistant. No automated USPS collection or interpretation is assumed. [NWS API](https://www.weather.gov/documentation/services-web-API) · [USPS service alerts](https://about.usps.com/newsroom/service-alerts/)

The five primary pages, bundled historical examples, routing research, and manual quote page are preserved. [PR #24](https://github.com/sixteenamd/RouteWise-AI/pull/24) remains separate. The educational workflow needs no carrier developer credentials or paid services.

## History storage

History is session-only by default, backed by in-memory SQLite. The clearly labeled demo example never appears in a user’s saved records or in the assistant’s history results. For private persistent history, configure [Streamlit OIDC authentication](https://docs.streamlit.io/develop/concepts/connections/authentication) and set the server-side `ROUTEWISE_HISTORY_DB` environment variable to an absolute SQLite path on durable private storage. The server creates the file with owner-only permissions when possible. The store namespaces rows by the trusted issuer and subject claims, and viewers without both claims fall back to session storage. Keep the database directory access restricted and back up the file outside Git. Only use one SQLite writer host. Host paths are operator configuration.

Streamlit Community Cloud local files can be ephemeral. Leave session mode enabled and use JSON export/import on Community Cloud unless a deployment is available with durable storage. A hosted multi-instance database is a future adapter; the current persistence implementation is SQLite. Import validates known fields and keeps the existing record on ID collision. Imported records are user-provided. Keep exports private. [Streamlit data connections](https://docs.streamlit.io/develop/concepts/connections/connecting-to-data)

## Optional OpenAI intent routing

The application works offline. The owner may enable a server-side Responses API call for natural-language intent selection. It produces one approved intent. Local application code supplies the actual saved facts, comparisons and model outputs. Shipment records, model results, ZIPs from stored records, and provider responses are never added to the API payload. If enabled, the viewer must explicitly opt in before sending their question text, so use ordinary questions without private information. Calls use `store: false`, a 240-character question limit and a 64-token output limit.

Set the following keys as server environment variables or within `[routewise_assistant]` in Streamlit Secrets:

- `ROUTEWISE_AI_ENABLED = "true"` only after explicit owner approval.
- `OPENAI_API_KEY` for the approved project. The fixed model is `gpt-4.1-mini`.
- `ROUTEWISE_AI_BUDGET_DB` as a private durable SQLite ledger path.
- `ROUTEWISE_AI_CAP_CENTS` as the authorized cumulative reservation cap from 1 to 1000 cents.

The app reserves one cent before every attempt, including timeouts and failures, using an atomic SQLite transaction. That conservative app allowance is separate from provider billing and depends on retaining a single durable ledger and the documented model pricing. Keep a project-level provider guard where available. No calls occur without a configured ledger, affirmative approval, and viewer opt-in. After the cap is reached or a call fails, the app falls back to local tools. No credentialed OpenAI calls were used for development. [OpenAI Responses API](https://developers.openai.com/api/docs/guides/migrate-to-responses) · [GPT-4.1 mini pricing](https://developers.openai.com/api/docs/models/gpt-4.1-mini)

## Presentation

Use one saved shipment, compare Clear and Snowstorm, save a decision with a clearly marked example price, ask the assistant what was recorded, then open Current shipping conditions. Call out that modeled estimates, user-recorded outcomes and official advisories are three separate sources. A useful next deployment step is validating signed-in history separation and persistence across a restart.
