# Orchestrate December 2026 Foundation

## Setup

From the repository root:

```powershell
.\.venv\Scripts\python.exe -m pip install -r code\requirements.txt
```

## Startup check

```powershell
.\.venv\Scripts\python.exe code\main.py
```

The startup check only loads configuration and verifies imports. It does not call Gemini or generate campaign output.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest code\tests -q
```

Copy `code/.env.example` to `code/.env` and set `GEMINI_API_KEY` only when initializing the future LLM client. No API key is required for startup or tests.
