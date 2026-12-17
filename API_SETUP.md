# Ask RouteWise owner guide

Ask RouteWise works locally without credentials. The owner can authorize conversational explanations and, separately, paid public research. Once authorized, submitting a question or clicking a suggestion can spend credits. Opening the page, switching pages, changing controls and rerunning do not initiate a request. RouteWise continues to calculate recommendations, prices, deadlines and model outputs locally.

## Configure a private deployment

1. In [Streamlit Community Cloud](https://share.streamlit.io/), confirm **Settings → Sharing → Only specific people can view this app**. Check a signed-out window and an invited account. A private GitHub repository alone cannot confirm the current viewer policy. Confirm institutional approval for the data described below and the intended spending limit.
2. Verify the funded OpenAI project, approved model, [Responses permissions](https://platform.openai.com/api-keys), [usage](https://platform.openai.com/usage) and [billing](https://platform.openai.com/settings/organization/billing/overview). Use a project-scoped key. Keep it out of chat, screenshots, Git and client code.
3. Under **My apps → ⋮ → Settings → Secrets**, edit the existing section once, retaining unrelated entries. Use the following example only after authorization. Replace the placeholder there. Keep your existing cap and ledger path. Environment variables with these names take precedence on the server.
4. Save, allow Streamlit to reload, and open **Ask RouteWise**. Check the disclosure and status. **AI ready** means configured. **AI connected** requires a successful response in this session. The first eligible question is enough. The optional **Test OpenAI connection** in **Assistant settings & diagnostics** makes a separate billable structured request and cannot verify web search.

```toml
[routewise_assistant]
OPENAI_API_KEY = "REPLACE_IN_STREAMLIT_SECRETS_ONLY"
ROUTEWISE_AI_ENABLED = true
ROUTEWISE_AI_CONVERSATION = true
ROUTEWISE_AI_WEB_SEARCH = false
ROUTEWISE_AI_MODEL = "gpt-4.1-mini"
ROUTEWISE_AI_CAP_CENTS = 1000
ROUTEWISE_AI_BUDGET_DB = "/tmp/routewise-assistant-budget.sqlite3"
ROUTEWISE_AI_MAX_INPUT_TOKENS = 12000
ROUTEWISE_AI_MAX_OUTPUT_TOKENS = 1200
ROUTEWISE_AI_MEMORY_TOKENS = 2200
ROUTEWISE_AI_TIMEOUT = 30
ROUTEWISE_AI_MAX_TOOL_CALLS = 1
ROUTEWISE_AI_MAX_SEARCHES = 1
```

**Migration.** Existing Secrets with only `ROUTEWISE_AI_ENABLED` retain restricted keyword and paragraph selection with the old consent controls. Add `ROUTEWISE_AI_CONVERSATION = true` to authorize the expanded data flow and automatic submissions. Set `ROUTEWISE_AI_WEB_SEARCH = true` only if public searches and their additional charges are separately approved. A viewer can turn off public research or choose **Offline mode**. Set `ROUTEWISE_AI_ENABLED = false` to stop all OpenAI calls, including diagnostics. [Streamlit Secrets instructions](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management)

## Read-only analytics

No additional Secrets are needed for an already authorized conversational setup with a positive tool limit. Keep the existing model, budget and search settings. A private submission can incur **two separately metered Responses requests**. The first selects one strict function. The second receives the approved local result and explains it. No loop or automatic retry runs. A zero tool limit leaves private analysis local. Very small input or output limits can prevent a complete call. At the default ten-attempt session limit, five full private exchanges can fill a rolling minute.

[Tool registry, examples and bounded live test](CONVERSATIONAL_ANALYTICS.md)

## Verify which mode answered

A working connection test only establishes access to a short diagnostic response.
For automatic conversation, confirm the owner flags above, open the app in a new
session and read the status. No manual connection test or per-turn opt-in is needed.
With approval to spend, submit one question and inspect its reply label.

| Reply label | Meaning |
| --- | --- |
| OpenAI response | The model generated a validated explanation or clarification. |
| Local calculations · explained by OpenAI | The model interpreted current app evidence. Expand calculation details to check it. |
| Public research · OpenAI | A completed search returned validated citation annotations. |
| Local calculations | History was analyzed on this instance. No provider explanation. |
| Local guidance | No conversational answer was requested. Check Offline mode and the owner authorization notice. |
| Local fallback | A request failed, was limited, was rejected during verification or is cooling down. See the message and diagnostics before trying again. |

Ask about delivery two days earlier. If the original deadline is missing, give it
in chat. For an existing parcel without a dashboard result, the app can run the
reviewed local model on demand. This computation itself is offline. Typed ZIPs are
resolved locally. The filtered question and derived comparison can include
package measurements, shift in days, original and hypothetical dates, other
priorities, modeled weather and eligibility counts. No new key or spending
allowance is required for the local analysis. [Examples and troubleshooting](ASSISTANT_REVIEW.md)

## What leaves the app

- **Conversation** sends the filtered question (up to 1,000 characters), selected excerpts from approved project material, a limited recent exchange and relevant facts. These can include package measurements, service and preference, requested dates, modeled windows and risks, weather scenarios, eligible quote amounts, or aggregate results such as monthly spend, sample counts and differences. Selection can also include the profile type, active parcel indicator, state and service filters, date ranges and hypothetical amounts. Small groups can reveal individual values. RouteWise keeps account IDs, stored ZIPs, tracking identifiers, individual history rows, free-text quote fields and raw datasets out of the tool payload. Some results, including individual records, are shown only locally.
- **Public research** sends a separate predefined topic and approved domains to the Responses web search tool. It receives no raw question, conversation, shipment or history. A search for dimensional weight policies covers public rules and cannot price a private parcel. Open the linked sources and check dates and applicability. Unsupported subjects, tools or citations can leave the answer unverified.
- **Offline mode** suppresses OpenAI requests. Existing app weather and public advisory functions have their own behavior. **Clear conversation** removes the visible exchange and its session context. A project or account change resets the conversation. Earlier answers stay labeled when the shipment changes.
- **Keep identifying details out of questions.** Pattern filters can miss unusual identifiers. Never enter names, addresses, account or tracking numbers, credentials or confidential text. Use local mode for sensitive questions. Requests specify `store: false`. [Provider retention and data controls](https://developers.openai.com/api/docs/guides/your-data/) still apply.

## Model choice and allowance

The allowlist uses standard USD text rates at the time of review. Check [pricing](https://developers.openai.com/api/docs/pricing/) and [deprecations](https://developers.openai.com/api/docs/deprecations/) before activation. There is no automatic model upgrade.

| Model | Input / output per million tokens | Decision |
| --- | --- | --- |
| [gpt-4.1-mini](https://developers.openai.com/api/docs/models/gpt-4.1-mini/) or `gpt-4.1-mini-2025-04-14` | $0.40 / $1.60 | Existing economical default where available. Both are scheduled for shutdown on January 14, 2027. Review migration before then. |
| [gpt-5.4-mini](https://developers.openai.com/api/docs/models/gpt-5.4-mini/) | $0.75 / $4.50 | Optional owner-selected model with documented web search and reasoning capabilities. This application uses reasoning effort `none` for latency and cost. Higher maximum reservation. No comparative live quality test. |

[Web search](https://developers.openai.com/api/docs/guides/tools-web-search/) costs $10 per 1,000 calls plus search content. The non-preview tool uses an 8,000-input-token billing block per call for GPT-4.1 mini. For variable-content GPT-5.4 mini the app reserves 128,000 input tokens per possible search, even with low search context. Confirm the exact model, project, tool and filtering support with a separately authorized test. Unsupported configurations fall back locally.

- Input budget 4,000–24,000 and memory 0–6,000 use conservative UTF-8 byte estimates with an extra input allowance for framing. Set memory to zero to withhold recent exchanges. Output is 128–1,500 tokens. The timeout is 5–60 seconds per connection or read. Search and built-in tool caps are each 0–2. The smaller applies and zero disables research. Private chat has no provider tool calls. One local dispatch supplies evidence.
- Each attempt reserves input, maximum output and any permitted searches before transmission. Costs round up per request to whole cents. For example, 20,000 input and 1,500 output tokens with one search reserve 3¢ on GPT-4.1 mini. Valid usage totals reconcile once after a completed conversational response. Uncertain attempts retain the hold. Search content allowances remain conservative. The legacy and diagnostic paths retain their reservations.
- The SQLite ledger shares the same cap across sessions using that file (1–10,000 cents, default 1,000). Duplicate request IDs are refused. Limits are 10 attempts per session and 60 per database in a rolling minute. Diagnostics show estimated reserved or spent and remaining cents. **OpenAI billing is authoritative.** Local files can reset on restart or redeploy. Separate instances may have separate ledgers. Monitor project usage, configure provider alerts or limits where available, and review cost assumptions when prices change.

## Troubleshooting

Open **Assistant settings & diagnostics**. Share only the failure category, HTTP code and validated request ID when available. Never share raw requests, responses or Secrets.

| Indicator | Check |
| --- | --- |
| Offline or restricted mode | Owner flags, key presence, supported model, integer limits, environment overrides and viewer preference |
| Usage limit | Remaining local cap and rolling limits. Wait a minute for a rate limit. Never reset a ledger to bypass the cap. |
| SQLite error | Existing writable parent directory, valid database and lock availability. A failed reservation stops submission. |
| 400 / 404 | Model availability, tool support, filters and request schema. The optional diagnostic uses strict structured output. |
| 401 / 403 | Project key and endpoint or model permissions |
| 429 | Quota or temporary rate limit. A recognized provider error code distinguishes these cases. Check credits and usage. |
| 5xx, network, timeout or TLS | Provider status, outbound HTTPS to `api.openai.com`, proxy and certificate trust. Keep certificate verification on. |
| JSON, interrupted, unsupported or rejected output | The app only displays a complete validated reply. Unsupported figures or carrier choices, malformed links or missing web annotations can cause local fallback. |

There is no automatic retry. A new question can attempt recovery after 20 seconds, or 60 seconds for a local limit. For a separately approved smoke test, use fictional data, one ordinary prompt and, only if approved, one public policy prompt. Compare with the dashboard and open the citations. Check provider usage and stop at the authorized test limit. CI uses mocks and cannot verify a hosted project or live citations.

[Implementation and verification](OPENAI_EXPLANATIONS_PLAN.md)
