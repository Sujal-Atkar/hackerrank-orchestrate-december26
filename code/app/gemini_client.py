
"""Centralized Gemini Interactions API client."""

import json
import time
from typing import Any, TypeVar

from google import genai
from pydantic import BaseModel, ValidationError


T = TypeVar("T", bound=BaseModel)


class GeminiClient:
    """Handles Gemini Interactions, structured output and usage tracking."""

    def __init__(self, api_key: str, model: str):
        if not api_key:
            raise ValueError("Gemini API key is required.")

        if not model:
            raise ValueError("Gemini model name is required.")

        self.model = model
        self.client = genai.Client(api_key=api_key)
        self.usage_records: list[dict[str, Any]] = []

    @staticmethod
    def _read_usage_value(usage: Any, *names: str) -> int:
        """Read a usage value across SDK response versions."""

        if usage is None:
            return 0

        for name in names:
            value = getattr(usage, name, None)

            if value is not None:
                return int(value)

        if hasattr(usage, "model_dump"):
            data = usage.model_dump()

            for name in names:
                if data.get(name) is not None:
                    return int(data[name])

        return 0

    def _record_usage(
        self,
        task: str,
        response: Any,
        latency_ms: float,
    ) -> None:
        usage = getattr(response, "usage", None)

        self.usage_records.append({
            "task": task,
            "model": self.model,
            "interaction_id": getattr(response, "id", None),
            "latency_ms": round(latency_ms, 2),
            "input_tokens": self._read_usage_value(
                usage,
                "total_input_tokens",
                "input_tokens",
                "prompt_token_count",
            ),
            "output_tokens": self._read_usage_value(
                usage,
                "total_output_tokens",
                "output_tokens",
                "candidates_token_count",
            ),
            "total_tokens": self._read_usage_value(
                usage,
                "total_tokens",
            ),
        })

    def create_interaction(
        self,
        prompt: str | list[dict[str, Any]],
        system_instruction: str | None = None,
        tools: list[dict[str, Any]] | None = None,
        previous_interaction_id: str | None = None,
        response_format: dict[str, Any] | None = None,
        task: str = "interaction",
        temperature: float = 0.2,
        max_output_tokens: int = 2048,
    ) -> Any:
        """Create one Interactions API turn.

        Tool execution is deliberately left to the application.
        This method only sends the request and returns the response.
        """

        generation_config = {
            "temperature": temperature,
            "max_output_tokens": max_output_tokens,
        }

        kwargs: dict[str, Any] = {
            "model": self.model,
            "input": prompt,
            "generation_config": generation_config,
        }

        if system_instruction:
            kwargs["system_instruction"] = system_instruction

        if tools:
            kwargs["tools"] = tools

        if previous_interaction_id:
            kwargs["previous_interaction_id"] = previous_interaction_id

        if response_format:
            kwargs["response_format"] = response_format

        start_time = time.perf_counter()

        response = self.client.interactions.create(**kwargs)

        latency_ms = (time.perf_counter() - start_time) * 1000
        self._record_usage(task, response, latency_ms)

        return response

    def generate_text(
        self,
        prompt: str,
        system_instruction: str | None = None,
        task: str = "text_generation",
        temperature: float = 0.2,
        max_output_tokens: int = 2048,
    ) -> str:
        """Generate a normal text response."""

        response = self.create_interaction(
            prompt=prompt,
            system_instruction=system_instruction,
            task=task,
            temperature=temperature,
            max_output_tokens=max_output_tokens,
        )

        if not response.output_text:
            raise ValueError("Gemini returned an empty text response.")

        return response.output_text.strip()

    def generate_structured(
        self,
        prompt: str,
        response_schema: type[T],
        system_instruction: str | None = None,
        task: str = "structured_generation",
        temperature: float = 0.1,
        max_output_tokens: int = 2048,
    ) -> T:
        """Generate and validate a Pydantic structured response."""

        response_format = {
            "type": "text",
            "mime_type": "application/json",
            "schema": response_schema.model_json_schema(),
        }

        response = self.create_interaction(
            prompt=prompt,
            system_instruction=system_instruction,
            response_format=response_format,
            task=task,
            temperature=temperature,
            max_output_tokens=max_output_tokens,
        )

        output_text = response.output_text

        if not output_text:
            raise ValueError("Gemini returned an empty structured response.")

        try:
            return response_schema.model_validate_json(output_text)

        except (json.JSONDecodeError, ValidationError) as exc:
            raise ValueError(
                f"Gemini returned invalid structured output: {exc}"
            ) from exc

    def get_usage_records(self) -> list[dict[str, Any]]:
        """Return a copy of recorded API usage."""

        return [record.copy() for record in self.usage_records]

    def close(self) -> None:
        """Close the underlying SDK client."""

        self.client.close()
