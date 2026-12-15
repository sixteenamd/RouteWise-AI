# RouteWise AI academic submission

The submission contains a 120,000-row generated shipment dataset with its original cohort assignments, pricing fields and delivery outcomes. The v3 extension adds independently generated customer deadline offsets, evidence-based synthetic outcomes and interval-based feasibility. The packaging script compares the approved v2 content digest and checks every original cell against v3.

| Evidence | What it measures | Where to read it |
| --- | --- | --- |
| Published retail cells | Agreement with independently read prices for documented test zones and assumptions | pricing-audit.json, pricing-audit-cases.csv and [pricing methodology](PRECISION_PRICING.md) |
| Synthetic generated outcomes | Holdout and stress-test model behavior. The active model is unchanged | active-model-evaluation.json, manifest.json and [simulation evaluation](US_SIMULATION.md) |
| Synthetic customer deadlines | Holdout counts by requested window. There is no customer-deadline probability model | [v3 data dictionary and deadline evaluation](DELIVERY_DEADLINES.md) |
| Observed parcel outcomes | Permissioned user-reported acceptance and delivery timestamps, available for future review and validation | [U.S. prediction data contract](US_PREDICTION.md) |
| Fictional Summit Goods Co. timeline | A presentation of dashboard, tracking and feedback behavior | Separate demo ZIP and [demo guide](DEMO_GUIDE.md) in the repository |

The academic archive contains the full compressed CSV, a sample, both manifests, source reference tables, pricing and model evaluation, and the generator entry points. Read the [hybrid dataset dictionary](HYBRID_SHIPPING_DATA.md) and [public-data provenance](PUBLIC_SHIPPING_DATA.md) alongside the deadline fields. Public carrier files with uncertain redistribution terms are linked rather than bundled. The academic training dataset and fictional demo archive are delivered separately.

## Reproduce

From a checkout of the reviewed branch, install the project requirements in a Python 3.12 environment and run:

    python -m scripts.package_academic_submission --output artifacts/submission

The packaging workflow uses the same command. Open the private repository’s **Actions → Academic submission artifacts → the review run → Artifacts**. Download each ZIP separately. GitHub requires repository access and applies its configured retention period, requested as 90 days. Download an institutional copy for longer retention. The generated data in the workspace is also available during development.

## Future observed-data development

My Shipments can export completed acceptance and delivery timestamp pairs after the viewer explicitly confirms permission to share them. It excludes demo records, tracking identifiers and ZIPs. An outcome is known no earlier than the recorded or export timestamp available to the pipeline. The export does not infer an original carrier promise date or when it was known. Retraining or validation would require provenance review, consent, event quality checks, chronological splits, and independent real-world testing. No active model learns automatically from saved outcomes.

## Machine Learning Lab

The fifth Streamlit page, **Machine Learning Lab**, can be used independently
of the archives. The explorer includes 800 sampled academic v2 scenarios.
Training exercises use a separate practice seed. Open **Explore the Curriculum**
and choose chapter 16 for the downloadable practice report. **Research dashboard**
separates the active results, expanded evaluation and experimental refit.
**Technical methodology and sources** links to the supporting evidence. See the
[lab and evidence guide](MACHINE_LEARNING_LAB.md) for instructions.
