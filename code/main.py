"""Minimal startup entry point for the Orchestrate solution foundation."""

from app import __version__
from app.config import load_config


def verify_project_imports() -> None:
    import app.archetypes
    import app.context
    import app.database
    import app.llm.client
    import app.llm.prompts
    import app.llm.tool_loop
    import app.metrics
    import app.models
    import app.output.writer
    import app.planner
    import app.retrieval
    import app.validator


def main() -> None:
    load_config()
    verify_project_imports()
    print("HackerRank Orchestrate December 2026")
    print(f"Application version: {__version__}")
    print("Foundation modules loaded successfully")


if __name__ == "__main__":
    main()
