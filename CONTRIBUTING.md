# Contributing

Thanks for helping improve this project.

## Setup

1. Fork and clone the repository.
2. Copy environment template and edit locally (do not commit secrets):

   ```bash
   cp .env.example .env
   ```

3. Install dependencies and run the API:

   ```bash
   uv venv
   uv sync
   uv run uvicorn app.main:app --reload --port 8000
   ```

See the [README](README.md) for Docker, Redis, and Ollama notes.

## Pull requests

- Keep changes focused on a single concern when possible.
- Match existing code style and structure.
- Update the README if you change user-facing behavior, configuration, or setup steps.

## Security

Please report security issues privately—see [SECURITY.md](SECURITY.md).
