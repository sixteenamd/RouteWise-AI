# U.S. last-mile stop-sequence results

This model learns to imitate historical **multi-stop Amazon delivery routes**. The U.S. Shipment Planner still handles single-parcel inputs. Historical Olist remains a separate Brazilian duration demonstration. The routing model provides no USPS, UPS or FedEx price, parcel delivery time, or late-arrival probability.

## Release audit and evaluation integrity

The 2021 challenge release is available at no cost from the original public S3 bucket. It describes 2018 Amazon operations, with randomized identifiers and obfuscated geography. Attribute Amazon and Merchán et al. (2022). Use the release and the derived research examples under the source's CC BY-NC 4.0 terms. Keep raw downloads outside Git. [AWS data and license](https://registry.opendata.aws/amazon-last-mile-challenges/) · [Schema](https://github.com/MIT-CAVE/rc-cli/blob/main/templates/data_structures.md)

The registry says 3,072 evaluation routes. The supplied route file and official sequence file each contain 3,052 unique routes and their ID sets match exactly. No IDs overlap training. All stop sets and rank permutations match and start at a single depot. The benchmark therefore uses all 3,052 currently matched routes. The public description does not explain the 20-route difference. No missing routes are reconstructed or imputed. Training similarly contains 6,112 matched routes.

| Source file | SHA-256 |
| --- | --- |
| `route_data.json` | `da3a5d4e73b683d756111f0d9e6d3f20eb8e82adf7c89ee6ee0cb2239abd2f38` |
| `actual_sequences.json` | `3de44067242e8fa841d4b852db8809afaa23fe852e452ee4a2f54f0f0fb77e3c` |
| `eval_route_data.json` | `dfd8a198b9df5e3b194d3a268f6f442edcd77f028870d54a8d7397a7bc366466` |
| `eval_actual_sequences.json` | `30e924b5f263bd5e0a4bb58a756c8f6767b49d59a6bfa718ce26d2767a2c90e9` |

The schema is route ID → station/date/stops → stop ID → coordinate/type/zone. Evaluation inputs omit training's route score. The loader rejects duplicate JSON keys, unmatched labels and nonfinite coordinates. Across training, 12,627 of 904,527 stop zones are absent or blank, including depot rows. Missing zones never match one another. Of 1,457,175 training packages inspected in Milestone A, 1,343,182 lacked both time-window fields. The ranker uses geometry and known zones only. It does not consume package outcomes, route-quality labels or travel-time matrices. Travel-time comparison was omitted because the supplied pair averages lack a verified historical availability cutoff and are not actual travel measurements.

The protocol was committed at `7a1678e` and the model coefficients frozen at `b37ffe9` before downloading official sequence labels. Train and validation used 5,716 earlier routes and 396 routes dated August 20–26, 2018. After fitting, evaluation rolled forward with predicted prefixes. The official June–October route split overlaps training dates. A separate 1,492-route forward slice after August 26 addresses that limitation without reusing the test for tuning. [Frozen protocol](ROUTING_PROTOCOL.md)

## Measured result

Every method generated valid routes on **396/396** validation and **3,052/3,052** official evaluation routes. All values are route-level macro averages.

| Cohort | Metric | Nearest neighbor | Zone-aware | Pairwise logistic ranker |
| --- | --- | ---: | ---: | ---: |
| Chronological validation | Kendall tau | −0.0015 | 0.0091 | −0.0065 |
| Chronological validation | Directed edge agreement | 23.69% | 25.83% | 26.36% |
| Official evaluation | Kendall tau | 0.0040 | 0.0021 | −0.0151 |
| Official evaluation | Directed edge agreement | 24.70% | 27.23% | 27.33% |
| Forward evaluation | Kendall tau | −0.0068 | 0.0055 | −0.0105 |
| Forward evaluation | Directed edge agreement | 24.75% | 27.27% | 27.66% |

Official evaluation edge agreement by metro:

| Metro | Routes | Nearest | Zone-aware | Learned |
| --- | ---: | ---: | ---: | ---: |
| Austin | 121 | 24.32% | 28.24% | 28.36% |
| Boston | 414 | 24.90% | 26.99% | 27.06% |
| Chicago | 468 | 25.63% | 27.60% | 27.63% |
| Los Angeles | 1,626 | 24.54% | 27.25% | 27.24% |
| Seattle | 423 | 24.17% | 26.66% | 27.28% |

Month-level scores and metro Kendall tau are in the [evaluation JSON](models/us_routing/evaluation.json). The learned model improved local edge imitation over nearest neighbor by **2.63 percentage points** on official routes. Its advantage over zone-aware was **0.10 points**, with no uncertainty interval. The trained model trailed both heuristics on the primary global-order metric. These results support an academic comparison, without evidence of faster travel, optimal routing or generalization outside the observed carrier, cities and period. A product recommendation should not prefer the ranker on this evidence.

## Reproduce and integrate

Install `requirements-dev.txt`. Download the four JSON files from the [original public bucket](https://amazon-last-mile-challenges.s3.amazonaws.com/?list-type=2), under training `model_build_inputs`, evaluation `model_apply_inputs` and evaluation `model_score_inputs`. Verify the checksums above and store the files under ignored `data/`. For fresh experiments keep evaluation labels sealed until all choices are locked. The released evaluation is now observed and cannot serve as a new blind test for further tuning.

```bash
mkdir -p artifacts/routing
OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 python -m src.routing.train fit \
  --routes data/route_data.json --sequences data/actual_sequences.json \
  --model artifacts/routing/model.json --metrics artifacts/routing/validation.json
OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 python -m src.routing.train evaluate \
  --routes data/eval_route_data.json --sequences data/eval_actual_sequences.json \
  --model artifacts/routing/model.json --metrics artifacts/routing/evaluation.json
python -m src.routing.export_research data/eval_route_data.json artifacts/routing/model.json \
  artifacts/routing/evaluation.json artifacts/routing/research.json
```

The repository contains reviewed numeric coefficients, aggregate metrics and five derived display examples selected by stop count per metro. The examples omit original route and stop identifiers, absolute coordinates and addresses. Their display offsets are rounded to 0.1 km after inference. This separate, versioned research bundle is ready for the companion Streamlit PR. The app can read it offline without credentials, training data or model deserialization. Historical Olist and request handling for the U.S. Shipment Planner remain separate. [Display contract](ROUTING_RESULT_CONTRACT.md)
