
"""Tests for the manual Gemini tool-calling loop."""

from dataclasses import dataclass
from typing import Any

import pytest
from pydantic import BaseModel, ConfigDict, Field

from app.tool_loop import (
    ManualToolLoop,
    ToolExecutionError,
    ToolSpec,
)


class LookupArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: int = Field(gt=0)


@dataclass
class FakeStep:
    type: str
    id: str = ""
    name: str = ""
    arguments: Any = None


@dataclass
class FakeInteraction:
    id: str
    steps: list[FakeStep]
    output_text: str | None = None


class FakeGeminiClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def create_interaction(self, **kwargs):
        self.calls.append(kwargs)

        if not self.responses:
            raise AssertionError("Unexpected Gemini interaction.")

        return self.responses.pop(0)


def build_tool(handler=None):
    if handler is None:
        handler = lambda item_id: {"item_id": item_id}

    return ToolSpec(
        name="lookup_item",
        description="Look up an item.",
        args_model=LookupArgs,
        handler=handler,
    )


def test_valid_tool_call_returns_result_to_gemini():
    client = FakeGeminiClient([
        FakeInteraction(
            id="interaction-1",
            steps=[
                FakeStep(
                    type="function_call",
                    id="call-1",
                    name="lookup_item",
                    arguments={"item_id": 10},
                )
            ],
        ),
        FakeInteraction(
            id="interaction-2",
            steps=[
                FakeStep(type="model_output")
            ],
            output_text="Item 10 was found.",
        ),
    ])

    loop = ManualToolLoop(client, [build_tool()])

    result = loop.run("Find item 10.", "Test instruction.")

    assert result.output_text == "Item 10 was found."
    assert result.rounds == 1
    assert len(result.tool_calls) == 1
    assert result.tool_calls[0]["tool"] == "lookup_item"
    assert result.tool_calls[0]["result"]["result"]["item_id"] == 10

    second_call = client.calls[1]

    assert second_call["previous_interaction_id"] == "interaction-1"

    function_result = second_call["prompt"][0]

    assert function_result["type"] == "function_result"
    assert function_result["call_id"] == "call-1"


def test_unknown_tool_is_not_executed():
    executed = []

    def handler(item_id):
        executed.append(item_id)
        return {"item_id": item_id}

    client = FakeGeminiClient([
        FakeInteraction(
            id="interaction-1",
            steps=[
                FakeStep(
                    type="function_call",
                    id="call-1",
                    name="delete_everything",
                    arguments={"item_id": 10},
                )
            ],
        ),
        FakeInteraction(
            id="interaction-2",
            steps=[FakeStep(type="model_output")],
            output_text="Unknown tool rejected.",
        ),
    ])

    loop = ManualToolLoop(
        client,
        [build_tool(handler)],
    )

    result = loop.run("Test.", "Instruction.")

    assert executed == []
    assert result.tool_calls[0]["result"]["error"].startswith(
        "Tool 'delete_everything' is not registered."
    )


def test_invalid_arguments_are_rejected():
    executed = []

    def handler(item_id):
        executed.append(item_id)
        return {}

    client = FakeGeminiClient([
        FakeInteraction(
            id="interaction-1",
            steps=[
                FakeStep(
                    type="function_call",
                    id="call-1",
                    name="lookup_item",
                    arguments={"item_id": -1},
                )
            ],
        ),
        FakeInteraction(
            id="interaction-2",
            steps=[FakeStep(type="model_output")],
            output_text="Invalid arguments rejected.",
        ),
    ])

    loop = ManualToolLoop(client, [build_tool(handler)])

    result = loop.run("Test.", "Instruction.")

    assert executed == []
    assert result.tool_calls[0]["result"]["error"] == (
        "Invalid tool arguments."
    )


def test_extra_arguments_are_rejected():
    executed = []

    def handler(item_id):
        executed.append(item_id)
        return {}

    client = FakeGeminiClient([
        FakeInteraction(
            id="interaction-1",
            steps=[
                FakeStep(
                    type="function_call",
                    id="call-1",
                    name="lookup_item",
                    arguments={
                        "item_id": 10,
                        "unexpected": "value",
                    },
                )
            ],
        ),
        FakeInteraction(
            id="interaction-2",
            steps=[FakeStep(type="model_output")],
            output_text="Extra arguments rejected.",
        ),
    ])

    loop = ManualToolLoop(client, [build_tool(handler)])

    result = loop.run("Test.", "Instruction.")

    assert executed == []
    assert result.tool_calls[0]["result"]["error"] == (
        "Invalid tool arguments."
    )


def test_tool_exception_is_returned_safely():
    def failing_handler(item_id):
        raise RuntimeError("Database unavailable")

    client = FakeGeminiClient([
        FakeInteraction(
            id="interaction-1",
            steps=[
                FakeStep(
                    type="function_call",
                    id="call-1",
                    name="lookup_item",
                    arguments={"item_id": 10},
                )
            ],
        ),
        FakeInteraction(
            id="interaction-2",
            steps=[FakeStep(type="model_output")],
            output_text="Tool failed.",
        ),
    ])

    loop = ManualToolLoop(
        client,
        [build_tool(failing_handler)],
    )

    result = loop.run("Test.", "Instruction.")

    tool_result = result.tool_calls[0]["result"]

    assert tool_result["error"] == "Tool execution failed."
    assert tool_result["details"] == "Database unavailable"


def test_duplicate_call_ids_are_rejected():
    client = FakeGeminiClient([
        FakeInteraction(
            id="interaction-1",
            steps=[
                FakeStep(
                    type="function_call",
                    id="duplicate",
                    name="lookup_item",
                    arguments={"item_id": 1},
                ),
                FakeStep(
                    type="function_call",
                    id="duplicate",
                    name="lookup_item",
                    arguments={"item_id": 2},
                ),
            ],
        ),
    ])

    loop = ManualToolLoop(client, [build_tool()])

    with pytest.raises(
        ToolExecutionError,
        match="Duplicate tool call ID",
    ):
        loop.run("Test.", "Instruction.")


def test_maximum_tool_rounds_are_enforced():
    client = FakeGeminiClient([
        FakeInteraction(
            id="interaction-1",
            steps=[
                FakeStep(
                    type="function_call",
                    id="call-1",
                    name="lookup_item",
                    arguments={"item_id": 1},
                )
            ],
        ),
        FakeInteraction(
            id="interaction-2",
            steps=[
                FakeStep(
                    type="function_call",
                    id="call-2",
                    name="lookup_item",
                    arguments={"item_id": 2},
                )
            ],
        ),
    ])

    loop = ManualToolLoop(
        client,
        [build_tool()],
        max_tool_rounds=1,
    )

    with pytest.raises(
        ToolExecutionError,
        match="Maximum tool-calling rounds reached",
    ):
        loop.run("Test.", "Instruction.")


def test_maximum_total_tool_calls_are_enforced():
    client = FakeGeminiClient([
        FakeInteraction(
            id="interaction-1",
            steps=[
                FakeStep(
                    type="function_call",
                    id="call-1",
                    name="lookup_item",
                    arguments={"item_id": 1},
                ),
                FakeStep(
                    type="function_call",
                    id="call-2",
                    name="lookup_item",
                    arguments={"item_id": 2},
                ),
            ],
        ),
    ])

    loop = ManualToolLoop(
        client,
        [build_tool()],
        max_tool_rounds=3,
        max_tool_calls=1,
    )

    with pytest.raises(
        ToolExecutionError,
        match="Maximum total tool calls reached",
    ):
        loop.run("Test.", "Instruction.")


def test_final_text_without_tool_calls_returns_immediately():
    client = FakeGeminiClient([
        FakeInteraction(
            id="interaction-1",
            steps=[FakeStep(type="model_output")],
            output_text="No additional evidence is needed.",
        )
    ])

    loop = ManualToolLoop(client, [build_tool()])

    result = loop.run("Test.", "Instruction.")

    assert result.output_text == "No additional evidence is needed."
    assert result.rounds == 0
    assert result.tool_calls == []
    assert len(client.calls) == 1


def test_duplicate_tool_names_are_rejected():
    with pytest.raises(ValueError, match="Duplicate tool name"):
        ManualToolLoop(
            FakeGeminiClient([]),
            [build_tool(), build_tool()],
        )
