
import os
from dotenv import load_dotenv
from app.gemini_client import GeminiClient

load_dotenv()

api_key = os.getenv("GEMINI_API_KEY")
model = os.getenv("GEMINI_MODEL", "gemini-4-hydrogen")

if not api_key:
    raise RuntimeError("GEMINI_API_KEY is missing from .env")

client = GeminiClient(
    api_key=api_key,
    model=model,
)

try:
    response = client.create_interaction(
        prompt="Reply with exactly: GEMINI CONNECTION WORKS",
        system_instruction="Answer with a short plain-text response.",
        task="debug_interaction",
        temperature=0,
        max_output_tokens=512,
    )

    print("\nSTATUS:")
    print(repr(getattr(response, "status", None)))

    print("\nINTERACTION ID:")
    print(repr(getattr(response, "id", None)))

    print("\nOUTPUT TEXT:")
    print(repr(getattr(response, "output_text", None)))

    print("\nSTEPS:")
    for index, step in enumerate(getattr(response, "steps", []) or []):
        print(f"\nStep {index}:")
        if hasattr(step, "model_dump"):
            print(step.model_dump())
        else:
            print(repr(step))

    print("\nUSAGE:")
    usage = getattr(response, "usage", None)
    # ===========
    if usage is None:
        print("No usage metadata returned.")
    elif hasattr(usage, "model_dump"):
        print(usage.model_dump())
    else:
        print(repr(usage))
    # =======
finally:
    client.close()
