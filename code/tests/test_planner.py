
from decimal import Decimal

import pytest

from app.planner import build_plan


def sample_request():
    return {
        "case_id": "case_01",
        "budget_usd": "100",
        "objective": "cost_per_outcome",
    }


def sample_metrics():
    return [
        {
            "ad_variant_id": "ad_12",
            "scope": {"scope_id": "scope_110"},
            "primary": {
                "name": "cost_per_outcome",
                "value": 9.0,
                "unit": "USD",
                "status": "confirmed",
            },
            "secondary": {
                "name": "uninstall_rate",
                "value": 4.0,
                "unit": "percent",
                "status": "confirmed",
                "operator": "<=",
                "limit": 10,
                "meets_limit": True,
            },
        }
    ]


def sample_allocation():
    return {
        "allocations": [
            {
                "ad_variant_id": "ad_12",
                "scope": {"scope_id": "scope_110"},
                "allocation_usd": Decimal("60"),
            }
        ],
        "total_allocated_usd": Decimal("60"),
        "unallocated_budget_usd": Decimal("40"),
    }


def test_build_plan_has_all_required_output_fields():
    plan = build_plan(
        sample_request(),
        sample_metrics(),
        sample_allocation(),
    )

    assert set(plan) == {
        "case_id",
        "allocations_json",
        "unallocated_budget_usd",
        "decision_metrics_json",
        "creative_recommendations_json",
        "comparisons_json",
        "evidence_refs_json",
        "rationale",
    }


def test_plan_preserves_allocation_and_metrics():
    plan = build_plan(
        sample_request(),
        sample_metrics(),
        sample_allocation(),
    )

    assert plan["case_id"] == "case_01"
    assert plan["allocations_json"][0]["ad_variant_id"] == "ad_12"
    assert plan["allocations_json"][0]["scope"]["scope_id"] == "scope_110"
    assert plan["allocations_json"][0]["allocation_usd"] == Decimal("60")

    assert plan["unallocated_budget_usd"] == 40.0

    metric = plan["decision_metrics_json"][0]
    assert metric["primary"]["value"] == 9.0
    assert metric["secondary"]["meets_limit"] is True


def test_optional_sections_default_to_empty_arrays():
    plan = build_plan(
        sample_request(),
        sample_metrics(),
        sample_allocation(),
    )

    assert plan["creative_recommendations_json"] == []
    assert plan["comparisons_json"] == []
    assert plan["evidence_refs_json"] == []


def test_custom_sections_are_preserved():
    creative = [
        {
            "ad_variant_id": "ad_12",
            "element": "headline",
            "proposed_change": "Test a shorter headline.",
            "reference": "Existing ad copy",
        }
    ]

    comparisons = [
        {
            "status": "proposed",
            "comparison_id": None,
            "arms": ["current", "short headline"],
            "varied": ["headline"],
            "held_fixed": ["audience", "offer"],
            "decision_rule": "Adopt only if the primary metric improves.",
        }
    ]

    evidence = [
        {
            "source_id": "delivery_01",
            "detail": "Supports the observed delivery spend.",
        }
    ]

    plan = build_plan(
        sample_request(),
        sample_metrics(),
        sample_allocation(),
        creative,
        comparisons,
        evidence,
        "Custom grounded rationale.",
    )

    assert plan["creative_recommendations_json"] == creative
    assert plan["comparisons_json"] == comparisons
    assert plan["evidence_refs_json"] == evidence
    assert plan["rationale"] == "Custom grounded rationale."


def test_budget_mismatch_is_rejected():
    allocation = sample_allocation()
    allocation["unallocated_budget_usd"] = Decimal("30")

    with pytest.raises(ValueError, match="does not reconcile"):
        build_plan(
            sample_request(),
            sample_metrics(),
            allocation,
        )


def test_missing_scope_id_is_rejected():
    metrics = sample_metrics()
    metrics[0]["scope"] = {}

    with pytest.raises(ValueError, match="scope_id"):
        build_plan(
            sample_request(),
            metrics,
            sample_allocation(),
        )
