
from decimal import Decimal

from app.planner import build_plan
from app.validator import assert_valid_plan, validate_plan


def make_inputs():
    request = {
        "case_id": "case_01",
        "budget_usd": "100",
        "objective": "cost_per_outcome",
    }

    metrics = [
        {
            "ad_variant_id": "ad_12",
            "scope": {"scope_id": "scope_110"},
            "scope_eligible": True,
            "scope_max_spend_usd": Decimal("80"),
            "primary": {
                "name": "cost_per_outcome",
                "value": 9,
                "unit": "USD",
                "status": "confirmed",
            },
            "secondary": {
                "name": "uninstall_rate",
                "value": 4,
                "unit": "percent",
                "status": "confirmed",
                "operator": "<=",
                "limit": 10,
                "meets_limit": True,
            },
        }
    ]

    allocation = {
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

    evidence = {
        "deliveries": [
            {"delivery_id": "delivery_01"}
        ]
    }

    plan = build_plan(request, metrics, allocation)

    plan["evidence_refs_json"] = [
        {
            "source_id": "delivery_01",
            "detail": "Supports observed delivery spend.",
        }
    ]

    return request, metrics, allocation, evidence, plan


def test_valid_plan_passes():
    request, metrics, allocation, evidence, plan = make_inputs()

    assert validate_plan(
        plan, request, metrics, evidence
    ) == []

    assert assert_valid_plan(
        plan, request, metrics, evidence
    ) is True


def test_budget_mismatch_fails():
    request, metrics, allocation, evidence, plan = make_inputs()

    plan["unallocated_budget_usd"] = 50

    errors = validate_plan(
        plan, request, metrics, evidence
    )

    assert any("Budget mismatch" in error for error in errors)


def test_ineligible_scope_fails():
    request, metrics, allocation, evidence, plan = make_inputs()

    metrics[0]["scope_eligible"] = False

    errors = validate_plan(
        plan, request, metrics, evidence
    )

    assert any("ineligible scope" in error for error in errors)


def test_secondary_limit_failure_blocks_allocation():
    request, metrics, allocation, evidence, plan = make_inputs()

    metrics[0]["secondary"]["meets_limit"] = False

    errors = validate_plan(
        plan, request, metrics, evidence
    )

    assert any("secondary limit" in error for error in errors)


def test_scope_cap_exceeded_fails():
    request, metrics, allocation, evidence, plan = make_inputs()

    metrics[0]["scope_max_spend_usd"] = Decimal("50")

    errors = validate_plan(
        plan, request, metrics, evidence
    )

    assert any("Scope cap exceeded" in error for error in errors)


def test_ad_cap_exceeded_fails():
    request, metrics, allocation, evidence, plan = make_inputs()

    limits = {
        ("scope_110", "ad_12"): {
            "max_spend_usd": Decimal("50")
        }
    }

    errors = validate_plan(
        plan, request, metrics, evidence, limits
    )

    assert any("Ad cap exceeded" in error for error in errors)


def test_unknown_evidence_reference_fails():
    request, metrics, allocation, evidence, plan = make_inputs()

    plan["evidence_refs_json"][0]["source_id"] = "unknown_source"

    errors = validate_plan(
        plan, request, metrics, evidence
    )

    assert any("does not exist" in error for error in errors)


def test_missing_required_field_fails():
    request, metrics, allocation, evidence, plan = make_inputs()

    del plan["rationale"]

    errors = validate_plan(
        plan, request, metrics, evidence
    )

    assert any("rationale" in error for error in errors)
