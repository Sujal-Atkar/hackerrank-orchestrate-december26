
"""Compare deterministic allocator results with the 37 worked sample plans."""

import csv
import json
from decimal import Decimal
from pathlib import Path

from app.ad_limits import resolve_ad_limits
from app.allocator import allocate_budget
from app.context import build_case_context, get_campaign_brief_directory
from app.database import DatabaseStore
from app.metrics import calculate_decision_metrics


ROOT_DIR = Path(__file__).resolve().parents[1]
DATASET_DIR = ROOT_DIR / "dataset"

REQUESTS_FILE = DATASET_DIR / "sample_marketing_requests.csv"
EXPECTED_FILE = DATASET_DIR / "sample_output.csv"


def read_csv(path):
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def decimal(value):
    return Decimal(str(value or "0"))


def normalize_allocations(items):
    """Normalize allocations for order-independent comparison."""
    normalized = []

    for item in items:
        scope = item.get("scope") or {}
        normalized.append((
            item["ad_variant_id"],
            scope["scope_id"],
            decimal(item["allocation_usd"]),
        ))

    return sorted(normalized)


def format_allocations(items):
    if not items:
        return "[]"

    return ", ".join(
        f"{ad_id}/{scope_id}: ${amount}"
        for ad_id, scope_id, amount in items
    )


def main():
    requests = read_csv(REQUESTS_FILE)
    expected_rows = read_csv(EXPECTED_FILE)

    expected_by_case = {
        row["case_id"]: row
        for row in expected_rows
    }

    if len(requests) != 37 or len(expected_rows) != 37:
        raise ValueError(
            f"Expected 37 requests and outputs. "
            f"Found {len(requests)} requests and "
            f"{len(expected_rows)} outputs."
        )

    brief_dir = get_campaign_brief_directory()

    matched = 0
    mismatched = 0

    with DatabaseStore(DATASET_DIR) as store:
        for request in requests:
            case_id = request["case_id"]
            expected = expected_by_case.get(case_id)

            if expected is None:
                raise ValueError(
                    f"Missing expected output for {case_id}"
                )

            context = build_case_context(
                store,
                request,
                brief_dir,
            )

            metrics = calculate_decision_metrics(
                context.request,
                context.evidence,
            )

            limits = resolve_ad_limits(context.evidence)

            actual = allocate_budget(
                context.request,
                metrics,
                limits,
            )

            expected_allocations = normalize_allocations(
                json.loads(expected["allocations_json"])
            )

            actual_allocations = normalize_allocations(
                actual["allocations"]
            )

            expected_unallocated = decimal(
                expected["unallocated_budget_usd"]
            )

            actual_unallocated = decimal(
                actual["unallocated_budget_usd"]
            )

            allocation_match = (
                expected_allocations == actual_allocations
            )

            budget_match = (
                expected_unallocated == actual_unallocated
            )

            is_match = allocation_match and budget_match

            if is_match:
                matched += 1
                status = "MATCH"
            else:
                mismatched += 1
                status = "DIFFERENT"

            print(f"\n[{status}] {case_id}")
            print(
                "  Expected:",
                format_allocations(expected_allocations),
            )
            print(
                "  Actual:  ",
                format_allocations(actual_allocations),
            )
            print(
                f"  Expected unallocated: ${expected_unallocated}"
            )
            print(
                f"  Actual unallocated:   ${actual_unallocated}"
            )

    print("\n" + "=" * 55)
    print("SAMPLE COMPARISON SUMMARY")
    print("=" * 55)
    print(f"Total cases: {len(requests)}")
    print(f"Matching:    {matched}")
    print(f"Different:   {mismatched}")
    print(f"Match rate:  {matched / len(requests) * 100:.2f}%")


if __name__ == "__main__":
    main()
