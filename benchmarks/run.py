"""Run from the repository root with the backend requirements installed."""
import argparse
from collections import Counter
import csv
import gzip
import hashlib
import json
from math import ceil
from pathlib import Path
import platform
from statistics import median
import sys
from time import perf_counter_ns

from corpus import AS_OF, STORIES, generate

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from resolve.engine import investigate


def baseline(records):
    order, = records["orders"]
    charges = [p for p in records["payments"] if p["kind"] == "charge" and p["state"] == "succeeded"]
    refunds = [p for p in records["payments"] if p["kind"] == "refund" and p["state"] == "succeeded"]
    balance = sum(p["value_minor"] for p in charges) - sum(p["value_minor"] for p in refunds)
    findings, proposal = set(), None
    if not charges:
        findings.add("missing_capture")
    elif balance < order["total_cents"]:
        findings.add("unverified_balance")
    elif balance > order["total_cents"]:
        findings.add("duplicate_charge")
        target = max(charges, key=lambda p: p["updated_at"])
        proposal = target["payment_id"], balance - order["total_cents"], order["currency"]
    if order["state"] == "paid" and not records["inventory"] and not records["shipping"]:
        findings.add("missing_fulfillment")
    if records["shipping"] and records["shipping"][-1]["scan_state"] != order.get("delivery_state"):
        findings.add("shipping_conflict")
    return findings, proposal


def resolve(records):
    result = investigate(records, AS_OF)
    proposals = [f["proposal"] for f in result["findings"] if (f["proposal"] or {}).get("mode") == "refund"]
    assert len(proposals) <= 1
    target = None
    if proposals:
        p, = proposals
        target = p["target"], p["amount"], p["currency"]
    return {f["code"] for f in result["findings"]}, target


def ratio(n, d):
    return round(n / d, 6) if d else None


def metrics(tp, fp, fn):
    return dict(tp=tp, fp=fp, fn=fn, precision=ratio(tp, tp+fp), recall=ratio(tp, tp+fn), f1=ratio(2*tp, 2*tp+fp+fn))


def measure(corpus, fn, timings, writer):
    latencies, start = [], perf_counter_ns()
    for _, records, _ in corpus:
        tick = perf_counter_ns()
        fn(records)
        latencies.append(perf_counter_ns() - tick)
    elapsed = perf_counter_ns() - start
    for i, ns in enumerate(latencies):
        writer.writerow([len(corpus), fn.__name__, len(timings)+1, i, ns])
    latencies.sort()
    timings.append(dict(elapsed_ns=elapsed, throughput_orders_s=round(len(corpus)*1e9/elapsed, 1),
                        median_us=median(latencies)/1000, p95_us=latencies[ceil(.95*len(latencies))-1]/1000))


def score(corpus, fn):
    counts, healthy, false_alarm, wrong, recommended, eligible = {}, 0, 0, 0, 0, 0
    mistakes = Counter()
    for story, records, target in corpus:
        expected = set(STORIES[story])
        actual, proposal = fn(records)
        healthy += not expected
        false_alarm += bool(actual) and not expected
        recommended += proposal is not None
        eligible += target is not None
        wrong += proposal is not None and proposal != target
        if actual != expected or proposal != target:
            mistakes[story] += 1
        for category in expected | actual:
            terms = counts.setdefault(category, [0, 0, 0])
            terms[0 if category in expected & actual else 1 if category in actual else 2] += 1
    return dict(categories={k: metrics(*v) for k,v in sorted(counts.items())},
                micro=metrics(*(sum(x[i] for x in counts.values()) for i in range(3))),
                healthy=healthy, false_alarms=false_alarm, healthy_fpr=ratio(false_alarm, healthy),
                proposals=recommended, eligible=eligible, incorrect_refunds=wrong, mistakes_by_story=mistakes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=482)
    parser.add_argument("--sizes", nargs="+", type=int, default=[100, 1000, 10000])
    parser.add_argument("--output", type=Path, default=Path("benchmarks/results"))
    args = parser.parse_args()
    if min(args.sizes) < 1:
        parser.error("sizes must be positive")
    args.output.mkdir(parents=True, exist_ok=True)
    result = dict(seed=args.seed, python=sys.version, os=platform.platform(), clock=AS_OF.isoformat(), runs=[])
    with gzip.open(args.output / "latency.csv.gz", "wt", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["orders", "implementation", "repetition", "case_index", "latency_ns"])
        for size in args.sizes:
            corpus = list(generate(size, args.seed))
            digest = hashlib.sha256(json.dumps(corpus, sort_keys=True).encode()).hexdigest()
            run = dict(size=size, corpus_sha256=digest, story_counts=Counter(row[0] for row in corpus))
            for fn in (baseline, resolve):
                run[fn.__name__] = score(corpus, fn)
                run[fn.__name__]["timing"] = []
            for repeat in range(3):
                for fn in ((resolve, baseline) if repeat % 2 else (baseline, resolve)):
                    measure(corpus, fn, run[fn.__name__]["timing"], writer)
            result["runs"].append(run)
    (args.output / "metrics.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
