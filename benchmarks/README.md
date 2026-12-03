# Investigation engine benchmark

Run these commands from the repository root with Python 3.13 and the pinned backend dependencies. No credentials, running application or database are required.

```sh
python -m pip install -r backend/requirements.txt
python benchmarks/run.py --seed 482 --sizes 100 1000 10000 --output benchmarks/results
python -m unittest discover -s benchmarks -p "test_*.py"
```

## Corpus and ground truth

[corpus.py](corpus.py) defines 20 synthetic business stories and their expected finding categories. Each shuffled block of 20 contains every story once. The generator varies order IDs, checkout and payment identities, amounts in integer cents, currencies, items, buyers, order age, and source row ordering. The smaller corpora are prefixes of the larger corpus. The frozen investigation clock and seed reproduce all records, labels and targets. The size and SHA-256 of each serialized corpus appear in [metrics.json](results/metrics.json).

The oracle is a table of incident briefs, written independently of the production engine. Only the full duplicate-capture brief authorizes the hypothetical later charge for a full refund. A partial prior refund requires investigation. A return that the merchant authorized is healthy even when its net collected amount is below the original price. Independent, equal-priced purchase obligations on one order are healthy when their combined amount covers that order. Cases also cover failed or pending captures, capture replay, reversed arrival of carrier scans, missing payment identity, mismatched parcel reference, an unlinked refund, mixed currencies, and timely versus overdue fulfillment. Nine of the 20 stories are healthy controls. The benchmark passes source snapshots directly to both algorithms. A repeated capture is the same record ID appearing twice.

To inspect a labeled example, run `python -c "import sys; sys.path.insert(0,'benchmarks'); from corpus import generate, STORIES; story, records, refund = next(generate(1,482)); print(story, records, STORIES[story], refund)"`.

## Comparison and scoring

The baseline nets successful charges and successful refunds in integer cents, ignoring failed and pending attempts. It nominates the latest updated charge for any excess. Basic status checks compare the latest arriving shipping record with the order and flag a paid order with no stock or shipping activity. It does not correlate checkout identities, validate currencies, deduplicate captures, enforce a fulfillment grace period or sort carrier scans by event time.

For each order, compare predicted finding codes with the story's expected set. Per-category precision is TP/(TP+FP), recall is TP/(TP+FN), and F1 is 2TP/(2TP+FP+FN). Overall micro scores pool counts across categories. Healthy false positive rate is the fraction of healthy orders with any reported discrepancy. An incorrect executable recommendation means the order is ineligible **or** its proposed charge, cents or currency differ from the oracle. All recommendations stay in memory.

## Accuracy at 10,000 orders

| Finding | Expected cases | Baseline precision / recall / F1 | Resolve precision / recall / F1 |
| --- | ---: | ---: | ---: |
| Duplicate charge | 500 | .250 / 1 / .400 | 1 / 1 / 1 |
| Missing capture | 1,000 | 1 / 1 / 1 | 1 / 1 / 1 |
| Missing fulfillment | 500 | .500 / 1 / .667 | 1 / 1 / 1 |
| Shipping conflict | 500 | .397 / 1 / .569 | 1 / 1 / 1 |
| Unmatched shipment | 500 | n/a / 0 / 0 | 1 / 1 / 1 |
| Unreconciled payments | 1,000 | n/a / 0 / 0 | 1 / 1 / 1 |
| Unverified balance | 500 | .333 / 1 / .500 | .500 / 1 / .667 |
| Unverified overpayment | 1,000 | n/a / 0 / 0 | 1 / 1 / 1 |

A category with zero predictions has undefined precision. The baseline emitted 2,000 refund recommendations, including 1,500 incorrect recommendations across partial refunds, missing payment identity and replayed charge records. Resolve emitted 500 recommendations and all 500 matched the authorized target, amount and currency. Its 500 false alarms came from all 500 merchant-approved returns. The current order schema lacks return authorization evidence, and Resolve classifies their reduced balance as uncertain.

| Orders | Micro F1, baseline / Resolve | Healthy FPR, baseline / Resolve | Incorrect refunds, baseline / Resolve |
| ---: | ---: | ---: | ---: |
| 100 | .492 / .957 | 44.44% / 11.11% | 15 / 0 |
| 1,000 | .489 / .957 | 44.44% / 11.11% | 150 / 0 |
| 10,000 | .489 / .957 | 44.44% / 11.11% | 1,500 / 0 |

## Timing

Measurements used Windows 11 Home build 26200, an Intel Core i9-12900K with 24 logical CPUs, 63.75 GiB physical memory and CPython 3.13.13 x86-64. Each algorithm scored the entire pre-generated corpus once before three timed single-process, single-thread passes. Pass order alternated. Python's monotonic performance counter measured each invocation including result construction and projection. Wall-clock throughput includes the surrounding timing loop. Quantiles use the ordinary median and nearest-rank p95. The table reports the median of each statistic across three passes. Raw per-case nanoseconds are in [latency.csv.gz](results/latency.csv.gz). The zero-based case index reconstructs the exact input with the seed.

| Orders | Baseline median / p95, µs | Resolve median / p95, µs | Baseline orders/s | Resolve orders/s |
| ---: | ---: | ---: | ---: | ---: |
| 100 | 0.85 / 1.3 | 24.2 / 41.7 | 966,184 | 38,695 |
| 1,000 | 0.8 / 1.4 | 24.5 / 45.7 | 999,700 | 36,649 |
| 10,000 | 0.8 / 1.4 | 24.2 / 44.5 | 938,289 | 36,549 |

At 10,000 orders the baseline processed about 26 times as many cases per second. Resolve's timed path also constructs the evidence timeline, normalizes timestamps, and fingerprints proposals for review. The workload keeps per-order record volume small while scaling the number of orders. This measures warm in-memory engine capacity. Network I/O, Stripe calls, PostgreSQL, queue recomputation, rendering, heavy orders and concurrent workloads require separate measurements.

## Interpretation and interview use

* The engine groups charges by exact identity, subtracts settled linked refunds in cents, checks obligations and capture order, and sorts observations into a UTC timeline. Two equal amounts alone cannot identify which charge the reviewer should refund.
* A defensible resume bullet is “Evaluated transaction investigations on 10,000 seeded synthetic orders across 20 scenarios, raising micro F1 from 0.489 to 0.957 against a payment-total and status baseline.”
* A second result is “Reduced incorrect executable refund recommendations from 1,500 to zero on the benchmark while identifying all 500 eligible duplicate charges.” The observed zero applies to this finite corpus.

The balanced story mix is deliberately enriched for rare incidents. A single seed and hand-authored expectations cannot establish production precision or failure rates. Replays exercise the engine's input, independently of webhook transport. The signed delivery and genuine sandbox refund for ORD-20001 have a [separate acceptance record](../docs/stripe-test-mode.md).
