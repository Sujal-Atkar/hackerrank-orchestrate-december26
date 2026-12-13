
"""Case-scoped, read-only evidence tools for the marketing agent."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.tool_loop import ToolSpec


class ToolArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BriefSectionArgs(ToolArguments):
    section: str = Field(min_length=2, max_length=120)


class ABTestDetailArgs(ToolArguments):
    comparison_id: str = Field(min_length=1, max_length=100)


class CreativeDossierArgs(ToolArguments):
    ad_variant_id: str = Field(min_length=1, max_length=100)


def _brief_section(brief: str, requested_section: str) -> dict[str, Any]:
    lines = brief.splitlines()
    requested = requested_section.strip().lower()

    headings = []

    for index, line in enumerate(lines):
        stripped = line.strip()

        if stripped.startswith("#"):
            title = stripped.lstrip("#").strip()

            if title:
                headings.append((index, title))

    for position, (start, title) in enumerate(headings):
        normalized = title.lower()

        if requested not in normalized and normalized not in requested:
            continue

        end = (
            headings[position + 1][0]
            if position + 1 < len(headings)
            else len(lines)
        )

        return {
            "section_title": title,
            "content": "\n".join(lines[start:end]).strip(),
        }

    return {
        "section_title": None,
        "content": None,
        "message": "No matching section heading found.",
        "available_sections": [title for _, title in headings],
    }


def _rows_for_delivery_ids(rows, delivery_ids):
    return [
        row for row in rows
        if row.get("delivery_id") in delivery_ids
    ]


def build_evidence_tools(case_context):
    evidence = case_context.evidence
    request = case_context.request

    case_id = str(request["case_id"])
    campaign_id = str(request["campaign_id"])
    as_of = str(request["as_of"])

    brief = case_context.campaign_brief

    ads = evidence.get("ads", [])
    deliveries = evidence.get("deliveries", [])
    scopes = evidence.get("scopes", [])
    outcomes = evidence.get("outcome_reports", [])
    secondary = evidence.get("secondary_reports", [])
    ab_tests = evidence.get("ab_tests", [])
    video_metrics = evidence.get("video_segment_metrics", [])

    campaign_ads = {
        str(row["ad_id"]): row
        for row in ads
        if row.get("ad_id") is not None
        and row.get("ad_source") == "campaign"
    }

    valid_scope_ids = {
        str(row["scope_id"])
        for row in scopes
        if row.get("scope_id") is not None
    }

    valid_delivery_ids = {
        str(row["delivery_id"])
        for row in deliveries
        if row.get("delivery_id") is not None
        and str(row.get("scope_id")) in valid_scope_ids
        and str(row.get("ad_id")) in campaign_ads
    }

    # Build a case-scoped comparison catalogue. A comparison is exposed
    # only if its linked deliveries belong to this case and campaign.
    comparison_delivery_ids = {}

    for row in ab_tests:
        comparison_id = row.get("comparison_id")
        delivery_id = row.get("delivery_id")

        if comparison_id is None or delivery_id is None:
            continue

        comparison_id = str(comparison_id)
        delivery_id = str(delivery_id)

        if delivery_id not in valid_delivery_ids:
            continue

        comparison_delivery_ids.setdefault(
            comparison_id, set()
        ).add(delivery_id)

    def get_brief_section(section):
        return {
            "case_id": case_id,
            "campaign_id": campaign_id,
            "section": _brief_section(brief, section),
        }

    def get_ab_test_detail(comparison_id):
        comparison_id = str(comparison_id)
        allowed_delivery_ids = comparison_delivery_ids.get(comparison_id)

        if not allowed_delivery_ids:
            return {
                "error": "Comparison not found in this case's campaign evidence.",
                "comparison_id": comparison_id,
            }

        test_rows = [
            row for row in ab_tests
            if str(row.get("comparison_id")) == comparison_id
            and str(row.get("delivery_id")) in allowed_delivery_ids
        ]

        test_deliveries = [
            row for row in deliveries
            if str(row.get("delivery_id")) in allowed_delivery_ids
        ]

        test_outcomes = _rows_for_delivery_ids(
            outcomes, allowed_delivery_ids
        )

        test_secondary = _rows_for_delivery_ids(
            secondary, allowed_delivery_ids
        )

        test_scopes = {
            str(row.get("scope_id"))
            for row in test_deliveries
        }

        scope_details = [
            row for row in scopes
            if str(row.get("scope_id")) in test_scopes
        ]

        return {
            "case_id": case_id,
            "campaign_id": campaign_id,
            "comparison_id": comparison_id,
            "as_of": as_of,
            "design": test_rows,
            "deliveries": test_deliveries,
            "outcome_reports": test_outcomes,
            "secondary_reports": test_secondary,
            "scopes": scope_details,
            "limitations": [
                "A/B assignments describe test design, not test results.",
                "Interpret outcomes and secondary metrics using report dates and settlement status.",
                "Do not claim causality unless the varied element is isolated and held-fixed conditions support it.",
            ],
        }

    def get_creative_dossier(ad_variant_id):
        ad_variant_id = str(ad_variant_id)
        ad = campaign_ads.get(ad_variant_id)

        if ad is None:
            return {
                "error": "Ad not found in this case's campaign evidence.",
                "ad_variant_id": ad_variant_id,
            }

        ad_deliveries = [
            row for row in deliveries
            if str(row.get("ad_id")) == ad_variant_id
            and str(row.get("delivery_id")) in valid_delivery_ids
        ]

        delivery_ids = {
            str(row["delivery_id"])
            for row in ad_deliveries
        }

        ad_outcomes = _rows_for_delivery_ids(
            outcomes, delivery_ids
        )

        ad_secondary = _rows_for_delivery_ids(
            secondary, delivery_ids
        )

        ad_video = _rows_for_delivery_ids(
            video_metrics, delivery_ids
        )

        scope_ids = {
            str(row.get("scope_id"))
            for row in ad_deliveries
        }

        scope_details = [
            row for row in scopes
            if str(row.get("scope_id")) in scope_ids
        ]

        return {
            "case_id": case_id,
            "campaign_id": campaign_id,
            "as_of": as_of,
            "ad": ad,
            "deliveries": ad_deliveries,
            "outcome_reports": ad_outcomes,
            "secondary_reports": ad_secondary,
            "video_segments": ad_video,
            "scopes": scope_details,
            "limitations": [
                "Only evidence available by the case cutoff is included.",
                "Historical report snapshots must not be summed.",
                "Video timestamps are offsets in milliseconds from the original video.",
                "Do not infer creative performance from impressions or clicks alone when the requested objective is outcomes.",
            ],
        }

    return [
        ToolSpec(
            name="get_brief_section",
            description=(
                "Retrieve a named section from the current campaign brief. "
                "Use this to inspect campaign goals, audience, constraints "
                "or success criteria."
            ),
            args_model=BriefSectionArgs,
            handler=get_brief_section,
        ),
        ToolSpec(
            name="get_ab_test_detail",
            description=(
                "Retrieve the design and linked delivery, primary outcome, "
                "secondary metric and scope evidence for an existing A/B "
                "comparison in the current case."
            ),
            args_model=ABTestDetailArgs,
            handler=get_ab_test_detail,
        ),
        ToolSpec(
            name="get_creative_dossier",
            description=(
                "Retrieve a campaign ad's copy, CTA, media path, linked "
                "delivery performance, outcome reports, secondary reports, "
                "video segments and scope evidence from the current case."
            ),
            args_model=CreativeDossierArgs,
            handler=get_creative_dossier,
        ),
    ]
