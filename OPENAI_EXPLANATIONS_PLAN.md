# Optional OpenAI explanations

The local scikit-learn pipelines own all estimates. Display their structured output directly in Streamlit, including model version, target, cohort, and limitations. Treat the delay experiment as exploratory until it passes calibration and baseline checks. The explanation feature is a separately approved opt-in. It is disabled by default and never runs during training, inference, CI, or ordinary page rendering.

- Use the official Python SDK and Responses API from a small server-side adapter with an injectable client. Keep its optional dependency outside the training and inference requirements. Read `OPENAI_API_KEY` only from `st.secrets` when explanations are enabled. Never log the key, commit secrets, or forward credentials to the browser. Use the university-approved project and model only after confirming authorization and usage limits.
- Send a versioned payload of already-computed model outputs, units, applicable metrics, dates and cohort caveats, plus a bounded question. Exclude raw addresses, identifiers and order records. Request `store=False` and review institutional data handling requirements. Treat user input as untrusted. Give the assistant no tools and no prediction authority. Keep numeric estimates in the app-rendered panel and render explanations as labeled commentary. Reject or fall back on responses that assert new estimates, quotes, guarantees, or unsupported feature attributions. Do not present association as causation.
- On explicit submission, enforce a proposed maximum of 5 requests per minute and 20 per session, 500 input characters per question, a bounded context and 250 output tokens. Session limits can be reset. Before enabling a shared deployment, require a server-enforced shared request/token allowance with atomic reservations and a global disable switch. Use an owner-selected allowance and fail closed if it cannot be enforced. Treat usage alerts as monitoring, since they may not stop spending. A proposed 10-second timeout and disabled automatic retries bound each interactive request.
- Missing secrets, disabled feature, or exhausted allowance should show the local explanation and leave predictions accessible. Handle authentication errors, provider limits, timeout/network failures, and refusals with sanitized feedback. Keep logs limited to aggregate usage and error categories.
- Test with a mocked SDK and injected secret/configuration, clock, and quota store. Cover missing key, flag off, payload scrubbing, valid response, unsupported or empty output, timeout, authentication failure, 429, cap enforcement and reruns without repeat requests. Test that training and inference continue without OpenAI installed or configured. No test should make an external request.

[OpenAI Responses API](https://platform.openai.com/docs/api-reference/responses/create) · [Streamlit secrets](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management)

## Phase 4 review branch

The prototype uses Python's standard HTTPS client against the official Responses API. Model output selects one of four explanation topics. Streamlit renders the matching trusted local text and numbers. No provider prose is shown and no prediction values or order fields are sent. Questions are sent only on explicit submission. The app reads the duration demo's session-state contract when that separate PR is integrated.

Keep this disabled until the owner explicitly approves live calls. Set the root `OPENAI_API_KEY` and the following settings in Streamlit Secrets only. Use a model ID explicitly approved by the university and supported by structured outputs.

```toml
[olist_explanations]
enabled = false
model = ""
approved_models = []
process_requests = 20
```

The reviewed prototype caps attempts at 20 per session, 5 per minute per process, and the configured lifetime per process (1–100). The atomic process limiter counts network failures, with no automatic retries. Process restarts and replicas each get their own quota. Before enabling it on a shared deployment, provide a durable shared quota or a provider-enforced hard cap. Keep the shared deployment disabled until that safeguard and university authorization are confirmed. Treat provider budget alerts as monitoring.
