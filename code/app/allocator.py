"""Deterministic, constraint-aware marketing budget allocator."""

from decimal import Decimal, InvalidOperation, ROUND_DOWN


CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def _money(value, field):
    if value is None or value == "":
        return None

    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"Invalid value for {field}: {value!r}")

    if not amount.is_finite():
        raise ValueError(f"Non-finite value for {field}")

    return amount.quantize(CENT)


def _metric_value(metric):
    if not isinstance(metric, dict):
        return None

    value = metric.get("value")

    if value is None:
        return None

    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None


def _normalize_scope(metric):
    scope = metric.get("scope")

    if isinstance(scope, dict):
        return scope.get("scope_id")

    return scope


def _meets_secondary_limit(secondary):
    if not isinstance(secondary, dict):
        return False

    return (
        secondary.get("status") == "confirmed"
        and secondary.get("meets_limit") is True
    )


def _ranking_score(objective, metric):
    primary = metric.get("primary", {})
    value = _metric_value(primary)

    if value is None or primary.get("status") != "confirmed":
        return None

    if objective == "cost_per_outcome":
        return value if value > ZERO else None

    if objective == "net_value":
        spend = _money(metric.get("spend_usd"), "spend_usd")

        if spend is None or spend <= ZERO:
            return None

        return value / spend

    if objective == "max_confirmed_outcomes":
        return value if value >= ZERO else None

    raise ValueError(f"Unsupported objective: {objective}")


def _get_ad_limit(resolved_limits, scope_id, ad_id):
    """Resolve a scope/ad limit supporting both historical key orders."""
    if not isinstance(resolved_limits, dict):
        return None

    limit = resolved_limits.get((scope_id, ad_id))

    if limit is not None:
        return limit

    return resolved_limits.get((ad_id, scope_id))


def allocate_budget(request, metrics, resolved_limits):
    """
    Allocate budget using trusted metrics and resolved spending caps.

    Missing scope caps are unknown and block allocation. Missing ad limits
    do not add a restriction.
    """
    budget = _money(request.get("budget_usd"), "budget_usd")

    if budget is None or budget < ZERO:
        raise ValueError("A valid non-negative budget is required.")

    objective = request.get("objective")

    if objective not in {
        "cost_per_outcome",
        "net_value",
        "max_confirmed_outcomes",
    }:
        raise ValueError(f"Unsupported objective: {objective}")

    candidates = []
    ledger = []

    for metric in metrics:
        if not isinstance(metric, dict):
            continue

        ad_id = metric.get("ad_variant_id")
        scope_id = _normalize_scope(metric)

        if not ad_id or not scope_id:
            continue

        reasons = []

        if metric.get("scope_eligible") is not True:
            reasons.append("scope_not_eligible")

        primary = metric.get("primary", {})
        secondary = metric.get("secondary", {})

        score = _ranking_score(objective, metric)

        if score is None:
            reasons.append("primary_metric_not_confirmed_or_usable")

        if not _meets_secondary_limit(secondary):
            reasons.append("secondary_limit_not_confirmed_pass")

        scope_cap = _money(
            metric.get("scope_max_spend_usd"),
            "scope_max_spend_usd",
        )

        if scope_cap is None:
            reasons.append("scope_spend_cap_unknown")
        elif scope_cap <= ZERO:
            reasons.append("scope_spend_cap_zero")

        ad_limit = _get_ad_limit(resolved_limits, scope_id, ad_id)
        ad_cap = None

        if ad_limit is not None:
            ad_cap = _money(
                ad_limit.get("max_spend_usd"),
                "ad_max_spend_usd",
            )

            if ad_cap is None:
                ad_cap = _money(
                    ad_limit.get("remaining_capacity"),
                    "ad_remaining_capacity",
                )

            if ad_cap is not None and ad_cap <= ZERO:
                reasons.append("ad_spend_cap_zero")

        if reasons:
            ledger.append({
                "ad_variant_id": ad_id,
                "scope": {"scope_id": scope_id},
                "eligible_for_allocation": False,
                "reasons": reasons,
            })
            continue

        candidates.append({
            "ad_variant_id": ad_id,
            "scope": scope_id,
            "score": score,
            "scope_cap": scope_cap,
            "ad_cap": ad_cap,
            "primary": primary,
            "secondary": secondary,
        })

    if objective == "cost_per_outcome":
        candidates.sort(
            key=lambda item: (
                item["score"],
                item["ad_variant_id"],
                item["scope"],
            )
        )
    else:
        candidates.sort(
            key=lambda item: (
                -item["score"],
                item["ad_variant_id"],
                item["scope"],
            )
        )

    remaining = budget
    allocations = []
    scope_remaining = {}

    for candidate in candidates:
        scope_id = candidate["scope"]
        scope_cap = candidate["scope_cap"]

        if scope_id not in scope_remaining:
            scope_remaining[scope_id] = scope_cap

    for candidate in candidates:
        if remaining <= ZERO:
            break

        scope_id = candidate["scope"]
        available_scope = scope_remaining[scope_id]

        if available_scope <= ZERO:
            continue

        amount = min(remaining, available_scope)

        ad_cap = candidate["ad_cap"]

        if ad_cap is not None:
            amount = min(amount, ad_cap)

        amount = amount.quantize(CENT, rounding=ROUND_DOWN)

        if amount <= ZERO:
            continue

        allocations.append({
            "ad_variant_id": candidate["ad_variant_id"],
            "scope": {"scope_id": scope_id},
            "allocation_usd": float(amount),
        })

        ledger.append({
            "ad_variant_id": candidate["ad_variant_id"],
            "scope": {"scope_id": scope_id},
            "eligible_for_allocation": True,
            "allocated_usd": float(amount),
            "allocation_cap_usd": float(amount),
        })

        remaining -= amount
        scope_remaining[scope_id] -= amount

    total_allocated = budget - remaining

    if total_allocated + remaining != budget:
        raise ArithmeticError("Budget allocation invariant failed.")

    return {
        "allocations": allocations,
        "total_allocated_usd": float(total_allocated),
        "unallocated_budget_usd": float(remaining),
        "candidate_ledger": ledger,
        "objective": objective,
        "budget_usd": float(budget),
    }
