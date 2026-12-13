
"""Orchestration layer for the AI marketing allocation agent."""

from dataclasses import dataclass
from typing import Any

from app.llm_service import MarketingLLMService
from app.llm_models import (
    RequestInterpretation,
    CreativeAnalysis,
    ComparisonAnalysis,
    FinalReasoning,
)


@dataclass
class AgentAnalysisResult:
    """Contains all qualitative outputs generated for one case."""

    interpretation: RequestInterpretation
    creative_analysis: CreativeAnalysis | None = None
    comparison_analysis: ComparisonAnalysis | None = None
    final_reasoning: FinalReasoning | None = None
    status: str = "completed"
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Convert the result into a serializable dictionary."""

        return {
            "interpretation": self.interpretation.model_dump(),
            "creative_analysis": (
                self.creative_analysis.model_dump()
                if self.creative_analysis else None
            ),
            "comparison_analysis": (
                self.comparison_analysis.model_dump()
                if self.comparison_analysis else None
            ),
            "final_reasoning": (
                self.final_reasoning.model_dump()
                if self.final_reasoning else None
            ),
            "status": self.status,
            "error": self.error,
        }


class MarketingAgent:
    """Coordinates Gemini reasoning tasks for a marketing case."""

    def __init__(self, llm_service: MarketingLLMService):
        self.llm = llm_service

    def analyze_case(
        self,
        case_context: dict,
        creative_evidence: dict,
        comparison_evidence: dict,
        decision_packet: dict,
    ) -> AgentAnalysisResult:
        """Run the qualitative analysis workflow for one case."""

        # Stage 1: Understand the marketing request.
        interpretation = self.llm.interpret_request(
            case_context=case_context,
        )

        if interpretation.needs_abstention:
            return AgentAnalysisResult(
                interpretation=interpretation,
                status="abstained",
                error=interpretation.abstention_reason,
            )

        # Stage 2: Analyze campaign creative materials.
        creative_analysis = self.llm.analyze_creative(
            case_context=case_context,
            creative_evidence=creative_evidence,
        )

        # Stage 3: Analyze completed and proposed experiments.
        comparison_analysis = self.llm.analyze_comparisons(
            case_context=case_context,
            comparison_evidence=comparison_evidence,
        )

        # Stage 4: Explain Python's deterministic decision.
        final_reasoning = self.llm.generate_reasoning(
            case_context=case_context,
            decision_packet=decision_packet,
            creative_analysis=creative_analysis,
            comparison_analysis=comparison_analysis,
        )

        return AgentAnalysisResult(
            interpretation=interpretation,
            creative_analysis=creative_analysis,
            comparison_analysis=comparison_analysis,
            final_reasoning=final_reasoning,
            status="completed",
        )
