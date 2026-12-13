"""Evidence retrieval placeholders."""

from __future__ import annotations

from typing import Any

from app.database import DatabaseStore, fetch_by_ids


def _unique_values(rows: list[dict[str, Any]], key: str) -> list[str]:
    """Return unique, non-empty string values while preserving order."""
    values: list[str] = []
    seen: set[str] = set()

    for row in rows:
        value = row.get(key)

        if value is None:
            continue

        value = str(value)

        if value and value not in seen:
            seen.add(value)
            values.append(value)

    return values


def _sort_rows(
    rows: list[dict[str, Any]],
    *keys: str,
) -> list[dict[str, Any]]:
    """Sort records deterministically, with null values first."""
    return sorted(
        rows,
        key=lambda row: tuple(
            "" if row.get(key) is None else str(row.get(key))
            for key in keys
        ),
    )


def retrieve_case_evidence(
    store: DatabaseStore,
    case_id: str,
    campaign_id: str,
    as_of: str,
) -> dict[str, Any]:
    """
    Retrieve the database evidence relevant to one marketing request.

    Cutoff rules:
    - Delivery records: delivery_date <= as_of.
    - Outcome snapshots: reported_on <= as_of.
    - Secondary snapshots: reported_on <= as_of.
    - A/B records: reported_on <= as_of.
    - Ad limits: effective_on <= as_of AND reported_on <= as_of.

    Historical snapshots are retained. This function does not sum them,
    select a winning ad, calculate performance metrics, or allocate budget.
    Those are separate decision-layer responsibilities.
    """
    if not case_id or not campaign_id or not as_of:
        raise ValueError("case_id, campaign_id, and as_of are required.")

    # 1. Retrieve only the scopes assigned to this case.
    scopes = store.fetch_all(
        "case_scopes",
        """
        SELECT *
        FROM case_scopes
        WHERE case_id = ?
        ORDER BY scope_id
        """,
        (case_id,),
    )

    scope_ids = _unique_values(scopes, "scope_id")

    # 2. Retrieve the campaign's ad catalog.
    # Keep campaign and peer records distinguishable through ad_source.
    ads = store.fetch_all(
        "ads",
        """
        SELECT *
        FROM ads
        WHERE campaign_id = ?
        ORDER BY ad_source, ad_id
        """,
        (campaign_id,),
    )

    # No matching scopes means there is no valid case delivery evidence.
    if not scope_ids:
        return {
            "case_id": case_id,
            "campaign_id": campaign_id,
            "as_of": as_of,
            "scopes": [],
            "ads": ads,
            "deliveries": [],
            "outcome_reports": [],
            "secondary_reports": [],
            "ab_tests": [],
            "video_segment_metrics": [],
            "ad_limits": [],
        }

    # 3. Retrieve deliveries from this case's scopes, before the cutoff.
    deliveries: list[dict[str, Any]] = []

    for start in range(0, len(scope_ids), 900):
        batch = scope_ids[start : start + 900]
        placeholders = ", ".join("?" for _ in batch)

        deliveries.extend(
            store.fetch_all(
                "delivery_report",
                f"""
                SELECT *
                FROM delivery_report
                WHERE scope_id IN ({placeholders})
                  AND delivery_date <= ?
                ORDER BY delivery_date, delivery_id
                """,
                tuple(batch) + (as_of,),
            )
        )

    delivery_ids = _unique_values(deliveries, "delivery_id")
    delivery_ad_ids = _unique_values(deliveries, "ad_id")
    catalog_ad_ids = _unique_values(ads, "ad_id")

    # Include catalog ads and delivered ads when retrieving ad-level limits.
    all_ad_ids = list(dict.fromkeys(catalog_ad_ids + delivery_ad_ids))

    # 4. Retrieve outcome snapshots published by the cutoff.
    outcome_reports = fetch_by_ids(
        store,
        "outcome_reports",
        "outcome_reports",
        "delivery_id",
        delivery_ids,
        extra_condition="reported_on <= ?",
        extra_parameters=(as_of,),
    )

    # 5. Retrieve secondary-metric snapshots published by the cutoff.
    secondary_reports = fetch_by_ids(
        store,
        "secondary_reports",
        "secondary_reports",
        "delivery_id",
        delivery_ids,
        extra_condition="reported_on <= ?",
        extra_parameters=(as_of,),
    )

    # 6. Retrieve A/B assignment and comparison records available by cutoff.
    ab_tests = fetch_by_ids(
        store,
        "ab_tests",
        "ab_tests",
        "delivery_id",
        delivery_ids,
        extra_condition="reported_on <= ?",
        extra_parameters=(as_of,),
    )

    # 7. Retrieve video segment evidence published by cutoff.
    video_segment_metrics = fetch_by_ids(
        store,
        "video_segment_metrics",
        "video_segment_metrics",
        "delivery_id",
        delivery_ids,
        extra_condition="reported_on <= ?",
        extra_parameters=(as_of,),
    )

    # 8. Retrieve limits for this case's scopes and relevant ads.
    ad_limits: list[dict[str, Any]] = []

    if all_ad_ids:
        for start in range(0, len(scope_ids), 900):
            scope_batch = scope_ids[start : start + 900]

            for ad_start in range(0, len(all_ad_ids), 900):
                ad_batch = all_ad_ids[ad_start : ad_start + 900]

                scope_placeholders = ", ".join("?" for _ in scope_batch)
                ad_placeholders = ", ".join("?" for _ in ad_batch)

                ad_limits.extend(
                    store.fetch_all(
                        "ad_limits",
                        f"""
                        SELECT *
                        FROM ad_limits
                        WHERE scope_id IN ({scope_placeholders})
                          AND ad_id IN ({ad_placeholders})
                          AND effective_on <= ?
                          AND reported_on <= ?
                        ORDER BY effective_on, reported_on, limit_id
                        """,
                        tuple(scope_batch)
                        + tuple(ad_batch)
                        + (as_of, as_of),
                    )
                )

    # 9. Return raw, traceable evidence. No performance conclusions here.
    return {
        "case_id": case_id,
        "campaign_id": campaign_id,
        "as_of": as_of,
        "scopes": _sort_rows(scopes, "scope_id"),
        "ads": _sort_rows(ads, "ad_source", "ad_id"),
        "deliveries": _sort_rows(deliveries, "delivery_date", "delivery_id"),
        "outcome_reports": _sort_rows(
            outcome_reports,
            "delivery_id",
            "event",
            "reported_on",
        ),
        "secondary_reports": _sort_rows(
            secondary_reports,
            "delivery_id",
            "metric",
            "reported_on",
        ),
        "ab_tests": _sort_rows(
            ab_tests,
            "comparison_id",
            "arm_id",
            "delivery_id",
        ),
        "video_segment_metrics": _sort_rows(
            video_segment_metrics,
            "delivery_id",
            "segment_start_ms",
            "reported_on",
        ),
        "ad_limits": _sort_rows(
            ad_limits,
            "scope_id",
            "ad_id",
            "effective_on",
            "reported_on",
        ),
    }