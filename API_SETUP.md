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

Ask RouteWise sends a narrow shipping vocabulary from the question, an optional prior tool name, and shipping keywords associated with the current analysis. Its bounded tools never send full questions, account details, tracking identifiers, street addresses, or shipment records. Requests use `store: false` to disable response storage for later retrieval. Provider retention and data controls still apply.

## Budget and failure behavior

The ledger atomically reserves one cent before every request, including smoke tests, follow-on explanation requests, failures and timeouts. The app does not retry automatically. Request IDs prevent duplicate calls for the same attempt. Per-session and app-wide request limits share the ledger across concurrent sessions (10 and 60 attempts per rolling minute respectively). Requests time out after five seconds, the serialized request is capped at 5,500 bytes, and each response is capped at 64 output tokens.

The ledger survives a process restart when the same file remains available. Streamlit Community Cloud can replace its local filesystem on redeployment or a cold restart. The default `/tmp` ledger therefore cannot enforce a durable cross-instance spending ceiling. Treat app reservations as conservative controls and monitor provider usage. Set project budgets or alerts with your university project administrator if available.

- **Key or project rejected.** Check the key belongs to the funded project and has Responses access. Rotate a key only through OpenAI Platform.
- **Unknown or inaccessible model.** Verify the spelling in Secrets and that your project has access.
- **Quota, credit or rate issue.** Check OpenAI Usage and Billing, or ask the university workspace owner. The app remains usable offline.
- **Timeout, invalid structured output or usage limit.** The app shows its offline fallback. Check the ledger path is writable before retrying a connection test.

To disable online access, set `ROUTEWISE_AI_ENABLED = false` in Secrets and save. Remove `OPENAI_API_KEY` from the section if desired. Reload the app and confirm **Offline — Local assistant available**.

Automated testing uses mocks and makes zero OpenAI requests.
