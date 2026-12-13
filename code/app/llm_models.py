
"""Pydantic schemas for Gemini-generated marketing analysis."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    """Base model that rejects unexpected fields."""

    model_config = ConfigDict(extra="forbid")


class RequestInterpretation(StrictModel):
    """Interpretation of the marketing request."""

    request_type: str = Field(
        description="Type of decision requested, such as optimization, diagnosis or testing."
    )

    objective_summary: str = Field(
        description="Plain-language summary of the requested marketing objective."
    )

    primary_metric: str = Field(
        description="Primary success metric explicitly relevant to the request."
    )

    secondary_metric: str | None = Field(
        default=None,
        description="Secondary constraint or metric, if applicable."
    )

    constraints: list[str] = Field(
        default_factory=list,
        description="Relevant constraints expressed in the request or campaign brief."
    )

    required_evidence: list[str] = Field(
        default_factory=list,
        description="Evidence categories needed to support the decision."
    )

    ambiguities: list[str] = Field(
        default_factory=list,
        description="Unclear or conflicting details that require attention."
    )

    needs_abstention: bool = Field(
        default=False,
        description="True when the request cannot be interpreted safely."
    )

    abstention_reason: str | None = Field(
        default=None,
        description="Reason for abstaining, if applicable."
    )


class CreativeRecommendation(StrictModel):
    """One proposed creative improvement."""

    ad_variant_id: str = Field(
        description="Existing ad variant identifier from supplied evidence."
    )

    element: str = Field(
        description="Creative element being discussed, such as headline, CTA or visual."
    )

    proposed_change: str = Field(
        description="Specific proposed improvement."
    )

    reference: str = Field(
        description="Exact supporting copy line, image detail or video timestamp."
    )

    claim_type: Literal[
        "observed",
        "associated",
        "experimentally_supported",
        "hypothesis",
    ] = Field(
        description="Evidence strength of the recommendation."
    )

    evidence_source_ids: list[str] = Field(
        default_factory=list,
        description="Source record identifiers supporting this recommendation."
    )


class CreativeAnalysis(StrictModel):
    """Creative analysis for the current marketing case."""

    recommendations: list[CreativeRecommendation] = Field(
        default_factory=list
    )

    key_findings: list[str] = Field(
        default_factory=list,
        description="Important observations grounded in supplied creative evidence."
    )

    limitations: list[str] = Field(
        default_factory=list,
        description="Missing creative information or evidence limitations."
    )


class ComparisonFinding(StrictModel):
    """Analysis of a completed or proposed experiment."""

    status: Literal["analyzed", "proposed"]

    comparison_id: str | None = Field(
        default=None,
        description="Existing comparison identifier, or null for a proposed test."
    )

    arms: list[str] = Field(
        description="Experiment arms being compared or proposed."
    )

    varied: list[str] = Field(
        description="Variables intentionally changed between arms."
    )

    held_fixed: list[str] = Field(
        description="Variables held constant between arms."
    )

    finding: str | None = Field(
        default=None,
        description="Evidence-based finding for a completed comparison."
    )

    decision_rule: str | None = Field(
        default=None,
        description="Rule for deciding the winner of a proposed experiment."
    )

    evidence_source_ids: list[str] = Field(
        default_factory=list,
        description="Source record identifiers supporting this comparison."
    )


class ComparisonAnalysis(StrictModel):
    """Completed experiment findings and proposed experiments."""

    comparisons: list[ComparisonFinding] = Field(
        default_factory=list
    )

    limitations: list[str] = Field(
        default_factory=list
    )


class FinalReasoning(StrictModel):
    """Final qualitative explanation of the deterministic decision."""

    rationale: str = Field(
        description="Specific explanation of the decision using supplied evidence."
    )

    key_points: list[str] = Field(
        default_factory=list,
        description="Main reasons supporting the decision."
    )

    limitations: list[str] = Field(
        default_factory=list,
        description="Important uncertainties and evidence limitations."
    )

    evidence_source_ids: list[str] = Field(
        default_factory=list,
        description="Source record identifiers supporting the explanation."
    )
