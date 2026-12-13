
"""Build and validate one complete marketing plan without Gemini."""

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
REQUEST_FILE = DATASET / "sample_marketing_requests.csv"
TRACE_DIR = Path(__file__).resolve().parent / "traces"


def load_first_request():
    with REQUEST_FILE.open(
        "r", encoding="utf-8-sig", newline=""
    ) as file:
        reader = csv.DictReader(file)
        request = next(reader, None)

    if request is None:
        raise RuntimeError("No sample requests found.")

    return request


def main():
    request = load_first_request()

    print("=" * 55)
    print("DETERMINISTIC MARKETING PIPELINE")
    print("=" * 55)
    print("Case:", request["case_id"])
    print("Campaign:", request["campaign_id"])
    print("Objective:", request["objective"])
    print("Budget:", request["budget_usd"])

    with DatabaseStore() as store:

        print("\n1. BUILDING CASE CONTEXT")

        context = build_case_context(
            store=store,
            request=request,
            brief_dir=DATASET / "campaign_briefs",
        )

        evidence = context.evidence
        print("PASS: Case context loaded")

        print("\n2. CALCULATING METRICS")

        metrics = calculate_decision_metrics(
            request,
            evidence,
        )

        print("Metrics:", len(metrics))

        print("\n3. RESOLVING AD LIMITS")

        resolved_limits = resolve_ad_limits(evidence)

        print("Resolved limits:", len(resolved_limits))

        print("\n4. ALLOCATING BUDGET")

        allocation_result = allocate_budget(
            request,
            metrics,
            resolved_limits,
        )

        print("Allocations:", len(allocation_result["allocations"]))
        print("Allocated:", allocation_result["total_allocated_usd"])
        print("Unallocated:", allocation_result["unallocated_budget_usd"])

        print("\n5. BUILDING PLAN")

        plan = build_plan(
            request=request,
            metrics=metrics,
            allocation_result=allocation_result,
        )

        print("PASS: Plan generated")

        print("\n6. VALIDATING PLAN")

        errors = validate_plan(
            plan=plan,
            request=request,
            metrics=metrics,
            evidence=evidence,
            resolved_limits=resolved_limits,
        )

        if errors:
            print("\nVALIDATION FAILED:")
            for error in errors:
                print("-", error)
            raise RuntimeError("Plan validation failed.")

        print("PASS: Plan validation successful")

        TRACE_DIR.mkdir(parents=True, exist_ok=True)

        output_path = TRACE_DIR / f"{request['case_id']}_plan.json"

        output_path.write_text(
            json.dumps(plan, indent=2, default=str),
            encoding="utf-8",
        )

        print("\nPLAN SAVED:", output_path)

        print("\n" + "=" * 55)
        print("FIRST COMPLETE PLAN: PASS")
        print("=" * 55)

        print(json.dumps(plan, indent=2, default=str))


if __name__ == "__main__":
    main()
