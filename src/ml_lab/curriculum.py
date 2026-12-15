"""The project examples use repository sources. General methods are supplemental."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Lesson:
    title: str
    goal: str
    guide: str
    technical: str
    source: str
    question: str
    choices: tuple[str, str, str]
    correct: int
    takeaway: str


LESSONS = (
    Lesson("From a decision to a model", "Turn a shipping decision into two measurable questions.",
           "A shop wants fewer missed gifts at an affordable cost. The business problem is choosing a service. "
           "The modeling problem is estimating days and miss risk from information available at handoff. "
           "A feature is an input like weight. A target is the answer learned later. A rule turns predictions "
           "into a choice. MAE measures model error. Spending and successful deliveries measure business results.",
           "Define the decision, collect evidence, prepare features, fit candidates, validate, deploy and monitor. "
           "Regression estimates a quantity. Classification scores an event. Optimization seeks the best feasible "
           "decision under constraints. RouteWise uses deterministic comparisons, descriptive summaries and optional "
           "generative language alongside the two estimators. Each has a different source of error.",
           "src/education/prediction.py", "Which goal measures business success?",
           ("Lower training loss", "More orders delivered by the requested date", "More input columns"), 1,
           "Measure success at the decision level. A smaller model error alone cannot prove customer benefit."),
    Lesson("Where the data comes from", "Trace a generated observation from source to label.",
           "A parcel table is structured. A support email is unstructured. Weight is continuous, a count is "
           "discrete, and a service code is categorical even if it contains digits. Primary data comes directly "
           "from an activity you record. Secondary data comes from existing sources such as carrier publications.",
           "An audit found 10,999 e-commerce rows without shipment dates or original commitments. An invitation-only "
           "van trip competition measured a different journey. Amazon routing studies stop order. None supplied "
           "the required U.S. parcel labels. Uniformly sampled states and services can underrepresent high-volume "
           "lanes. A larger simulated sample reduces sampling noise while retaining the same assumptions.",
           "US_KAGGLE_DATASETS.md", "Do NOAA summaries turn generated delivery dates into observations?",
           ("Yes, in large samples", "Only during storms", "No, the simulator still makes the outcomes"), 2,
           "Check provenance, permission and population coverage before treating a label as evidence."),
    Lesson("Clean a shipment table", "Decide which problems can be repaired safely.",
           "A shipping clock needs a start and an end. Missing delivery may mean the observation period ended "
           "too soon. Filling that label with zero creates instant deliveries. A heavy parcel may be genuine, "
           "so inspect its units and service limits before dropping it.",
           "Intake checks unique UUIDs, domestic regions, carrier/service pairs, status and time order. An explicit "
           "offset converts timestamps to UTC. A late observation stays outside its cohort even when delivery was "
           "earlier. Invalid optional measurements can become missing. A missing original promise affects eligibility "
           "for delay labels. Fitting a median before splitting leaks information from later parcels.",
           "src/us_prediction/ingest.py", "What should happen to a parcel still in transit at cutoff?",
           ("Keep it in the audit and exclude its unknown duration", "Assign the mean delivery time", "Mark it late"), 0,
           "Repair only verifiable errors and retain a count of unresolved outcomes to reveal selection bias."),
    Lesson("Explore patterns", "Compare typical shipments, spread and unusual observations.",
           "The mean shares the total evenly. The median is the middle value and resists a long tail. "
           "A right-skewed distribution has a tail toward larger values. Compare medians and frequencies before "
           "deciding where to investigate a costly delay.",
           "Sample variance divides summed squared deviations from the mean by n − 1. Standard deviation takes "
           "its square root. Q1 and Q3 enclose the middle half, whose width is the IQR. Boxplot fences extend "
           "1.5 IQR beyond the quartiles. Pearson correlation scales covariance by both standard deviations. "
           "A shared seasonal factor can move two variables together without a causal link.",
           "HYBRID_SHIPPING_DATA.md", "A large positive correlation establishes which finding?",
           ("Causation", "A linear association in the sample", "Carrier superiority"), 1,
           "Look at sample size and selection before interpreting relationships. These patterns reflect generated rules."),
    Lesson("Engineer model inputs", "Follow a shipment through the fitted preprocessing pipeline.",
           "Feature selection chooses useful fields. Extraction builds new ones, such as weekday from acceptance. "
           "A one-hot encoder makes a switch for each category so a code carries no artificial order. "
           "Scaling makes differences in ounces and miles comparable when penalizing weights.",
           "The duration model uses state proxies, calendar, planned time, weather indicators and parcel details. "
           "The risk model also receives hours to the service deadline. Correlated predictors can make coefficients "
           "unstable. Planned days and promise hours encode redundant information. Fit medians, missingness "
           "indicators, category vocabulary and scale on training rows only. Standardization uses z = (x − μ) / σ.",
           "src/us_simulation/simulator.py", "Why learn scaling from training data alone?",
           ("To remove every outlier", "To hide categorical columns", "To keep future distributions out of fitting"), 2,
           "At prediction time use only available fields and reuse the exact transformations learned during fitting."),
    Lesson("Split without leakage", "Build a fair evaluation timeline.",
           "Fit parameters on training rows, calibrate intervals or probabilities separately, choose candidates "
           "on validation rows and evaluate once on later cases. Random splits suit independent, exchangeable "
           "records. For a forecast, preserve time order so earlier decisions cannot see later outcomes.",
           "K-fold cross-validation rotates the validation fold and refits preprocessing each time. Stratification "
           "balances class shares. In time-aware validation an expanding past predicts the next block. Group repeat "
           "customers together where needed. Random future rows leak time context. A post-delivery field leaks the "
           "target. Scaling on every fold together leaks validation statistics.",
           "src/us_simulation/train.py", "Which cohort should drive candidate selection here?",
           ("2023 calibration", "2024 selection", "2025 holdout"), 1,
           "Repeatedly choosing models using test results turns that test set into another validation set."),
    Lesson("Predict delivery duration", "Fit a regression model and read its residuals.",
           "Simple linear regression fits a line. Multiple regression combines several inputs. The intercept is "
           "the prediction at zero encoded inputs, a coefficient is a fitted weight, and a residual is observed "
           "minus predicted. A median baseline tells the team how much forecasting adds over a single typical value.",
           "Ordinary least squares minimizes summed squared residuals. Ridge adds an L2 penalty on squared weights. "
           "Lasso adds L1 absolute weights and can zero some out. Elastic Net mixes both. Trees split into regions, "
           "forests average randomized trees, boosting fits successive corrections. Limited flexibility can cause "
           "high bias. Too much can fit noise and raise variance. Only Ridge and forest competed for dashboard duration.",
           "PREDICTION_WORKFLOW.md", "Why did the project select Ridge?",
           ("Lower 2024 validation MAE", "It always beats trees", "It fit every training point"), 0,
           "Choose using validation error, then look for systematic misses in the residuals."),
    Lesson("Classify a missed deadline", "Choose an alert threshold and see its tradeoffs.",
           "The binary event is delivery after the original simulated service deadline among observed deliveries. "
           "Logistic regression estimates a probability. A threshold turns it into an alert. More alerts may catch "
           "more misses but cost staff time. The customer’s Deliver by request is evaluated against an interval.",
           "Log odds log(p / (1 − p)) = b + wᵀx. The sigmoid 1 / (1 + exp(−z)) maps a score to probability. "
           "A threshold chooses a decision boundary. RouteWise calibrates scores with a second logistic fit. "
           "The sandbox also offers tree leaf frequencies and forest averages. Compare probability loss with "
           "a constant training late rate and examine minority recall even when accuracy is high.",
           "src/us_prediction/train.py", "A rule labels every order on time. What can high accuracy hide?",
           ("Perfect calibration", "High precision", "Zero recall for missed deadlines"), 2,
           "Evaluate event ranking, probability quality and decision costs separately."),
    Lesson("Choose a metric", "Match the score to the business cost of an error.",
           "Days, probabilities and dollars answer different questions. A miss of three days contributes three "
           "absolute error units or nine squared units. Squaring gives a large miss more influence. Think about "
           "whether occasional major misses or ordinary errors matter most to a customer.",
           "Compare like cohorts, targets and units. Baseline-relative error reduction is 100 × (1 − model / baseline) "
           "for positive baseline loss. A constant classifier ties every score, so its average precision equals the "
           "evaluation prevalence. Its Brier loss still depends on the training rate.",
           "models/us_simulation_public/results.json", "What does average precision summarize?",
           ("Percent correctly classified", "Precision across recall gains", "Average squared error"), 1,
           "Select metrics before examining the test set and keep business outcomes separate from model scores."),
    Lesson("Quantify uncertainty", "See what a wider interval buys and costs.",
           "A point estimate gives one duration. A confidence interval describes uncertainty about an estimated "
           "parameter such as a mean. A prediction interval targets individual future outcomes. A wider delivery "
           "window may cover more packages while making scheduling less precise.",
           "Split conformal prediction uses ranked absolute calibration residuals. Exchangeability requires "
           "calibration and future cases to be interchangeable under the sampling process. Temporal shift threatens "
           "that assumption. Marginal coverage averages over cases. Conditional coverage checks specific groups. "
           "Probability calibration asks whether a group scored near 0.2 actually misses about one time in five.",
           "src/us_prediction/train.py", "Does nominal 90% coverage guarantee 90% on every lane?",
           ("No, subgroup performance may differ", "Yes, by construction", "Only for premium services"), 0,
           "Check empirical coverage and width together, especially when conditions change."),
    Lesson("Tune a candidate", "Balance validation error against model complexity and cost.",
           "A parameter is learned, like a weight. A hyperparameter such as maximum depth sets a constraint "
           "before fitting. Compare several depths on the same validation data. Extra branches can memorize rare "
           "training cases and create unstable estimates.",
           "A grid enumerates settings. Randomized search samples a budgeted subset. With k folds, g settings "
           "require k × g fits. Check stability across seeds and periods before picking a marginal winner. "
           "Only two fixed candidates were compared for RouteWise duration. This practice grid is supplemental.",
           "src/us_simulation/train.py", "Which choice protects the final evaluation?",
           ("Check test error after each fit", "Choose on validation, then freeze", "Pick the deepest tree"), 1,
           "Large searches can overfit validation noise. Include cost and stability in selection."),
    Lesson("Diagnose a failure", "Recognize misleading wins and weak generalization.",
           "A low score on familiar data can hide a broken forecast. Too few examples, skewed sampling, missing "
           "features and an incorrect target can defeat an elaborate model. Predicting van trip time answers a "
           "different question from parcel delivery. Compare against a meaningful baseline before adding complexity.",
           "High bias can miss curvature. High variance makes a model sensitive to the training sample. Drift can "
           "change the input mix or the relationship between inputs and labels. Extrapolating beyond observed routes "
           "is risky. Inspect class balance, validation gaps, data quality and probability calibration by group.",
           "HYBRID_SHIPPING_DATA.md", "An almost perfect result appears after adding delivered_at. First check?",
           ("Add trees", "Publish it", "Investigate target leakage"), 2,
           "Test one failure mechanism at a time. Size alone cannot fix a mismatch between synthetic and real data."),
    Lesson("Stress the forecast", "Check what fails when the simulated environment changes.",
           "A surge can push many shipments past their deadlines. The model may still rank very risky cases "
           "above less risky ones while drastically underestimating the total number of misses. Staffing decisions "
           "need credible probabilities as well as a useful priority list.",
           "Compare average precision against event prevalence, reliability against the diagonal and Brier against "
           "the fixed training-rate forecast. Stress changes several mechanisms together, so this test cannot "
           "identify the effect of one disruption. A stress test probes robustness without forecasting actual storms.",
           "src/us_simulation/train.py", "How can average precision rise while probabilities get worse?",
           ("Misses become much more common", "Coverage improved", "Brier measures recall"), 0,
           "Check changing event rates and calibration before using ranking gains to justify a rollout."),
    Lesson("Explain a prediction", "Compare global evidence and local what-if scenarios.",
           "Global importance asks which information the model relies on across many rows. A local comparison "
           "asks how its output changes for one revised parcel. A Ridge coefficient weights a transformed column. "
           "Correlated features complicate any attempt to assign credit to a single input.",
           "Permutation shuffles a group while holding the fit fixed. Ablation refits after removing the group. "
           "Partial dependence averages predictions across rows while varying a feature, sometimes creating "
           "implausible combinations. This lab uses paired scenarios and grouped tests. Neither establishes causality.",
           "src/us_simulation/train.py", "What does a grouped permutation score measure?",
           ("Percent causal effect", "Change in error after shuffling", "Delivery guarantee"), 1,
           "Use model responses to generate hypotheses and seek independent evidence before changing operations."),
    Lesson("Deploy and monitor", "Plan a responsible release and feedback process.",
           "Serialization saves a fitted model for inference. Versioned code, fixed seeds, dependencies and input "
           "digests help reproduce a result. A release also needs review, automated checks and a way to withdraw "
           "a failing version. Logging decisions can bias future training toward services already recommended.",
           "Data drift changes input frequencies. Concept drift changes outcomes for comparable inputs. Compare "
           "frozen original predictions with permissioned outcomes by lane and time, including unresolved counts. "
           "Require independent validation and privacy review before retraining. Review optional AI disclosures "
           "and limit access to the minimum needed for the decision.",
           "ACADEMIC_SUBMISSION.md", "What happens when an outcome is saved?",
           ("The forest retrains", "The holdout expands automatically", "The original estimate can be audited"), 2,
           "Saving evidence supports review. Retraining and deployment require separate decisions."),
    Lesson("Run a complete project", "Make and defend a choice before opening the final sample.",
           "Choose whether a shop needs a duration forecast or a late-alert score. Inspect missingness and "
           "available features, compare a baseline with a candidate and decide how much error the shop can tolerate. "
           "Try a second configuration before committing to your choice.",
           "Here 2022–23 fit, 2024 validates and 2025 tests in chronological mode. Random mode reshuffles only "
           "the development pool. A preprocessing pipeline fits transformations inside training. This exercise "
           "uses a new seed and raw classifier scores. It omits production calibration, so report uncertainty and "
           "avoid claiming a particular level of interval coverage.",
           "src/ml_lab/experiments.py", "When should the held-out sample guide tuning?",
           ("Never during this study", "After every setting", "Only if scores are low"), 0,
           "Report your choice, benchmark, errors and limits together. A synthetic test supports learning only."),
)
