
"""Compare calculated decision metrics against the 37 worked examples."""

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


def scope_id(item):
    scope = item.get("scope")
    if isinstance(scope, dict):
        return scope.get("scope_id")
    return scope


def same_value(expected, actual):
    if expected is None or actual is None:
        return expected is None and actual is None

    try:
        return abs(
            Decimal(str(expected)) - Decimal(str(actual))
        ) <= Decimal("0.01")
    except Exception:
        return expected == actual


def compare_metric(expected, actual, metric_type):
    differences = []

    for field in ("name", "status", "unit"):
        if field in expected and expected.get(field) != actual.get(field):
            differences.append(
                f"{metric_type}.{field}: "
                f"expected={expected.get(field)!r}, "
                f"actual={actual.get(field)!r}"
            )

    if "value" in expected and not same_value(
        expected.get("value"),
        actual.get("value"),
    ):
        differences.append(
            f"{metric_type}.value: "
            f"expected={expected.get('value')!r}, "
            f"actual={actual.get('value')!r}"
        )

    if metric_type == "secondary":
        for field in ("operator", "meets_limit"):
            if (
                field in expected
                and expected.get(field) != actual.get(field)
            ):
                differences.append(
                    f"secondary.{field}: "
                    f"expected={expected.get(field)!r}, "
                    f"actual={actual.get(field)!r}"
                )

        if "limit" in expected and not same_value(
            expected.get("limit"),
            actual.get("limit"),
        ):
            differences.append(
                f"secondary.limit: "
                f"expected={expected.get('limit')!r}, "
                f"actual={actual.get('limit')!r}"
            )

    return differences


def main():
    requests = read_csv(REQUESTS_FILE)
    expected_rows = read_csv(EXPECTED_FILE)

    expected_by_case = {
        row["case_id"]: row for row in expected_rows
    }

    if len(requests) != 37 or len(expected_rows) != 37:
        raise ValueError("Expected exactly 37 sample cases.")

    matched_cases = 0
    mismatched_cases = 0
    total_differences = 0

    brief_dir = get_campaign_brief_directory()

    with DatabaseStore(DATASET_DIR) as store:
        for request in requests:
            case_id = request["case_id"]
            expected_row = expected_by_case[case_id]

            context = build_case_context(
                store, request, brief_dir
            )

            actual_metrics = calculate_decision_metrics(
                context.request, context.evidence
            )

            # Keep the same allocator execution path as the
            # allocation comparison.
            limits = resolve_ad_limits(context.evidence)
            allocate_budget(
                context.request, actual_metrics, limits
            )

            expected_metrics = json.loads(
                expected_row["decision_metrics_json"]
            )

            expected_lookup = {
                (item["ad_variant_id"], scope_id(item)): item
                for item in expected_metrics
            }

            actual_lookup = {
                (item["ad_variant_id"], scope_id(item)): item
                for item in actual_metrics
            }

            differences = []

            for key, expected in expected_lookup.items():
                actual = actual_lookup.get(key)

                if actual is None:
                    differences.append(
                        f"{key}: missing from actual metrics"
                    )
                    continue

                for metric_type in ("primary", "secondary"):
                    if metric_type not in expected:
                        continue

                    differences.extend(
                        f"{key}: {difference}"
                        for difference in compare_metric(
                            expected[metric_type],
                            actual.get(metric_type, {}),
                            metric_type,
                        )
                    )

            for key in actual_lookup:
                if key not in expected_lookup:
                    differences.append(
                        f"{key}: extra in actual metrics"
                    )

            if differences:
                mismatched_cases += 1
                total_differences += len(differences)

                print(f"\n[DIFFERENT] {case_id}")
                for difference in differences:
                    print(f"  - {difference}")
            else:
                matched_cases += 1
                print(f"[MATCH] {case_id}")

    print("\n" + "=" * 55)
    print("DECISION METRIC COMPARISON")
    print("=" * 55)
    print(f"Total cases:       {len(requests)}")
    print(f"Matching cases:    {matched_cases}")
    print(f"Different cases:   {mismatched_cases}")
    print(f"Total differences: {total_differences}")
    print(
        f"Match rate:        "
        f"{matched_cases / len(requests) * 100:.2f}%"
    )


if __name__ == "__main__":
    main()
