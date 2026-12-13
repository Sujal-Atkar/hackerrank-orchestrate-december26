"""Deterministic performance metrics for one marketing request."""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any


ZERO = Decimal("0")
CENT = Decimal("0.01")


def _decimal(value: Any) -> Decimal | None:
    """Convert a value to Decimal without introducing float arithmetic."""
    if value is None or value == "":
        return None

    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None


def _rounded(value: Decimal | None) -> float | None:
    """Round a Decimal to two places for JSON-compatible output."""
    if value is None:
        return None

    return float(value.quantize(CENT, rounding=ROUND_HALF_UP))


def _latest_snapshots(
    rows: list[dict[str, Any]],
    group_keys: tuple[str, ...],
    date_key: str = "reported_on",
) -> dict[tuple[Any, ...], dict[str, Any]]:
    """
    Select the latest snapshot for each logical record.

    Retrieval already applies the as_of cutoff. Sorting by report date and
    report ID makes selection deterministic if input ordering changes.
    """
    selected: dict[tuple[Any, ...], dict[str, Any]] = {}

    for row in sorted(
        rows,
        key=lambda item: (
            tuple(str(item.get(key) or "") for key in group_keys),
            str(item.get(date_key) or ""),
            str(item.get("report_id") or ""),
        ),
    ):
        key = tuple(row.get(field) for field in group_keys)
        selected[key] = row

    return selected


def _status_for_reports(
    expected_count: int,
    available_count: int,
    pending_count: int,
) -> str:
    """Describe whether the evidence is complete, pending, or partial."""
    if available_count == 0:
        return "unavailable"

    if pending_count == available_count and available_count == expected_count:
        return "pending"

    if pending_count > 0 or available_count < expected_count:
        return "partial_window"

    return "confirmed"


def _secondary_metric(
    delivery_ids: list[str],
    reports: list[dict[str, Any]],
    metric_name: str,
    operator: str | None,
    limit: Decimal | None,
) -> dict[str, Any]:
    """Aggregate the latest secondary-metric snapshots for one ad/scope."""
    latest = _latest_snapshots(
        reports,
        ("delivery_id", "metric"),
    )

    selected = [
        row
        for (delivery_id, metric), row in latest.items()
        if delivery_id in delivery_ids and metric == metric_name
    ]

    if not selected:
        return {
            "name": metric_name,
            "value": None,
            "unit": "percent",
            "status": "unavailable",
            "operator": operator,
            "limit": _rounded(limit),
            "meets_limit": None,
        }

    numerator = ZERO
    denominator = ZERO
    pending_count = 0
    valid_count = 0

    for row in selected:
        current_numerator = row.get("numerator")
        current_denominator = _decimal(row.get("denominator"))

        if current_numerator is None:
            pending_count += 1
            continue

        if current_denominator is None or current_denominator <= ZERO:
            continue

        numerator += Decimal(str(current_numerator))
        denominator += current_denominator
        valid_count += 1

    status = _status_for_reports(
        expected_count=len(delivery_ids),
        available_count=len(selected),
        pending_count=pending_count,
    )

    value: Decimal | None = None

    if denominator > ZERO:
        value = numerator / denominator * Decimal("100")

    # A partial rate is useful evidence, but cannot establish that the
    # complete cohort passes the requested constraint.
    meets_limit: bool | None = None

    if status == "confirmed" and value is not None and limit is not None:
        if operator == "<=":
            meets_limit = value <= limit
        elif operator == ">=":
            meets_limit = value >= limit
        elif operator == "<":
            meets_limit = value < limit
        elif operator == ">":
            meets_limit = value > limit
        elif operator == "==":
            meets_limit = value == limit

    return {
        "name": metric_name,
        "value": _rounded(value),
        "unit": "percent",
        "status": status if valid_count or pending_count else "unavailable",
        "operator": operator,
        "limit": _rounded(limit),
        "meets_limit": meets_limit,
    }


def _primary_metric(
    objective: str,
    spend: Decimal,
    outcome_count: Decimal | None,
    status: str,
    outcome_value: Decimal | None,
    incentive_cost: Decimal,
) -> dict[str, Any]:
    """Calculate the request's primary objective from confirmed evidence."""
    if status != "confirmed" or outcome_count is None:
        return {
            "name": objective,
            "value": None,
            "unit": "USD" if objective != "max_confirmed_outcomes" else "count",
            "status": status,
        }

    if objective == "cost_per_outcome":
        if outcome_count <= ZERO:
            return {
                "name": objective,
                "value": None,
                "unit": "USD",
                "status": "unavailable",
            }

        value = spend / outcome_count

        return {
            "name": objective,
            "value": _rounded(value),
            "unit": "USD",
            "status": "confirmed",
        }

    if objective == "net_value":
        if outcome_value is None:
            return {
                "name": objective,
                "value": None,
                "unit": "USD",
                "status": "unavailable",
            }

        value = (
            outcome_count * (outcome_value - incentive_cost)
        ) - spend

        return {
            "name": objective,
            "value": _rounded(value),
            "unit": "USD",
            "status": "confirmed",
        }

    if objective == "max_confirmed_outcomes":
        return {
            "name": objective,
            "value": int(outcome_count),
            "unit": "count",
            "status": "confirmed",
        }

    return {
        "name": objective,
        "value": None,
        "unit": "unknown",
        "status": "unavailable",
    }


def calculate_decision_metrics(
    request: dict[str, Any],
    evidence: dict[str, Any],
) -> list[dict[str, Any]]:
    """
    Calculate deterministic primary and secondary metrics by ad and scope.

    Expected inputs:
      request: one row from marketing_requests.csv
      evidence: output of retrieve_case_evidence()

    This function does not allocate budget or decide which ads should run.
    """
    objective = str(request.get("objective") or "")
    success_event = str(request.get("success_event") or "")
    secondary_name = str(request.get("secondary_metric") or "")
    operator = request.get("secondary_operator")

    secondary_limit = _decimal(request.get("secondary_limit_pct"))
    outcome_value = _decimal(request.get("outcome_value_usd"))
    incentive_cost = _decimal(request.get("incentive_cost_usd")) or ZERO

    scopes = {
        row["scope_id"]: row
        for row in evidence.get("scopes", [])
    }

    campaign_ads = {
        row["ad_id"]: row
        for row in evidence.get("ads", [])
        if row.get("ad_source") == "campaign"
    }

    # Keep only the latest success-event snapshot per delivery.
    outcome_snapshots = _latest_snapshots(
        [
            row
            for row in evidence.get("outcome_reports", [])
            if row.get("event") == success_event
            and row.get("stage") == "outcome"
        ],
        ("delivery_id", "event"),
    )

    grouped_deliveries: dict[
        tuple[str, str], list[dict[str, Any]]
    ] = defaultdict(list)

    for delivery in evidence.get("deliveries", []):
        ad_id = delivery.get("ad_id")
        scope_id = delivery.get("scope_id")

        # Peer ads are benchmarks, never allocation candidates.
        if ad_id not in campaign_ads:
            continue

        if scope_id not in scopes:
            continue

        if scopes[scope_id].get("eligible")!=1:
            continue

        grouped_deliveries[(ad_id, scope_id)].append(delivery)

    results: list[dict[str, Any]] = []

    for (ad_id, scope_id), deliveries in sorted(grouped_deliveries.items()):
        delivery_ids = [
            str(row["delivery_id"])
            for row in deliveries
        ]

        spend = ZERO

        for row in deliveries:
            value = _decimal(row.get("spend_usd"))
            if value is not None:
                spend += value

        confirmed_outcomes = ZERO
        available_reports = 0
        pending_reports = 0

        for delivery_id in delivery_ids:
            report = outcome_snapshots.get((delivery_id, success_event))

            if report is None:
                continue

            available_reports += 1

            if report.get("count") is None:
                pending_reports += 1
            else:
                confirmed_outcomes += Decimal(str(report["count"]))

        primary_status = _status_for_reports(
            expected_count=len(delivery_ids),
            available_count=available_reports,
            pending_count=pending_reports,
        )

        outcome_count: Decimal | None = None

        if primary_status == "confirmed":
            outcome_count = confirmed_outcomes

        primary = _primary_metric(
            objective=objective,
            spend=spend,
            outcome_count=outcome_count,
            status=primary_status,
            outcome_value=outcome_value,
            incentive_cost=incentive_cost,
        )

        secondary = _secondary_metric(
            delivery_ids=delivery_ids,
            reports=evidence.get("secondary_reports", []),
            metric_name=secondary_name,
            operator=operator,
            limit=secondary_limit,
        )

        results.append(
            {
                "ad_variant_id": ad_id,
                "scope": scope_id,
                "spend_usd": _rounded(spend),
                "qualifying_outcomes": (
                    int(confirmed_outcomes)
                    if primary_status == "confirmed"
                    else None
                ),
                "primary": primary,
                "secondary": secondary,
                "scope_eligible": bool(scopes[scope_id].get("eligible")),
                "scope_max_spend_usd": _rounded(
                    _decimal(scopes[scope_id].get("max_spend_usd"))
                ),
                "delivery_ids": sorted(delivery_ids),
            }
        )

    return results
