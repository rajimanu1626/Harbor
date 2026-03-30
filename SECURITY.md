# Security

## Reporting a vulnerability

Please **do not** open a public issue for security reports.

- If the repository is hosted on GitHub, use **[Security → Advisories → Report a vulnerability](https://docs.github.com/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/privately-reporting-a-security-vulnerability)** for that repository, if enabled.
- Otherwise, contact the maintainers through a private channel they publish in the repository (for example organization email or maintainer profile).

Include enough detail to reproduce the issue and, if possible, suggested impact. We aim to acknowledge serious reports promptly.

## Scope

This API performs network requests (search providers, HTTP fetches) and may run local models (Ollama). Deploy only in environments you trust, restrict bind addresses and authentication as needed for production, and keep API keys out of version control.
