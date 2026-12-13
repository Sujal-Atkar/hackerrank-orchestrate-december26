
from app.allocator import allocate_budget


def make_metric(
    ad_id,
    scope_id,
    primary_name,
    primary_value,
    spend,
    secondary_value=5,
    eligible=True,
    scope_cap: int | None = 100,
):
    return {
        "ad_variant_id": ad_id,
        "scope": scope_id,
        "spend_usd": spend,
        "primary": {
            "name": primary_name,
            "value": primary_value,
            "status": "confirmed",
        },
        "secondary": {
            "name": "test_rate",
            "value": secondary_value,
            "status": "confirmed",
            "meets_limit": True,
        },
        "scope_eligible": eligible,
        "scope_max_spend_usd": scope_cap,
    }


def test_cost_per_outcome_prefers_lower_cost():
    metrics = [
        make_metric("ad_1", "scope_1", "cost_per_outcome", 10, 50),
        make_metric("ad_2", "scope_2", "cost_per_outcome", 5, 50),
    ]

    result = allocate_budget(
        {"budget_usd": 100, "objective": "cost_per_outcome"},
        metrics,
        {},
    )

    assert result["allocations"][0]["ad_variant_id"] == "ad_2"
    assert result["total_allocated_usd"] == 100
    assert result["unallocated_budget_usd"] == 0


def test_secondary_failure_blocks_allocation():
    metric = make_metric(
        "ad_1", "scope_1", "cost_per_outcome", 5, 50
    )
    metric["secondary"]["meets_limit"] = False

    result = allocate_budget(
        {"budget_usd": 100, "objective": "cost_per_outcome"},
        [metric],
        {},
    )

    assert result["allocations"] == []
    assert result["unallocated_budget_usd"] == 100


def test_zero_ad_cap_blocks_allocation():
    metrics = [
        make_metric("ad_1", "scope_1", "cost_per_outcome", 5, 50)
    ]

    limits = {
        ("ad_1", "scope_1"): {"max_spend_usd": 0}
    }

    result = allocate_budget(
        {"budget_usd": 100, "objective": "cost_per_outcome"},
        metrics,
        limits,
    )

    assert result["allocations"] == []
    assert result["unallocated_budget_usd"] == 100


def test_scope_cap_is_respected():
    metrics = [
        make_metric(
            "ad_1", "scope_1", "cost_per_outcome", 5, 50,
            scope_cap=30
        )
    ]

    result = allocate_budget(
        {"budget_usd": 100, "objective": "cost_per_outcome"},
        metrics,
        {},
    )

    assert result["allocations"][0]["allocation_usd"] == 30
    assert result["unallocated_budget_usd"] == 70


def test_unknown_scope_cap_blocks_allocation():
    metrics = [
        make_metric(
            "ad_1", "scope_1", "cost_per_outcome", 5, 50,
            scope_cap=None
        )
    ]

    result = allocate_budget(
        {"budget_usd": 100, "objective": "cost_per_outcome"},
        metrics,
        {},
    )

    assert result["allocations"] == []
    assert result["unallocated_budget_usd"] == 100


# ==========================================================

def test_ad_limit_uses_scope_ad_key_order():
    metrics = [
        make_metric("ad_1", "scope_1", "cost_per_outcome", 5, 50)
    ]

    limits = {
        ("scope_1", "ad_1"): {"max_spend_usd": 20}
    }

    result = allocate_budget(
        {"budget_usd": 100, "objective": "cost_per_outcome"},
        metrics,
        limits,
    )

    assert result["total_allocated_usd"] == 20
    assert result["unallocated_budget_usd"] == 80


def test_scope_cap_is_shared_across_multiple_ads():
    metrics = [
        make_metric(
            "ad_1", "scope_1", "cost_per_outcome", 5, 50,
            scope_cap=60,
        ),
        make_metric(
            "ad_2", "scope_1", "cost_per_outcome", 10, 50,
            scope_cap=60,
        ),
    ]

    result = allocate_budget(
        {"budget_usd": 100, "objective": "cost_per_outcome"},
        metrics,
        {},
    )

    assert result["total_allocated_usd"] == 60
    assert result["unallocated_budget_usd"] == 40

    scope_total = sum(
        item["allocation_usd"]
        for item in result["allocations"]
        if item["scope"]["scope_id"] == "scope_1"
    )

    assert scope_total <= 60