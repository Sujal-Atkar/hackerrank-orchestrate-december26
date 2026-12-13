
"""Live smoke test for Gemini structured output and manual tool calling."""

import os
from typing import Literal

from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict

from app.gemini_client import GeminiClient
from app.tool_loop import ManualToolLoop, ToolSpec


class SmokeResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"]
    answer: str


class LookupArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: Literal["status"]


def main():
    load_dotenv()

    api_key = os.getenv("GEMINI_API_KEY")
    model = os.getenv("GEMINI_MODEL", "gemini-4-hydrogen")

    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY was not found. Check the local .env file."
        )

    client = GeminiClient(api_key=api_key, model=model)

    try:
        print(f"Testing Gemini model: {model}")

        # Test 1: Structured output
        structured = client.generate_structured(
            prompt=(
                "Return status 'ok' and answer 'structured output verified'. "
                "Do not add anything else."
            ),
            response_schema=SmokeResponse,
            task="smoke_structured_output",
            temperature=0,
            max_output_tokens=512,
        )

        print("STRUCTURED OUTPUT: PASS")
        print(structured.model_dump())

        # Test 2: Actual manual function calling
        def lookup_status(key: str):
            if key != "status":
                raise ValueError("Unexpected key.")
            return {"status": "tool execution verified"}

        tool = ToolSpec(
            name="lookup_status",
            description="Retrieve the smoke-test status. The only valid key is status.",
            args_model=LookupArguments,
            handler=lookup_status,
        )

        loop = ManualToolLoop(
            gemini_client=client,
            tools=[tool],
            max_tool_rounds=3,
            max_tool_calls=3,
        )

        result = loop.run(
            prompt=(
                "You must call lookup_status with key='status'. "
                "After receiving its result, summarize the returned status "
                "in one short sentence. Do not guess the result."
            ),
            system_instruction=(
                "You are testing a function-calling integration. "
                "Call the registered tool before answering."
            ),
            temperature=0,
            max_output_tokens=256,
        )

        if not result.tool_calls:
            raise RuntimeError(
                "Gemini returned no tool calls. Manual tool calling was not verified."
            )

        print("MANUAL TOOL CALLING: PASS")
        print("Tool calls:", len(result.tool_calls))
        print("Rounds:", result.rounds)
        print("Final response:", result.output_text)

        print("\nUSAGE RECORDS:")
        for record in client.get_usage_records():
            print(record)

        print("\nGEMINI INTEGRATION: PASS")

    finally:
        client.close()


if __name__ == "__main__":
    main()
