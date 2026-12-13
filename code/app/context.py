
"""Build validated, case-specific context for the marketing agent."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.database import DatabaseStore
from app.retrieval import retrieve_case_evidence


CAMPAIGN_ID_PATTERN = re.compile(
    r"^\s*-\s*\*\*Campaign ID\*\*\s*`([^`]+)`\s*$",
    re.MULTILINE,
)

REQUIRED_REQUEST_FIELDS = (
    "case_id",
    "campaign_id",
    "as_of",
    "budget_usd",
    "objective",
    "success_event",
)


@dataclass(frozen=True)
class CaseContext:
    """Complete input context for one marketing decision."""

    request: dict[str, Any]
    campaign_brief: str
    campaign_brief_path: str
    evidence: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        """Return a serialization-friendly representation."""
        return {
            "request": self.request,
            "campaign_brief": self.campaign_brief,
            "campaign_brief_path": self.campaign_brief_path,
            "evidence": self.evidence,
        }


def get_campaign_brief_directory(
    brief_dir: str | Path | None = None,
) -> Path:
    """Resolve the campaign brief directory."""
    if brief_dir is not None:
        directory = Path(brief_dir).expanduser().resolve()
    else:
        repository_root = Path(__file__).resolve().parents[2]
        directory = repository_root / "dataset" / "campaign_briefs"

    if not directory.is_dir():
        raise FileNotFoundError(
            f"Campaign brief directory not found: {directory}"
        )

    return directory


def load_campaign_brief(
    campaign_id: str,
    brief_dir: str | Path | None = None,
) -> tuple[str, str]:
    """
    Find a campaign brief by its declared Campaign ID.

    The filename is not assumed to match the campaign ID.
    Every Markdown brief is inspected for its explicit ID.
    """
    if not campaign_id:
        raise ValueError("campaign_id cannot be empty.")

    directory = get_campaign_brief_directory(brief_dir)
    matches: list[Path] = []

    for path in sorted(directory.glob("*.md")):
        content = path.read_text(encoding="utf-8")
        declared_ids = CAMPAIGN_ID_PATTERN.findall(content)

        if campaign_id in declared_ids:
            if len(declared_ids) != 1:
                raise ValueError(
                    f"Brief {path.name} declares multiple campaign IDs."
                )

            matches.append(path)

    if not matches:
        raise FileNotFoundError(
            f"No campaign brief declares campaign ID '{campaign_id}'."
        )

    if len(matches) > 1:
        names = ", ".join(path.name for path in matches)
        raise ValueError(
            f"Campaign ID '{campaign_id}' appears in multiple briefs: {names}"
        )

    brief_path = matches[0]
    brief_content = brief_path.read_text(encoding="utf-8")

    return brief_content, str(brief_path)


def validate_request(request: dict[str, Any]) -> None:
    """Validate the minimum fields needed to construct case context."""
    if not isinstance(request, dict):
        raise TypeError("request must be a dictionary.")

    missing = [
        field
        for field in REQUIRED_REQUEST_FIELDS
        if field not in request or request[field] is None
        or str(request[field]).strip() == ""
    ]

    if missing:
        raise ValueError(
            "Request is missing required fields: " + ", ".join(missing)
        )

    if str(request["budget_usd"]).strip() == "":
        raise ValueError("budget_usd cannot be empty.")

    try:
        budget = float(request["budget_usd"])
    except (TypeError, ValueError) as exc:
        raise ValueError("budget_usd must be numeric.") from exc

    if budget < 0:
        raise ValueError("budget_usd cannot be negative.")


def build_case_context(
    store: DatabaseStore,
    request: dict[str, Any],
    brief_dir: str | Path | None = None,
) -> CaseContext:
    """Build the complete context required for one marketing request."""
    validate_request(request)

    case_id = str(request["case_id"])
    campaign_id = str(request["campaign_id"])
    as_of = str(request["as_of"])

    campaign_brief, brief_path = load_campaign_brief(
        campaign_id,
        brief_dir,
    )

    evidence = retrieve_case_evidence(
        store=store,
        case_id=case_id,
        campaign_id=campaign_id,
        as_of=as_of,
    )

    # Protect against accidentally attaching evidence from another case.
    if evidence["case_id"] != case_id:
        raise ValueError("Retrieved evidence has a mismatched case_id.")

    if evidence["campaign_id"] != campaign_id:
        raise ValueError("Retrieved evidence has a mismatched campaign_id.")

    return CaseContext(
        request=dict(request),
        campaign_brief=campaign_brief,
        campaign_brief_path=brief_path,
        evidence=evidence,
    )
