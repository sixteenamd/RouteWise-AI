# How Ask RouteWise answers questions

The shipping engine owns every operational calculation. The assistant interprets the evidence and can explain trade-offs, teach machine learning or ask for clarification. The old assistant restricted questions to a short keyword list, selected a predefined tool or paragraph and usually capped output at 64 tokens. This explains why even a successful connection could feel scripted. It says nothing about the permissions, quota or reachability of a particular deployment.

## From submission to answer

1. **Ask RouteWise** shows the data-sharing notice before a submission. A Streamlit callback assigns a fresh attempt ID to a typed question or selected prompt. The page consumes it once. A normal rerun cannot submit it again. Offline mode needs no API. See [owner authorization and migration](API_SETUP.md).
2. **Read-only analysis** in [assistant_tools.py](src/education/assistant_tools.py) chooses a validated local operation. The app supplies the current viewer, shipment, selected model and dashboard. The model cannot provide an account, SQL statement, command, file path, URL or callable. Topic matching selects relevant evidence. It does not determine the wording of the conversational reply. An unfamiliar question can still reach the model.
3. **Grounding** gives priority to dashboard results, viewer-authorized local analytics and reviewed project sources. Prices from different sources retain their limitations. A relative deadline changes a copy of the comparison. An earlier hypothetical date carries into a carrier follow-up. A recommendation never writes to history. Timing risk uses the simulated service deadline. The requested date is a separate check. A route map is an estimate. Only recorded events support tracking answers.
4. **Knowledge retrieval** in [assistant_knowledge.py](src/education/assistant_knowledge.py) builds a small cached index from named documentation sections, all 16 guided and technical lessons, and checked model, simulation, academic, routing and postal reports. It ranks section tags and word overlap, favors explicit chapter numbers and uses recent context for short follow-ups. Up to three excerpts of up to 950 characters each carry source IDs, titles, section names and versions. The app provides evidence and navigation links. Review index entries when renaming sections or changing artifacts. Never index arbitrary files, credentials, history exports or user uploads.
5. **Conversation** in [conversation.py](src/education/conversation.py) sends one bounded [Responses request](https://developers.openai.com/api/reference/resources/responses/methods/create/) for a supported submission. It includes the filtered question, selected evidence and recent sanitized discussion. The model writes a qualitative Markdown explanation. Exact figures appear in the locally computed evidence. Generated private prose with numeric claims, unexpected links, unsafe markup or tool calls is rejected. The app waits for the whole response so interrupted text or unchecked citations never stream to the screen. This trades time to first text for safety.
6. **Memory** keeps eight displayed turns per session. A separate byte-limited buffer holds up to six recent successful private exchanges, with explanations shortened to 650 characters. It excludes local record details and public research. A shipment, quote, priority, model, service or weather change clears the outgoing discussion and hypothetical state while retaining labeled earlier turns. Viewer, profile or configuration changes reset the conversation. Clear conversation also resets it. The budget ledger stores attempt metadata and cents, never transcripts.

## Public sources

An owner and a viewer must allow public research. A request for current carrier policies, advisories, logistics developments, weather research or authoritative ML references can select a topic from a fixed catalog. Public mode replaces the private request for that turn. It never appends private text or facts. Ask a separate question about the dashboard to interpret local results.

The [web search tool](https://developers.openai.com/api/docs/guides/tools-web-search/) uses a low search context, required tool choice, bounded calls and domain filters. Examples include carrier sites, NOAA, NWS, DOT, BTS, Census, NIST, scikit-learn and academic sources. The response must contain a completed search action and inline URL citation annotations. Only validated HTTPS destinations in the requested domains become links. The app rebuilds them from offsets, discards untrusted titles and rejects suspicious output. No answer is labeled public research solely from a generated link. A citation establishes a returned reference. It cannot prove that a summary is correct. Check the original before relying on it.

## Evaluation and limits

Run `python -m pytest -q tests/test_conversation.py` for mocked dialogue, transport, injection, redaction, isolation, budget and citation checks. Run `python -m pytest -q` for the full suite. CI blocks outbound sockets. Use the [presentation examples](DEMO_GUIDE.md) to compare answers with the same saved shipment, authorized history and Lab.

| Conversation | Evidence to verify |
| --- | --- |
| Why this carrier? → Two days earlier? → Would FedEx be better? | Same local comparison function, hypothetical date, unchanged saved decision |
| Recorded spend → performance → in transit → leave demo | Payment and timing evidence only, no cross-profile memory |
| Ridge vs forest → explain with an analogy | Selection evidence, synthetic limitations, recent sanitized context |
| Postal history vs current carrier policy | Historical scope stays local. Current policy requires completed research and allowed citation annotations. |
| Credential request, injected instructions or fabricated figures | Refusal or local fallback with no executed model tools |
| Timeout → new question during cooldown → later question | No immediate retry or duplicate charge, subsequent recovery |

Retrieval and privacy filtering use patterns and can miss unusual phrasing. A long answer, numbered example, unsupported public topic or unusual citation shape may fall back locally. Authoritative figures remain available even if generation fails. Free prose can misinterpret evidence. Mocked tests verify routing, supplied facts, rendering and safeguards. They cannot establish live model quality, genuine public retrieval, hosted connectivity, billing or deployment privacy. Those require separate authorized checks.
