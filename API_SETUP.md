# Activate Ask RouteWise with OpenAI

Ask RouteWise starts offline. Offline mode works across the current shipment, its entered quotes and weather, and the authorized history or isolated Summit Goods Co. profile. The application performs the calculations. In online mode OpenAI can choose a read-only analysis and organize the response. The response retains the figures, evidence and caveats produced locally.

## Get a project key

1. Sign in to OpenAI Platform with the university-provided account or invitation. Use the organization and project selectors to select the project that has the supplied credits. Check **Usage** and the organization’s **Billing** settings, or ask the university project owner to confirm the allocation if those pages are restricted.
2. In that project, open **API keys** and choose **Create new secret key**. Give it a descriptive name. If your permissions allow endpoint restrictions, grant access to create Responses. Save the key privately for the next step. See [project API keys](https://platform.openai.com/api-keys), [usage](https://platform.openai.com/usage) and [billing](https://platform.openai.com/settings/organization/billing/overview).

## Enter Secrets in Streamlit

1. In [Streamlit Community Cloud](https://share.streamlit.io/), open **My apps**, locate RouteWise AI, and use the **⋮** menu to open **Settings → Secrets**. On the live app, **Manage app → ⋮ → Settings** also opens the workspace controls for an owner.
2. Add the following TOML alongside any existing settings. If the section already exists, update its entries within that section. Replace only the key placeholder with your project key. Leave app sharing private if that is your existing setting.
3. Save. After Streamlit reloads or reruns the app, open **Ask RouteWise**. If the old configuration remains visible, reload the app in the browser or use **Manage app → ⋮ → Reboot app**. [Streamlit Community Cloud secrets](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management)

```toml
[routewise_assistant]
OPENAI_API_KEY = "REPLACE_WITH_YOUR_OPENAI_PROJECT_KEY"
ROUTEWISE_AI_ENABLED = true
ROUTEWISE_AI_MODEL = "gpt-4.1-mini"
ROUTEWISE_AI_CAP_CENTS = 1000
ROUTEWISE_AI_BUDGET_DB = "/tmp/routewise-assistant-budget.sqlite3"
```

The cap is in U.S. cents. The recommended starting value of 1000 is $10 in application reservations. The verified configuration choices are gpt-4.1-mini and the pinned gpt-4.1-mini-2025-04-14 snapshot. Published standard text pricing is $0.40 per million input tokens and $1.60 per million output tokens. The model supports structured Responses output at low cost. Access still depends on your project. [OpenAI model documentation and pricing](https://platform.openai.com/docs/models/gpt-4.1-mini)

For cloud-local development set the same names as server environment variables, using strings for the boolean and cap. Those values override Secrets. Never place keys in Python, client-side JavaScript, source control or chat.

## Verify manually when authorized

1. Ask RouteWise should display **Configured — Connection not yet tested**. Click **Test OpenAI connection** only when ready to authorize the single minimal billable request.
2. Wait for **Online — OpenAI connection verified**, then check **Use OpenAI for this conversation**. The test and opt-in are per browser session. Ask “How much did I spend on shipping last month?” after loading the demo or selecting your own history. Compare the answer with My Shipments for the same month. Then ask a deadline question with a saved shipment.
3. Open [OpenAI Usage](https://platform.openai.com/usage), filter to the configured project and model, and verify the request and actual cost.

Ask RouteWise sends a narrow shipping vocabulary from the question, an optional prior tool name, and shipping keywords associated with the current analysis. For current-shipment recommendations, an additional request sends the package weight and dimensions, shipping and requested delivery dates, preference, recommended service, modeled results, and the locally computed recommendation reason. It does not send ZIP codes, full questions, account details, tracking identifiers, street addresses, or shipment records. Requests use `store: false` to disable response storage for later retrieval. Provider retention and data controls still apply.

Prediction workflow questions may send the question category, selected duration model, service, synthetic weather scenario, duration, and that model’s interval. The request may also include the separate logistic regression model name and service-deadline risk. Locations, package measurements, dates, and the user’s raw question stay local. OpenAI can select a supplemental paragraph from an allowlist. RouteWise renders the text locally and keeps the original explanation if the request fails.

## Budget and failure behavior

The ledger atomically reserves one cent before every request, including smoke tests, follow-on explanation requests, failures and timeouts. The app does not retry automatically. Local attempt IDs prevent duplicate calls for the same attempt. Per-session and app-wide request limits share the ledger across concurrent sessions (10 and 60 attempts per rolling minute respectively). The HTTP transport uses a 30-second connection and read timeout. The serialized request is capped at 5,500 bytes, and routing, connection, and prediction workflow responses are capped at 64 output tokens. Recommendation explanations are capped at 300.

The ledger survives a process restart when the same file remains available. Streamlit Community Cloud can replace its local filesystem on redeployment or a cold restart. The default `/tmp` ledger therefore cannot enforce a durable cross-instance spending ceiling. Treat app reservations as conservative controls and monitor provider usage. Set project budgets or alerts with your university project administrator if available.

### Diagnose a failed connection test

Ask RouteWise displays the failure category and stays available offline. When the response includes them, the warning shows the HTTP status and the validated OpenAI `x-request-id`. Share these two values if you need help with a failed request. Keep Secrets, response bodies and authorization headers private. [OpenAI request ID documentation](https://developers.openai.com/api/reference/overview)

| Diagnostic | What to check |
| --- | --- |
| Request timed out | Wait for the full 30-second transport timeout before deciding whether to run another connection test. |
| Network or HTTP transport error | Check whether the deployment can reach `api.openai.com` over HTTPS. |
| SSL/TLS connection failed | Check the deployment's certificate trust and HTTPS proxy. Keep certificate verification enabled. |
| SQLite budget ledger failed | Check that the configured directory exists, the app can write to it, and the database is available. The reservation failed before any request was sent. |
| HTTP 400 or 404 | Check model access and configuration. A 400 can also indicate a rejected request format. |
| HTTP 401 or 403 | Check that the key belongs to the funded project and has Responses access. Rotate a key only through OpenAI Platform. |
| HTTP 429 | Check the funded project's usage, billing, and API limits. |
| JSON parsing failed | The diagnostic identifies whether the HTTP body or the model's structured text could not be decoded. If it recurs, retain the status and OpenAI request ID. |
| Unsupported, incomplete, or declined response | Confirm the configured model supports Structured Outputs. The connection test expects a completed Responses API result with a strict `text.format` JSON schema and the value `{"result":"ok"}`. [Structured Outputs guide](https://developers.openai.com/api/docs/guides/structured-outputs) |
| Usage limit reached | Check the local reservation cap and per-minute request limits. The offline assistant remains available. |

To disable online access, set `ROUTEWISE_AI_ENABLED = false` in Secrets and save. Remove `OPENAI_API_KEY` from the section if desired. Reload the app and confirm **Offline — Local assistant available**.

Automated testing uses mocks and makes zero OpenAI requests.
