
"""Service layer connecting Gemini to marketing-agent tasks."""

import json
from typing import Any

from app.gemini_client import GeminiClient
from app.llm_models import (
    RequestInterpretation,
    CreativeAnalysis,
    ComparisonAnalysis,
    FinalReasoning,
)
from app.prompts import (
    REQUEST_INTERPRETATION_PROMPT,
    CREATIVE_ANALYSIS_PROMPT,
    COMPARISON_ANALYSIS_PROMPT,
    FINAL_REASONING_PROMPT,
    BASE_SYSTEM_INSTRUCTION,
)


class MarketingLLMService:
    """Runs structured marketing analysis using Gemini."""

    def __init__(self, gemini_client: GeminiClient):
        self.gemini = gemini_client

    @staticmethod
    def _serialize(data: Any) -> str:
        """Convert Python data into readable JSON."""

        return json.dumps(
            data,
            indent=2,
            ensure_ascii=False,
            default=str,
        )

    def interpret_request(
        self,
        case_context: dict,
    ) -> RequestInterpretation:
        """Interpret the marketing request and its constraints."""

        prompt = REQUEST_INTERPRETATION_PROMPT.format(
            case_context=self._serialize(case_context),
        )

        return self.gemini.generate_structured(
            prompt=prompt,
            response_schema=RequestInterpretation,
            system_instruction=BASE_SYSTEM_INSTRUCTION,
            task="request_interpretation",
            temperature=0.1,
        )

    def analyze_creative(
        self,
        case_context: dict,
        creative_evidence: dict,
    ) -> CreativeAnalysis:
        """Analyze available campaign creative materials."""

        prompt = CREATIVE_ANALYSIS_PROMPT.format(
            case_context=self._serialize(case_context),
            creative_evidence=self._serialize(creative_evidence),
        )

        return self.gemini.generate_structured(
            prompt=prompt,
            response_schema=CreativeAnalysis,
            system_instruction=BASE_SYSTEM_INSTRUCTION,
            task="creative_analysis",
            temperature=0.2,
        )

    def analyze_comparisons(
        self,
        case_context: dict,
        comparison_evidence: dict,
    ) -> ComparisonAnalysis:
        """Analyze completed A/B tests and potential experiments."""

        prompt = COMPARISON_ANALYSIS_PROMPT.format(
            case_context=self._serialize(case_context),
            comparison_evidence=self._serialize(comparison_evidence),
        )

        return self.gemini.generate_structured(
            prompt=prompt,
            response_schema=ComparisonAnalysis,
            system_instruction=BASE_SYSTEM_INSTRUCTION,
            task="comparison_analysis",
            temperature=0.1,
        )

    def generate_reasoning(
        self,
        case_context: dict,
        decision_packet: dict,
        creative_analysis: CreativeAnalysis,
        comparison_analysis: ComparisonAnalysis,
    ) -> FinalReasoning:
        """Generate the final explanation from Python decisions."""

        prompt = FINAL_REASONING_PROMPT.format(
            case_context=self._serialize(case_context),
            decision_packet=self._serialize(decision_packet),
            creative_analysis=self._serialize(
                creative_analysis.model_dump()
            ),
            comparison_analysis=self._serialize(
                comparison_analysis.model_dump()
            ),
        )

        return self.gemini.generate_structured(
            prompt=prompt,
            response_schema=FinalReasoning,
            system_instruction=BASE_SYSTEM_INSTRUCTION,
            task="final_reasoning",
            temperature=0.1,
        )
