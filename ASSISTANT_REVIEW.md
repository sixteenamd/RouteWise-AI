# Ask RouteWise review

See [Conversational analytics](CONVERSATIONAL_ANALYTICS.md) for the later payment-routing failure, two-step protocol and acceptance results.

## Why the redirect appeared

In the implementation merged by PR #54, the deadline operation returned immediately if either the shipment or its cached dashboard result was absent. The chat page discarded a stale result but had no way to recompute it. It also forgot an unresolved date shift. A separate response check rejected any digit, so a valid date or model score could discard a useful online answer. Local guidance could appear alongside a successful answer as well.

The redirect alone cannot identify the hosted cause. Check the deployed commit, owner conversation setting, per-turn label and sanitized diagnostics. A working key does not prove that the owner enabled conversational sharing, that a particular response passed verification or that research is available.

## Before and after

**Question** — “What happens if I need delivery two days earlier?”

**Before** — “Analyze your shipment in Shipment Planner to compare customer deadlines.”

**Now, without a shipment** — “Moving the deadline earlier leaves less buffer. A ground service that looked safe may now straddle the deadline. Compare its latest modeled arrival with expedited options before paying more. Shipping sooner can also help.” The assistant asks for the original deadline, ZIP pair, weight, dimensions and shipping date. With a saved shipment missing only its deadline, it asks for that date alone.

**Continue in chat** — “90210 to 80202, 8 lb, 14 x 10 x 8 inches, shipping 2027-02-10. Original deadline 2027-02-16. Balanced.”

The assistant compares February 16 and February 14 with the same parcel. These are dates for a reproducible demonstration. Substitute future dates if necessary. A subsequent “Would FedEx be a better option?” keeps February 14. “What if money were no concern?” switches the experiment to Fastest. “Reset scenario” restores the saved context. No shipment or quote is saved by chat.

**Teaching example** — “Explain prediction intervals using a simple example.” An illustrative 3-day estimate with a 1-day margin gives a 2–4 day interval. A 4-day delivery falls inside it. A 5-day delivery falls outside. Coverage is an aggregate property. No delivery commitment follows from it.

## Interpretation and safeguards

- The owner-authorized model interprets the filtered question and prior turns. It can explain the recommendation, consider alternatives and select applicable local evidence for the answer. A failed or unverified response leaves an explicitly labeled local answer.
- Enter weight in pounds or ounces, dimensions in inches and dates as YYYY-MM-DD. For an unresolved ZIP, use “origin state CA” or “destination state CO” with the correct state code. The local parser handles common forms. If phrasing is ambiguous, restate the fields with labels. No address, tracking number or private account information is needed.
- Compare modeled arrival intervals with the requested date. Service risk concerns a different simulated deadline. Commercial eligibility and carrier guarantees cannot be inferred from the simulation. Confirm real terms independently.
- Grounding uses typed references and limited exact numeric forms. This can reject an otherwise useful paraphrase. Free text can still misinterpret evidence. The user should inspect the calculation details before acting.
- Public research is a separate, owner-authorized capability. It uses approved public topics and requires completed retrieval and validated citation annotations. The private chat calculation does not send an address or shipment record to public search.

## Verification

The tests in [test_assistant_advisor.py](tests/test_assistant_advisor.py) exercise the requested questions both with no shipment and with a saved parcel lacking a dashboard result. They use the reviewed local estimator and comparison functions. The OpenAI response and citation transports are simulated. The suite also checks recovery, scope, stale evidence, typed claims and rejected claims. [Owner setup and privacy](API_SETUP.md) · [How evidence is selected](OPENAI_EXPLANATIONS_PLAN.md)

### Browser walkthrough

These are local Streamlit screenshots with a **mock OpenAI transport**. The labels show which rendering path was exercised. The surrounding prose was supplied by the test harness. The dates, candidates, prices and model outputs come from the real local comparison code running on a demonstration parcel with synthetic predictions. The chat display masks ZIPs and date-like identifiers.

For the February 10 example above, all six service windows ended by February 16. Three ended by February 14. FedEx 2Day still led for Balanced. Its modeled window ended on the revised deadline, leaving no buffer. FedEx Ground's ended a day later. Comparable prices were incomplete, so the ranking excluded price. Neither the educational price range nor the simulated service risk establishes a live quote, guarantee or probability of missing February 14.

1. [Starting without a shipment](docs/assistant/deadline-1440.png)
2. [Supplying the missing details and recalculating](docs/assistant/comparison-1440.png)
3. [Comparing FedEx alternatives](docs/assistant/alternative-1280.png)
4. [Explaining prediction intervals on mobile](docs/assistant/teaching-390.png)

![Mock conversation with calculated local results](docs/assistant/comparison-1440.png)

Local Chromium exercised these turns at 1440, 1280 and 390 pixels. The review checked that each response rendered without a Streamlit exception, unexpected fallback or document overflow. The dashboard comparison check covered 108 combinations of shipment, preference, requested date and quote availability. The serialized results matched the pre-change reference exactly.

### Still requires owner verification

The hosted revision, Secrets, live conversation quality, real web search citations and account limits have not been tested here. After review and separate spending approval, follow [the owner guide](API_SETUP.md). Start with a demonstration parcel, check the per-turn label and compare the dates with the dashboard. Public research requires its own authorization. No connection test is required in approved conversational mode.
