
"""Integration tests for the deterministic sample-request pipeline."""

import csv
from decimal import Decimal
from pathlib import Path

from app.ad_limits import resolve_ad_limits
from app.allocator import allocate_budget
from app.context import (
    build_case_context,
    get_campaign_brief_directory,
)
from app.database import DatabaseStore
from app.metrics import calculate_decision_metrics


ROOT_DIR = Path(__file__).resolve().parents[2]
DATASET_DIR = ROOT_DIR / "dataset"
SAMPLE_REQUESTS = DATASET_DIR / "sample_marketing_requests.csv"


def load_sample_requests():
    with SAMPLE_REQUESTS.open(
        "r",
        encoding="utf-8-sig",
        newline="",
    ) as file:
        return list(csv.DictReader(file))


def money(value):
    return Decimal(str(value))


def test_all_sample_requests_pipeline():
    requests = load_sample_requests()

    assert len(requests) == 37, (
        f"Expected 37 sample requests, found {len(requests)}"
    )

    brief_dir = get_campaign_brief_directory()

    with DatabaseStore(DATASET_DIR) as store:
        processed_cases = set()

        for request in requests:
            case_id = request["case_id"]

            assert case_id not in processed_cases, (
                f"Duplicate sample case: {case_id}"
            )
            processed_cases.add(case_id)

            # 1. Build case context and retrieve evidence.
            context = build_case_context(
                store,
                request,
                brief_dir,
            )

            assert context.request["case_id"] == case_id
            assert context.evidence["case_id"] == case_id

            # 2. Calculate decision metrics.
            metrics = calculate_decision_metrics(
                context.request,
                context.evidence,
            )

            assert isinstance(metrics, list)

            # 3. Resolve applicable ad limits.
            resolved_limits = resolve_ad_limits(
                context.evidence
            )

            assert isinstance(resolved_limits, dict)

            # 4. Allocate the requested budget.
            result = allocate_budget(
                context.request,
                metrics,
                resolved_limits,
            )

            budget = money(context.request["budget_usd"])
            allocated = money(result["total_allocated_usd"])
            unallocated = money(
                result["unallocated_budget_usd"]
            )

            # 5. Verify budget arithmetic.
            assert allocated + unallocated == budget, (
                f"{case_id}: budget reconciliation failed"
            )

            assert allocated >= 0
            assert unallocated >= 0

            # 6. Verify individual allocations.
            metric_lookup = {
                (
                    metric["ad_variant_id"],
                    metric["scope"],
                ): metric
                for metric in metrics
            }

            scope_totals = {}

            for allocation in result["allocations"]:
                ad_id = allocation["ad_variant_id"]
                scope_id = allocation["scope"]["scope_id"]
                amount = money(allocation["allocation_usd"])

                assert amount > 0, (
                    f"{case_id}: non-positive allocation"
                )

                metric = metric_lookup.get((ad_id, scope_id))

                assert metric is not None, (
                    f"{case_id}: allocation references "
                    f"unknown metric {ad_id}/{scope_id}"
                )

                assert metric["scope_eligible"] in (True, 1), (
                    f"{case_id}: ineligible scope allocated"
                )

                scope_totals[scope_id] = (
                    scope_totals.get(scope_id, Decimal("0"))
                    + amount
                )

                ad_limit = resolved_limits.get(
                    (scope_id, ad_id)
                )

                if ad_limit is not None:
                    ad_cap = ad_limit["max_spend_usd"]

                    if ad_cap is not None:
                        assert amount <= ad_cap, (
                            f"{case_id}: ad-specific cap exceeded "
                            f"for {ad_id}/{scope_id}"
                        )

            # 7. Verify shared scope caps.
            for scope_id, scope_total in scope_totals.items():
                scope_metrics = [
                    metric
                    for metric in metrics
                    if metric["scope"] == scope_id
                ]

                assert scope_metrics

                scope_cap = scope_metrics[0]["scope_max_spend_usd"]

                assert scope_cap is not None, (
                    f"{case_id}: allocated to unknown scope cap"
                )

                assert scope_total <= money(scope_cap), (
                    f"{case_id}: shared scope cap exceeded "
                    f"for {scope_id}"
                )

    assert len(processed_cases) == 37
