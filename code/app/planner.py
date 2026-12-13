
"""Assemble deterministic decisions into the challenge output structure."""

from decimal import Decimal


def _scope_id(value):
    """Extract a scope ID from a scope dictionary or string."""
    if isinstance(value, dict):
        return value.get("scope_id")

    return value


def _scope_reference(value):
    """Return the compact scope structure required by output.csv."""
    scope_id = _scope_id(value)

    if not scope_id:
        raise ValueError("A decision is missing its scope_id.")

    return {"scope_id": scope_id}


def _money(value):
    """Convert a monetary value to Decimal for safe formatting."""
    if value is None:
        return Decimal("0")

    return Decimal(str(value))


def _build_allocations(allocation_result):
    """Build the allocations_json structure."""
    allocations = []

    for item in allocation_result.get("allocations", []):
        allocations.append({
            "ad_variant_id": item["ad_variant_id"],
            "scope": _scope_reference(item["scope"]),
            "allocation_usd": item["allocation_usd"],
        })

    return allocations


def _build_decision_metrics(metrics):
    """Build the decision_metrics_json structure."""
    decision_metrics = []

    for metric in metrics:
        primary = metric.get("primary")
        secondary = metric.get("secondary")

        # Metrics without a primary result cannot support a
        # meaningful optimization decision.
        if primary is None:
            continue

        item = {
            "ad_variant_id": metric["ad_variant_id"],
            "scope": _scope_reference(metric["scope"]),
            "primary": dict(primary),
        }

        if secondary is not None:
            item["secondary"] = dict(secondary)

        decision_metrics.append(item)

    return decision_metrics


def _build_rationale(request, allocation_result):
    """Create a concise rationale using verified allocation facts."""
    budget = _money(request["budget_usd"])
    allocated = _money(
        allocation_result["total_allocated_usd"]
    )
    unallocated = _money(
        allocation_result["unallocated_budget_usd"]
    )

    allocation_count = len(
        allocation_result.get("allocations", [])
    )

    objective = request.get("objective", "unspecified")

    if allocation_count == 0:
        decision = (
            "No placements received funding based on the "
            "available deterministic decision results."
        )
    else:
        decision = (
            f"Funding was assigned to {allocation_count} "
            f"placement(s) using the deterministic allocation "
            f"results for the {objective} objective."
        )

    return (
        f"{decision} The requested budget was ${budget:.2f}; "
        f"${allocated:.2f} was allocated and "
        f"${unallocated:.2f} remains unallocated."
    )


def build_plan(
    request,
    metrics,
    allocation_result,
    creative_recommendations=None,
    comparisons=None,
    evidence_refs=None,
    rationale=None,
):
    """
    Assemble one complete challenge-format plan.

    Numeric decisions come from the deterministic metrics and
    allocator. Creative and comparison reasoning are supplied
    separately and are never invented by this function.
    """

    required_request_fields = (
        "case_id",
        "budget_usd",
        "objective",
    )

    for field in required_request_fields:
        if field not in request:
            raise ValueError(
                f"Missing request field: {field}"
            )

    required_allocation_fields = (
        "allocations",
        "total_allocated_usd",
        "unallocated_budget_usd",
    )

    for field in required_allocation_fields:
        if field not in allocation_result:
            raise ValueError(
                f"Missing allocation result field: {field}"
            )

    budget = _money(request["budget_usd"])
    allocated = _money(
        allocation_result["total_allocated_usd"]
    )
    unallocated = _money(
        allocation_result["unallocated_budget_usd"]
    )

    if budget != allocated + unallocated:
        raise ValueError(
            "Allocation result does not reconcile with "
            "the requested budget."
        )

    if allocated < 0 or unallocated < 0:
        raise ValueError(
            "Allocation result contains a negative amount."
        )

    plan = {
        "case_id": request["case_id"],
        "allocations_json": _build_allocations(
            allocation_result
        ),
        "unallocated_budget_usd": float(unallocated),
        "decision_metrics_json": _build_decision_metrics(
            metrics
        ),
        "creative_recommendations_json": (
            creative_recommendations or []
        ),
        "comparisons_json": comparisons or [],
        "evidence_refs_json": evidence_refs or [],
        "rationale": (
            rationale
            if rationale is not None
            else _build_rationale(request, allocation_result)
        ),
    }

    return plan
