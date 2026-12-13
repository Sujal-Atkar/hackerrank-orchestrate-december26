
"""Validate completed marketing plans before output generation."""

from decimal import Decimal, InvalidOperation


REQUIRED_FIELDS = {
    "case_id",
    "allocations_json",
    "unallocated_budget_usd",
    "decision_metrics_json",
    "creative_recommendations_json",
    "comparisons_json",
    "evidence_refs_json",
    "rationale",
}

JSON_ARRAY_FIELDS = (
    "allocations_json",
    "decision_metrics_json",
    "creative_recommendations_json",
    "comparisons_json",
    "evidence_refs_json",
)

VALID_STATUSES = {
    "confirmed",
    "pending",
    "unavailable",
    "partial_window",
    "projected",
}


def _decimal(value):
    if value is None:
        raise ValueError("Numeric value cannot be None.")

    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError(f"Invalid numeric value: {value!r}")


def _scope_id(value):
    if isinstance(value, dict):
        return value.get("scope_id")

    return value


def _collect_source_ids(evidence):
    """Collect IDs that can legitimately be cited from case evidence."""
    source_ids = set()

    for rows in evidence.values():
        if not isinstance(rows, list):
            continue

        for row in rows:
            if not isinstance(row, dict):
                continue

            for key, value in row.items():
                if (
                    key.endswith("_id")
                    and value is not None
                    and not isinstance(value, (dict, list))
                ):
                    source_ids.add(str(value))

    return source_ids


def validate_plan(
    plan,
    request,
    metrics,
    evidence,
    resolved_limits=None,
):
    """
    Return all validation errors found in a generated plan.

    An empty list indicates that the plan passed validation.
    """

    errors = []

    # 1. Required output structure.
    if not isinstance(plan, dict):
        return ["Plan must be a dictionary."]

    missing = REQUIRED_FIELDS - set(plan)

    if missing:
        return [
            f"Missing required field: {field}"
            for field in sorted(missing)
        ]

    if plan["case_id"] != request.get("case_id"):
        errors.append("Plan case_id does not match request.")

    for field in JSON_ARRAY_FIELDS:
        if not isinstance(plan[field], list):
            errors.append(f"{field} must be a list.")

    if errors:
        return errors

    if not isinstance(plan["rationale"], str) or not plan["rationale"].strip():
        errors.append("Rationale must be a non-empty string.")

    # 2. Budget reconciliation.
    try:
        budget = _decimal(request["budget_usd"])
        unallocated = _decimal(plan["unallocated_budget_usd"])

        if budget < 0:
            errors.append("Request budget cannot be negative.")

        if unallocated < 0:
            errors.append("Unallocated budget cannot be negative.")

    except (KeyError, ValueError) as exc:
        return errors + [f"Invalid budget: {exc}"]

    # 3. Build metric lookup.
    metric_lookup = {}

    for metric in metrics:
        key = (
            metric.get("ad_variant_id"),
            _scope_id(metric.get("scope")),
        )

        if None in key:
            errors.append(
                f"Metric has missing ad or scope ID: {key}"
            )
            continue

        if key in metric_lookup:
            errors.append(f"Duplicate metric entry: {key}")

        metric_lookup[key] = metric

    # 4. Validate decision metrics.
    for metric in plan["decision_metrics_json"]:
        if not isinstance(metric, dict):
            errors.append("Decision metric entry must be an object.")
            continue

        if not metric.get("ad_variant_id") or not _scope_id(
            metric.get("scope")
        ):
            errors.append("Decision metric is missing ad or scope ID.")

        for metric_type in ("primary", "secondary"):
            details = metric.get(metric_type)

            if details is None:
                continue

            if not isinstance(details, dict):
                errors.append(
                    f"{metric_type} metric must be an object."
                )
                continue

            if details.get("status") not in VALID_STATUSES:
                errors.append(
                    f"Invalid {metric_type} metric status: "
                    f"{details.get('status')!r}"
                )

            if "value" not in details:
                errors.append(
                    f"{metric_type} metric is missing value."
                )

            if metric_type == "secondary":
                if details.get("operator") not in (
                    "<", "<=", "=", ">=", ">"
                ):
                    errors.append("Invalid secondary metric operator.")

                if "limit" not in details:
                    errors.append("Secondary metric is missing limit.")

                if details.get("meets_limit") not in (
                    True, False, None
                ):
                    errors.append("Invalid secondary meets_limit value.")

    # 5. Validate allocations and spending limits.
    allocation_total = Decimal("0")
    scope_totals = {}
    ad_totals = {}

    for allocation in plan["allocations_json"]:
        if not isinstance(allocation, dict):
            errors.append("Allocation entry must be an object.")
            continue

        ad_id = allocation.get("ad_variant_id")
        scope = allocation.get("scope")
        scope_key = _scope_id(scope)

        if not ad_id or not scope_key:
            errors.append("Allocation is missing ad or scope ID.")
            continue

        try:
            amount = _decimal(allocation.get("allocation_usd"))
        except ValueError as exc:
            errors.append(f"Invalid allocation amount: {exc}")
            continue

        if amount <= 0:
            errors.append(
                f"Allocation must be positive: {ad_id}/{scope_key}"
            )
            continue

        allocation_total += amount
        scope_totals[scope_key] = (
            scope_totals.get(scope_key, Decimal("0")) + amount
        )

        pair = (scope_key, ad_id)
        ad_totals[pair] = ad_totals.get(
            pair, Decimal("0")
        ) + amount

        metric = metric_lookup.get((ad_id, scope_key))

        if metric is None:
            errors.append(
                f"Allocation has no supporting metric: {ad_id}/{scope_key}"
            )
            continue

        if metric.get("scope_eligible") not in (True, 1):
            errors.append(
                f"Allocation uses an ineligible scope: {scope_key}"
            )

        secondary = metric.get("secondary")

        if secondary is not None and secondary.get("meets_limit") is not True:
            errors.append(
                f"Allocation fails or cannot confirm secondary limit: "
                f"{ad_id}/{scope_key}"
            )

    if allocation_total + unallocated != budget:
        errors.append(
            f"Budget mismatch: allocated {allocation_total} + "
            f"unallocated {unallocated} != budget {budget}."
        )

    # 6. Validate shared scope caps.
    scope_caps = {}

    for metric in metrics:
        scope_key = _scope_id(metric.get("scope"))

        if not scope_key:
            continue

        raw_cap = metric.get("scope_max_spend_usd")

        if raw_cap is None:
            continue

        try:
            cap = _decimal(raw_cap)
        except ValueError:
            errors.append(f"Invalid scope cap for {scope_key}.")
            continue

        if scope_key in scope_caps and scope_caps[scope_key] != cap:
            errors.append(
                f"Inconsistent scope caps for {scope_key}."
            )

        scope_caps[scope_key] = cap

    for scope_key, amount in scope_totals.items():
        cap = scope_caps.get(scope_key)

        if cap is None:
            errors.append(
                f"Cannot verify spending cap for scope {scope_key}."
            )
        elif amount > cap:
            errors.append(
                f"Scope cap exceeded for {scope_key}: "
                f"{amount} > {cap}."
            )

    # 7. Validate ad-specific caps.
    resolved_limits = resolved_limits or {}

    for pair, amount in ad_totals.items():
        limit = resolved_limits.get(pair)

        if limit is None:
            continue

        cap = limit.get("max_spend_usd")

        if cap is not None:
            try:
                cap = _decimal(cap)

                if amount > cap:
                    errors.append(
                        f"Ad cap exceeded for {pair}: {amount} > {cap}."
                    )
            except ValueError:
                errors.append(f"Invalid ad cap for {pair}.")

    # 8. Validate evidence references.
    available_ids = _collect_source_ids(evidence)

    for reference in plan["evidence_refs_json"]:
        if not isinstance(reference, dict):
            errors.append("Evidence reference must be an object.")
            continue

        source_id = reference.get("source_id")
        detail = reference.get("detail")

        if not source_id:
            errors.append("Evidence reference is missing source_id.")
        elif available_ids and str(source_id) not in available_ids:
            errors.append(
                f"Evidence source does not exist in case evidence: "
                f"{source_id}"
            )

        if not isinstance(detail, str) or not detail.strip():
            errors.append(
                f"Evidence reference {source_id!r} has no detail."
            )

    return errors


def assert_valid_plan(
    plan,
    request,
    metrics,
    evidence,
    resolved_limits=None,
):
    """Raise an exception if the plan contains validation errors."""

    errors = validate_plan(
        plan,
        request,
        metrics,
        evidence,
        resolved_limits,
    )

    if errors:
        raise ValueError(
            "Plan validation failed:\n- " + "\n- ".join(errors)
        )

    return True
