# Sentry, Codex, and GitHub Workflow

This repo can use Sentry as the error signal, Codex as the local investigator and patch author, and GitHub as the review and delivery path.

## One-time setup

1. Configure Harbor with Sentry in `.env`:

```env
SENTRY_DSN=https://...
SENTRY_ENVIRONMENT=development
SENTRY_SEND_PII=false
SENTRY_TRACES_SAMPLE_RATE=1.0
SENTRY_PROFILES_SAMPLE_RATE=1.0
```

2. Keep debug routes disabled by default:

```env
ENABLE_DEBUG_ROUTES=false
SENTRY_CAPTURE_STARTUP_EVENT=false
```

Temporarily set `ENABLE_DEBUG_ROUTES=true` only when intentionally testing Sentry from `/debug/error`.

3. Configure Codex with read-only Sentry API access:

```powershell
$env:SENTRY_AUTH_TOKEN="..."
$env:SENTRY_ORG="kcube-s2"
$env:SENTRY_PROJECT="python-fastapi"
```

Use read-only scopes such as `org:read`, `project:read`, and `event:read`.

4. Configure GitHub access with either normal Git credentials or GitHub CLI.

## Fix loop

1. Ask Codex to inspect an issue:

```text
Inspect Sentry issue PYTHON-FASTAPI-4, find the cause in this repo, fix it, run tests, and prepare a GitHub PR.
```

2. Codex reads the Sentry issue and recent events, including environment, release, route, file/function, and tags.

3. Codex searches the repo for the failing route or function and patches the smallest related code path.

4. Codex runs the available checks, such as:

```powershell
uv run python -m compileall app
uv run pytest
```

5. Codex commits on a branch and pushes it:

```powershell
git checkout -b fix/sentry-python-fastapi-4
git add .
git commit -m "Fix Sentry issue PYTHON-FASTAPI-4"
git push -u origin fix/sentry-python-fastapi-4
```

6. Open a GitHub pull request that includes:

- Sentry issue link
- Root cause
- Files changed
- Checks run

7. After merge and deploy, verify that Sentry no longer receives new events for the issue, then resolve it.

## Notes

- Do not commit `.env` or Sentry auth tokens.
- Keep `SENTRY_SEND_PII=false` unless there is a specific reason to include user data.
- Keep `/debug/error` gated behind `ENABLE_DEBUG_ROUTES` so intentional test errors do not leak into production.
