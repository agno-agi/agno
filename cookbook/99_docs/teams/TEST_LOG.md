# Team guide test log

## 25 December 2026 · Team guide checks

Development and demo interpreters imported each listed script in a fresh process without credentials, stdout or working-directory changes. Offline runs used isolated data and scripted replies with network access blocked. Live service behavior, model decisions and token usage remain unverified.

| Script | Status | Offline result |
| --- | --- | --- |
| [debug_team.py](debug_team.py) | PASS (offline) | Observed the debug delegation and token count. A scripted CLI follow-up reused the session and selected a different specialist. |
| [followup_suggestions.py](followup_suggestions.py) | PASS (offline) | Checked the complete and async streaming paths, including the second model ID, three suggestions, malformed suggestions and a failed streaming request. |
