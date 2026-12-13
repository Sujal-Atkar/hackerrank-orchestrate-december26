
"""Run deterministic marketing plans for all 500 requests."""

import csv
import json
from pathlib import Path

from app.context import build_case_context
from app.database import DatabaseStore
from app.metrics import calculate_decision_metrics
from app.ad_limits import resolve_ad_limits
from app.allocator import allocate_budget
from app.planner import build_plan
from app.validator import validate_plan


ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "dataset"
REQUEST_FILE = DATASET / "marketing_requests.csv"
OUTPUT_DIR = Path(__file__).resolve().parent / "traces"
OUTPUT_FILE = OUTPUT_DIR / "all_case_plans.json"


def load_requests():
    with REQUEST_FILE.open(
        "r", encoding="utf-8-sig", newline=""
    ) as file:
        return list(csv.DictReader(file))


def process_case(store, request):
    context = build_case_context(
        store=store,
        request=request,
        brief_dir=DATASET / "campaign_briefs",
    )

    evidence = context.evidence
    metrics = calculate_decision_metrics(request, evidence)
    limits = resolve_ad_limits(evidence)

    allocation = allocate_budget(
        request,
        metrics,
        limits,
    )

    plan = build_plan(
        request,
        metrics,
        allocation,
    )

    errors = validate_plan(
        plan,
        request,
        metrics,
        evidence,
        limits,
    )

    if errors:
        raise ValueError("; ".join(errors))

    return plan


def main():
    requests = load_requests()

    print("TOTAL REQUESTS:", len(requests))

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    plans = []
    failures = []

    with DatabaseStore() as store:
        for index, request in enumerate(requests, start=1):
            try:
                plan = process_case(store, request)
                plans.append(plan)

            except Exception as exc:
                failures.append({
                    "case_id": request.get("case_id"),
                    "error": str(exc),
                })

            if index % 25 == 0 or index == len(requests):
                print(
                    f"Processed {index}/{len(requests)} | "
                    f"Passed: {len(plans)} | "
                    f"Failed: {len(failures)}"
                )

    result = {
        "total_requests": len(requests),
        "successful": len(plans),
        "failed": len(failures),
        "plans": plans,
        "failures": failures,
    }

    OUTPUT_FILE.write_text(
        json.dumps(result, indent=2, default=str),
        encoding="utf-8",
    )

    print("\nRESULT")
    print("Successful:", len(plans))
    print("Failed:", len(failures))
    print("Saved:", OUTPUT_FILE)

    if failures:
        print("\nFIRST 10 FAILURES:")
        for failure in failures[:10]:
            print(failure)


if __name__ == "__main__":
    main()
