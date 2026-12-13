
"""Resolve the latest applicable ad spending limits."""

from decimal import Decimal, InvalidOperation


def _to_decimal(value):
    if value is None or value == "":
        return None

    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError(f"Invalid monetary limit: {value!r}")


def resolve_ad_limits(evidence):
    """
    Return the latest applicable limit for each (scope_id, ad_id).

    Both effective_on and reported_on must be on or before as_of.
    Latest reported snapshot wins; effective_on breaks ties.
    """

    as_of = evidence["as_of"]
    grouped = {}

    for row in evidence.get("ad_limits", []):
        scope_id = row.get("scope_id")
        ad_id = row.get("ad_id")
        effective_on = row.get("effective_on")
        reported_on = row.get("reported_on")

        if not scope_id or not ad_id:
            continue

        if not effective_on or not reported_on:
            continue

        if effective_on > as_of or reported_on > as_of:
            continue

        key = (scope_id, ad_id)
        grouped.setdefault(key, []).append(row)

    resolved = {}

    for key, rows in grouped.items():
        # Stable tie-breaker if dates are identical.
        rows.sort(
            key=lambda row: (
                row["reported_on"],
                row["effective_on"],
                tuple(sorted(
                    (str(k), str(v))
                    for k, v in row.items()
                )),
            )
        )

        latest = rows[-1]
        max_spend = _to_decimal(latest.get("max_spend_usd"))

        if max_spend is not None and max_spend < 0:
            raise ValueError(
                f"Negative ad limit for {key}: {max_spend}"
            )

        resolved[key] = {
            "max_spend_usd": max_spend,
            "effective_on": latest["effective_on"],
            "reported_on": latest["reported_on"],
            "source": latest,
        }

    return resolved
