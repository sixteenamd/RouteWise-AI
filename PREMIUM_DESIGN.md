# RouteWise experience design

## Public interface review

The review used the public product UI and examples. Google Flights results were opened from the public landing page. Stripe patterns came from its public documentation and product examples.

| Source | Observed pattern | Why it helps | RouteWise implementation and feasibility |
| --- | --- | --- | --- |
| [Google Flights](https://www.google.com/travel/flights) | Best and Cheapest sit above a persistent result set | Changing intent feels like comparing the same trip | Native preference chips keep the shipment and quotes in session and rerank immediately. Feasible. |
| [Google Flights](https://www.google.com/travel/flights) | Route endpoints share a single visual group | The user can confirm what was searched at a glance | The recommendation shows both ZIPs, state codes, package weight and ship date. Feasible with CSS and semantic text. |
| [Google Flights](https://www.google.com/travel/flights) | Date grid and price graph are secondary exploration tools | The first screen can focus on the decision | One hoverable Altair chart switches between modeled duration and delay risk, with a separate keyboard-friendly scenario picker. Feasible. |
| [AfterShip Tracking](https://www.aftership.com/tracking) | Branded tracking preview foregrounds delivery status | The user sees progress before digging into event details | A vertical list presents saved statuses with timestamps and provenance. Feasible with the existing event store. |
| [AfterShip Tracking](https://www.aftership.com/tracking) | Its order visibility example combines filtering with detail | The relevant shipment is easy to find without losing context | Searchable history rows show destination, status and cost; a native detail panel keeps edits available. Feasible. |
| [Linear](https://linear.app/) | The public project preview groups navigation, content and activity by role | Small tools do not compete with the main task | A low-contrast sidebar and small section headings support the dashboard, with research and methodology out of the way. Feasible. |
| [Linear](https://linear.app/) | Activity and state cues use restrained emphasis | A selected item reads clearly without a wall of colored boxes | A teal outline and explicit Selected button distinguish the active carrier. Focus rings remain visible. Feasible with native widgets and CSS. |
| [Stripe Web Dashboard](https://docs.stripe.com/dashboard/basics) | Home summarizes activity and transactions provide filters and detail | Business owners can start with totals and drill down | My Shipments separates key metrics, recent history and a chart picker. Feasible with existing analytics. |
| [Stripe Payments](https://stripe.com/payments) | Insights are organized around distinct business questions | One chart can answer one question cleanly | The trends panel shows the selected metric with coverage labels. Feasible with Altair and recorded evidence. |
| [Shopify Shipping](https://www.shopify.com/shipping) | Compare rates and smart recommendations are surfaced within one shipping workflow | An everyday shipper can choose a service without leaving the task | Carrier cards, weather, and Save shipment decision share the same active service. Feasible with existing Streamlit state. |

## Visual direction

A warm canvas, white surfaces, deep navy and teal form the base. Blue marks focus and actions, and amber is reserved for cautions. The recommendation uses a navy-to-teal surface with an original abstract route line. The existing RouteWise wordmark and icon stay in use. Carrier names use typographic identifiers. Controls use native labels, with light borders, 12–22 px corner radii, keyboard outlines and small transitions. Reduced-motion preferences disable transitions. Long rows collapse to one column on phones.

## Before and after

The previous dashboard opened with educational context, then displayed results in tables and separate weather charts. The new dashboard opens with the recommendation, its price scope, and four key metrics. Carrier details and the complete service table open on demand. The weather explorer shows one measure at a time, while current National Weather Service information stays in its own section. My Shipments highlights recent recorded activity and lets users switch the trend chart without changing their history filters.

## Review workflow

Analyze 90210 → 80202 with an 8 lb, 14 × 10 × 8 in parcel. Switch all three preferences. Explore another carrier and service, switch the weather chart measure, choose a scenario, and save. Open Ask RouteWise from the results and check My Shipments. Add test-only reported tracking events to verify the timeline and source labels. Inspect the design at 1440, 1280 and 390 px.
