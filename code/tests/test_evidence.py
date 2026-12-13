
from types import SimpleNamespace

from app.evidence_tool import build_evidence_tools


def make_context():
    request = {
        "case_id": "CASE-1",
        "campaign_id": "CAMPAIGN-1",
        "as_of": "2026-12-10",
    }

    evidence = {
        "ads": [
            {
                "ad_id": "AD-1",
                "ad_source": "campaign",
                "ad_copy": "Campaign ad copy",
            },
            {
                "ad_id": "PEER-1",
                "ad_source": "peer",
                "ad_copy": "Peer ad copy",
            },
        ],
        "scopes": [
            {"scope_id": "SCOPE-1"},
            {"scope_id": "SCOPE-2"},
        ],
        "deliveries": [
            {
                "delivery_id": "DEL-1",
                "ad_id": "AD-1",
                "scope_id": "SCOPE-1",
            },
            {
                "delivery_id": "DEL-2",
                "ad_id": "PEER-1",
                "scope_id": "SCOPE-1",
            },
            {
                "delivery_id": "DEL-3",
                "ad_id": "AD-1",
                "scope_id": "SCOPE-2",
            },
        ],
        "outcome_reports": [
            {"outcome_report_id": "OUT-1", "delivery_id": "DEL-1"},
            {"outcome_report_id": "OUT-2", "delivery_id": "DEL-2"},
            {"outcome_report_id": "OUT-3", "delivery_id": "DEL-3"},
        ],
        "secondary_reports": [
            {"secondary_report_id": "SEC-1", "delivery_id": "DEL-1"},
            {"secondary_report_id": "SEC-2", "delivery_id": "DEL-2"},
        ],
        "ab_tests": [
            {"comparison_id": "TEST-1", "delivery_id": "DEL-1"},
            {"comparison_id": "TEST-1", "delivery_id": "DEL-2"},
            {"comparison_id": "TEST-2", "delivery_id": "DEL-3"},
        ],
        "video_segment_metrics": [
            {"segment_report_id": "VID-1", "delivery_id": "DEL-1"},
        ],
    }

    return SimpleNamespace(
        request=request,
        campaign_brief=(
            "# Campaign\nGoal text\n"
            "## Audience\nAudience text\n"
            "## Constraints\nConstraint text"
        ),
        evidence=evidence,
    )


def tool_handlers(context):
    return {
        tool.name: tool.handler
        for tool in build_evidence_tools(context)
    }


def test_brief_section_returns_matching_section():
    handlers = tool_handlers(make_context())

    result = handlers["get_brief_section"]("Audience")

    assert result["section"]["section_title"] == "Audience"
    assert "Audience text" in result["section"]["content"]


def test_brief_section_returns_available_headings_when_missing():
    handlers = tool_handlers(make_context())

    result = handlers["get_brief_section"]("Nonexistent section")

    assert result["section"]["content"] is None
    assert "Audience" in result["section"]["available_sections"]


def test_creative_dossier_returns_only_campaign_ad_deliveries():
    handlers = tool_handlers(make_context())

    result = handlers["get_creative_dossier"]("AD-1")

    assert result["ad"]["ad_id"] == "AD-1"
    assert {
        row["delivery_id"] for row in result["deliveries"]
    } == {"DEL-1", "DEL-3"}

    assert {
        row["delivery_id"] for row in result["outcome_reports"]
    } == {"DEL-1", "DEL-3"}


def test_creative_dossier_rejects_peer_ad():
    handlers = tool_handlers(make_context())

    result = handlers["get_creative_dossier"]("PEER-1")

    assert "error" in result
    assert result["deliveries"] if "deliveries" in result else True


def test_creative_dossier_rejects_unknown_ad():
    handlers = tool_handlers(make_context())

    result = handlers["get_creative_dossier"]("UNKNOWN")

    assert "error" in result


def test_ab_test_excludes_peer_delivery():
    handlers = tool_handlers(make_context())

    result = handlers["get_ab_test_detail"]("TEST-1")

    assert {
        row["delivery_id"] for row in result["deliveries"]
    } == {"DEL-1"}

    assert {
        row["delivery_id"] for row in result["design"]
    } == {"DEL-1"}


def test_ab_test_rejects_comparison_outside_case_campaign_evidence():
    handlers = tool_handlers(make_context())

    result = handlers["get_ab_test_detail"]("NOT-IN-CASE")

    assert "error" in result


def test_dossier_includes_case_and_cutoff():
    handlers = tool_handlers(make_context())

    result = handlers["get_creative_dossier"]("AD-1")

    assert result["case_id"] == "CASE-1"
    assert result["campaign_id"] == "CAMPAIGN-1"
    assert result["as_of"] == "2026-12-10"
