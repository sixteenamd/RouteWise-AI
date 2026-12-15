# U.S. Delivery Simulation Lab

**Synthetic-data simulation — not a validated real-world forecast.** Find the lab under **Machine Learning Lab → U.S. Delivery Simulation Lab**. It compares two hypothetical weather scenarios for the same parcel and displays duration, a nominal 90% interval, and the probability of missing the simulated deadline, all conditional on delivery. This earlier study uses `models/us_simulation`. For the current dashboard’s public-profile bundle, see [Prediction workflow](PREDICTION_WORKFLOW.md).

## Simulator assumptions

- Seed **4219**. The default run generates **16,000** records in four equally sized chronological cohorts. It also generates **4,000** independent stress scenarios with seed **4220**. Carrier/service categories and each origin/destination state are sampled uniformly. Twelve states are represented. This is a design distribution for experimenting with the software and carries no information about actual shipping volumes.
- Six fictional service profiles use USPS Ground Advantage and Priority Mail, UPS Ground and 2nd Day Air, and FedEx Ground and 2Day names. Planned deadlines apply one or two base service days plus a distance adjustment for ground and Priority Mail, then a hypothetical delivery cutoff at 23:00 UTC. Carrier acceptance is at 16:00 UTC on a simulated service day, with the deadline recorded 30 minutes earlier. These rules approximate broad service categories and have no official status. [USPS Ground Advantage](https://faq.usps.com/s/article/USPS-Ground-Advantage) · [UPS Ground](https://www.ups.com/us/en/support/shipping-support/shipping-services/domestic/ups-ground) · [FedEx Ground](https://www.fedex.com/en-us/shipping/ground.html) · [FedEx 2Day](https://www.fedex.com/en-us/shipping/2-day-shipping.html)
- The distance feature uses great-circle mileage between rounded state-capital reference points, multiplied by 1.18. An intrastate trip is set to 60 miles. Packages use a clipped lognormal weight (log-location 3.7, log-scale 0.9, 4–320 oz) and independent triangular dimensions (minimum 4, mode 8, maximum 24 in). Heavy/large packages add 0.45 modeled service days. [Census geographic reference](https://www.census.gov/geographies/reference-files/time-series/geo/gazetteer-files.html)
- The synthetic calendar uses weekdays and a USPS Saturday assumption. Federal holidays close all simulated services. Within two days of a holiday and during the late-November/December peak, each applicable rule adds 0.42 modeled service days. Actual carrier calendars and cutoffs vary. [Federal holiday schedule](https://www.opm.gov/policy-data-oversight/pay-leave/federal-holidays/)
- The simulator draws clear weather, snowstorms, heavy rain, extreme temperatures, strong winds, or severe regional disruption from season-weighted categories. Weather is assumed known at the simulated cutoff and adds 0, 1.25, 0.65, 0.55, 0.8 or 2.1 service days before discretization. Snow is weighted more heavily in winter and extreme temperatures more heavily in summer. These weights and delays are assumptions. The lab uses no measured or archived NOAA data. Real shipment evaluation can still use the separate point-in-time NOAA interface in PR #19. [National Weather Service hazards](https://www.weather.gov/safety/) · [Real-data intake guide](US_PREDICTION.md)
- Realized synthetic transit adds normal variation (standard deviation 0.64 service days) and a gamma delay (shape 2, scale 0.65) with probability 9%. Simulated delivery is allocated to a service day with a 16:00–22:00 UTC completion hour. The default unresolved probability is 4%, of which one quarter is classified as undelivered and the rest censored. These cases are retained by intake and excluded from the supervised delivered cohort. IDs are generated UUIDs without any personal information.

## Synthetic evaluation

The 2022 cohort fits the estimators, 2023 calibrates the duration residual interval and the logistic probabilities, 2024 selects Ridge or random forest by MAE, and 2025 is the chronological holdout. Outcome availability at each applicable cutoff is enforced. The intake accepted all 16,000 rows, including 15,402 delivered, 116 undelivered, and 482 censored. Both objectives used 3,853 fit, 3,845 calibration, and 3,851 holdout deliveries. The classifiers condition on completed simulated deliveries with an original synthetic deadline.

| Evaluation on generated parcels | Duration MAE (days) | Duration RMSE (days) | Nominal 90% interval coverage | Delay Brier | Delay average precision |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2025 constant baselines | 1.745 | 2.098 | — | 0.190 | 0.254 |
| 2025 Ridge and calibrated logistic, weather supplied | 0.919 | 1.270 | 89.6% | 0.142 | 0.631 |
| 2025 same designs without weather | 1.032 | 1.435 | 89.8% | 0.183 | 0.361 |
| Shifted 2025 scenarios, unchanged models | 2.486 | 2.983 | 48.1% | 0.502 | 0.948 |

On the 2024 selection cohort, Ridge MAE was 0.878 days and random forest MAE was 0.920. The forest's final holdout MAE was 0.952 days. The logistic calibrator produced essentially the same final Brier score as the raw classifier. The manifest retains reliability bins, fixed-threshold precision/recall, baselines and grouped permutation results. The stress scenario increases the weather effect by 80%, adds 1.4 latent service days, and raises the chance of a random disruption to 24%. Delay risk on this cohort has **worse Brier score than the original-prevalence baseline (0.496)**. Average precision rises alongside late prevalence, while probabilities become much less reliable. Weather helped on the base holdout because the simulator explicitly uses the weather scenario in generating outcomes.

## Reproduce and review

```sh
python -m pip install -r requirements.txt
OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 python -m src.us_simulation.train /tmp/routewise-synthetic-bundle
```

Pass `--config path/to/overrides.json` to set `seed`, `rows_per_period`, `weather_scale`, `disruption_probability`, `fixed_slowdown_days`, or `unresolved_probability`. The script validates canonical records with PR #19, reuses its chronological training and scoring, and writes aggregate metrics and the synthetic models. It keeps raw generated rows in memory. The seed reproduces the input records with the same dependencies. Compare numerical results with floating-point tolerance across environments. Serialized bundles may have different hashes after regeneration. The app loads the reviewed bundled files from `models/us_simulation` and verifies both the manifest and artifact digests. Updating the bundled demonstration requires reviewing the new contents and updating the pinned manifest digest.

Keep future partner data, evaluation and artifacts in the real-data workflow. Validate event provenance and observation cutoffs, assess unresolved cases, and evaluate geographically and temporally representative holdouts before any operational release. The lab's synthetic interval and delay probability provide no evidence about real carrier performance.
