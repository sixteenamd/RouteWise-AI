# RouteWise AI presentation walkthrough

**Thursday, December 10, 2026** · Summit Goods Co. is a fictional Southern California online retailer. Allow about six minutes for the complete walkthrough.

## Before the session

- Open the reviewed build and check all five sidebar pages. The original logo and light theme identify the application. Compare prices from their labeled public evidence and review the estimate disclosure.
- On **My Shipments → Demo Mode**, choose **Load Demo History**. A fresh profile has 248 records, including 240 completed June–November shipments, six December shipments in transit, and two planned December shipments. There are 246 fictional recorded payments totaling $12,869.87. Opening the demo puts ordinary shipment state aside.
- For a no-spend rehearsal, confirm offline mode before submitting a question or selecting a prompt. With [owner-authorized conversation](API_SETUP.md), the first eligible question automatically contacts OpenAI. AI ready means configured. AI connected confirms a successful request.

## Show the shipment

1. In **Shipment Planner**, choose **Business** and use origin 90210, destination 80202, 8 lb, and 14 × 10 × 8 in. Set **Shipping date** to December 10, 2026, **Deliver by** to December 14, and **Shipping priority** to Balanced. Click **Analyze My Shipment** once.
2. The December 14 request has **No likely match**. FedEx 2Day is the closest modeled alternative and its window is December 10–15. The fixed example still has no likely match when moved to December 12. Change only the date to **December 15** to demonstrate FedEx 2Day becoming eligible for Balanced. Select **Fastest** to show the same service with an uncertain December 12 assessment and a likely December 15 assessment. At **December 16**, Cheapest identifies USPS Ground Advantage within USPS published retail postage. That scope does not establish an overall cross-carrier cheapest service.
3. Open **Compare All Services** and choose another carrier to demonstrate its selected service and modeled arrival window. The origin and destination weather cards precede the map. Use a marker or warning to inspect its official information. Live NWS forecasts and observed radar are distinct from the modeled snowstorm chart. If a service is unavailable, show the geographic map and the modeled scenario chart, and explain which feed is unavailable.
4. Save a decision. Open **My Shipments** and see the profile increase to 249 shipments. Filters can isolate Colorado or the delivery and prediction chart group. Compare recorded spend, delivery performance and original modeled transit.
5. In **Tracking**, select **UPS · ending 0241**, a fictional Denver shipment. In **Delivery timestamp in destination local time** enter **2026-12-08T10:42:00-07:00** and click **Mark as Delivered**. The timestamp is after the recorded December 4 acceptance. Return to **Overview** and confirm the completed count changes from 240 to 241. The recorded delivery missed the December 7 customer deadline. The original estimate and interval remain visible. Any figures in this profile are fictional.

## Ask RouteWise

- “Why did you recommend this carrier for my current shipment?” should explain the selected preference and deadline assessment from the dashboard.
- “How much did I spend on shipping last month?” should report $1,547.33 across 40 fictional November 2026 payments. Totals reflect the currently loaded profile.
- “What did I pay the last time I sent a similar package to Denver?” should return the most recent paid match for the route and package size, with the number of comparable paid records.
- “How can I reduce my shipping costs without sacrificing delivery performance?” should show evidence coverage and any supported flexible-deadline comparisons.
- “How accurate have RouteWise’s delivery predictions been?” should report original prediction error using timestamped fictional deliveries. It is a demonstration of the calculation.

- Follow up on a recommendation with “What if I needed it two days earlier?” and “Would FedEx be a better option?” Check the hypothetical date and verify the dashboard stayed unchanged.
- Ask “Why was Ridge selected?” and “Explain that with an analogy.” Compare the selection evidence with the Lab. Show **Clear conversation**.
- Only with separate web authorization and an agreed allowance, request current dimensional weight policies. Open a returned citation to confirm applicability. If no verified result appears, describe that limitation.

## Recovery

If an external service fails, keep the demo loaded and use the offline assistant and scenario analysis. For a clean restart, choose **Reset Demo History**, then repeat the shipment entry. **Exit Demo Mode** restores your ordinary session context. Saved screenshots represent the rehearsal, not current alerts or carrier measurements. The fictional history cannot enter the ordinary observed-shipment export.

## Machine Learning Lab

From **Delivery Dashboard → Shipping decision**, choose a service and weather
scenario. Expand **How RouteWise Calculates This** and select **Explore the
Machine Learning Lab**. Compare the two arrival windows and switch to Random
forest. Select **Return to Delivery Dashboard** to show that the decision
still uses Ridge and the original service and scenario remain selected.

For a standalone demonstration, open **Machine Learning Lab** directly and
choose **Explore the Curriculum**. In **13. Stress the forecast**, compare coverage
and average precision, then inspect calibration. Ask why a higher ranking
score might coexist with underestimated staffing needs. In **Run a complete
project**, choose a benchmark before fitting. Finalize only after reviewing
validation results. [Instructor guide](MACHINE_LEARNING_LAB.md)
