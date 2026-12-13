
"""Run the Gemini evidence agent against one real sample marketing case."""

import csv
import json
import os
from dataclasses import asdict
from pathlib import Path

from dotenv import load_dotenv

from app.agent_runtime import AgentEvidenceSession
from app.context import build_case_context
from app.database import DatabaseStore
from app.gemini_client import GeminiClient


ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "dataset"
SAMPLE_REQUESTS = DATASET / "sample_marketing_requests.csv"
TRACE_DIR = Path(__file__).resolve().parent / "traces"


def load_first_request():
    with SAMPLE_REQUESTS.open(
        "r", encoding="utf-8-sig", newline=""
    ) as file:
        reader = csv.DictReader(file)
        request = next(reader, None)

    if request is None:
        raise RuntimeError("Sample request CSV is empty.")

    return request


def main():
    load_dotenv(ROOT / ".env")

    api_key = os.getenv("GEMINI_API_KEY")
    model = os.getenv("GEMINI_MODEL", "gemini-4-hydrogen")

    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is missing from .env")

    request = load_first_request()

    print("=" * 55)
    print("REAL MARKETING CASE TEST")
    print("=" * 55)
    print("CASE:", request["case_id"])
    print("CAMPAIGN:", request["campaign_id"])
    print("OBJECTIVE:", request["objective"])
    print("AS OF:", request["as_of"])

    store = DatabaseStore()
    client = GeminiClient(api_key=api_key, model=model)

    try:
        context = build_case_context(
            store=store,
            request=request,
            brief_dir=DATASET / "campaign_briefs",
        )

        print("\nEVIDENCE RETRIEVED:")

        for key, value in context.evidence.items():
            if isinstance(value, list):
                print(f"{key}: {len(value)} rows")

        agent = AgentEvidenceSession(
            gemini_client=client,
            max_tool_rounds=5,
            max_tool_calls=10,
        )

        print("\nRUNNING GEMINI EVIDENCE AGENT...")

        result = agent.run(context)

        print("\nAGENT STATUS:", result.status)
        print("TOOL CALLS:", len(result.tool_trace))
        print("ROUNDS:", result.rounds)

        if result.error:
            print("ERROR:", result.error)
        else:
            print("\nAGENT ANALYSIS:\n")
            print(result.analysis)

        TRACE_DIR.mkdir(parents=True, exist_ok=True)

        trace_path = TRACE_DIR / (
            f"{result.case_id}_evidence_trace.json"
        )

        output = {
            "request": request,
            "agent_result": asdict(result),
            "usage_records": client.get_usage_records(),
        }

        trace_path.write_text(
            json.dumps(output, indent=2, default=str),
            encoding="utf-8",
        )

        print("\nTRACE SAVED:", trace_path)

        if result.status != "completed":
            raise RuntimeError(
                f"Evidence agent failed: {result.error}"
            )

        print("\nREAL CASE EVIDENCE TEST: PASS")

    finally:
        client.close()
        store.close()


if __name__ == "__main__":
    main()
