
"""Controlled manual tool-calling loop for Gemini Interactions API."""

import json
from dataclasses import dataclass
from typing import Any, Callable

from pydantic import BaseModel, ValidationError


@dataclass(frozen=True)
class ToolSpec:
    """One explicitly registered tool."""

    name: str
    description: str
    args_model: type[BaseModel]
    handler: Callable[..., Any]

    def declaration(self) -> dict[str, Any]:
        return {
            "type": "function",
            "name": self.name,
            "description": self.description,
            "parameters": self.args_model.model_json_schema(),
        }


@dataclass
class ToolLoopResult:
    """Final model response and execution trace."""

    output_text: str
    interaction_id: str
    tool_calls: list[dict[str, Any]]
    rounds: int


class ToolExecutionError(Exception):
    """Raised when the tool loop cannot safely complete."""


class ManualToolLoop:
    """Executes only registered tools with validated arguments."""

    def __init__(
        self,
        gemini_client: Any,
        tools: list[ToolSpec],
        max_tool_rounds: int = 5,
        max_tool_calls: int = 10,
    ):
        if max_tool_rounds < 1:
            raise ValueError("max_tool_rounds must be at least 1.")

        if max_tool_calls < 1:
            raise ValueError("max_tool_calls must be at least 1.")

        self.gemini = gemini_client
        self.max_tool_rounds = max_tool_rounds
        self.max_tool_calls = max_tool_calls

        self.tools: dict[str, ToolSpec] = {}

        for tool in tools:
            if tool.name in self.tools:
                raise ValueError(f"Duplicate tool name: {tool.name}")

            self.tools[tool.name] = tool

    @staticmethod
    def _read_step(step: Any, key: str, default: Any = None) -> Any:
        if isinstance(step, dict):
            return step.get(key, default)

        return getattr(step, key, default)

    @staticmethod
    def _safe_result(value: Any) -> Any:
        """Convert tool output into JSON-compatible data."""

        if isinstance(value, BaseModel):
            value = value.model_dump(mode="json")

        try:
            return json.loads(json.dumps(value, default=str))
        except (TypeError, ValueError):
            return {"error": "Tool returned a non-serializable result."}

    def _execute_tool(self, name: str, arguments: Any) -> dict[str, Any]:
        """Validate and execute one registered tool."""

        tool = self.tools.get(name)

        if tool is None:
            return {"error": f"Tool '{name}' is not registered."}

        if not isinstance(arguments, dict):
            return {"error": "Tool arguments must be a JSON object."}

        try:
            validated = tool.args_model.model_validate(arguments)
        except ValidationError as exc:
            return {
                "error": "Invalid tool arguments.",
                "details": exc.errors(include_url=False),
            }

        try:
            result = tool.handler(**validated.model_dump())
            return {"result": self._safe_result(result)}
        except Exception as exc:
            return {
                "error": "Tool execution failed.",
                "details": str(exc)[:500],
            }

    def run(
        self,
        prompt: str,
        system_instruction: str,
        temperature: float = 0.1,
        max_output_tokens: int = 4096,
    ) -> ToolLoopResult:
        """Run the model/tool cycle until Gemini returns final text."""

        declarations = [
            tool.declaration()
            for tool in self.tools.values()
        ]

        interaction = self.gemini.create_interaction(
            prompt=prompt,
            system_instruction=system_instruction,
            tools=declarations,
            task="agent_tool_loop",
            temperature=temperature,
            max_output_tokens=max_output_tokens,
        )

        tool_trace: list[dict[str, Any]] = []
        executed_call_ids: set[str] = set()
        total_calls = 0

        for round_number in range(self.max_tool_rounds + 1):
            steps = getattr(interaction, "steps", None) or []

            function_calls = [
                step
                for step in steps
                if self._read_step(step, "type") == "function_call"
            ]

            if not function_calls:
                output_text = getattr(interaction, "output_text", None)

                if not output_text:
                    raise ToolExecutionError(
                        "Gemini returned neither tool calls nor final text."
                    )

                return ToolLoopResult(
                    output_text=output_text.strip(),
                    interaction_id=interaction.id,
                    tool_calls=tool_trace,
                    rounds=round_number,
                )

            if round_number >= self.max_tool_rounds:
                raise ToolExecutionError(
                    "Maximum tool-calling rounds reached."
                )

            function_results = []

            for step in function_calls:
                total_calls += 1

                if total_calls > self.max_tool_calls:
                    raise ToolExecutionError(
                        "Maximum total tool calls reached."
                    )

                name = self._read_step(step, "name")
                call_id = self._read_step(step, "id")
                arguments = self._read_step(step, "arguments", {})

                if not name or not call_id:
                    raise ToolExecutionError(
                        "Gemini returned a tool call without a name or ID."
                    )

                if call_id in executed_call_ids:
                    raise ToolExecutionError(
                        f"Duplicate tool call ID: {call_id}"
                    )

                executed_call_ids.add(call_id)

                result = self._execute_tool(name, arguments)

                tool_trace.append({
                    "round": round_number + 1,
                    "tool": name,
                    "call_id": call_id,
                    "arguments": self._safe_result(arguments),
                    "result": result,
                })

                function_results.append({
                    "type": "function_result",
                    "call_id": call_id,
                    "name": name,
                    "result": result,
                })

            interaction = self.gemini.create_interaction(
                prompt=function_results,
                tools=declarations,
                previous_interaction_id=interaction.id,
                task="agent_tool_result",
                temperature=temperature,
                max_output_tokens=max_output_tokens,
            )

        raise ToolExecutionError("Tool loop ended unexpectedly.")
