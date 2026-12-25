# Team guide test log

## 25 December 2026 · Team knowledge and learning

Development and demo interpreters imported each listed script in a fresh process without credentials or working-directory changes. Both runs used local LanceDB, fixed embeddings, scripted model responses and intercepted Hacker News HTTP requests. The demo interpreter used the development environment's installed LanceDB packages. External calls were blocked. Live provider decisions, service behavior and billing remain unverified.

| Script | Status | Offline result |
| --- | --- | --- |
| [knowledge_overview.py](knowledge_overview.py) | PASS (offline) | The leader searched the editorial note in a temporary LanceDB table. The reporter read a simulated top story via the Hacker News tool. The headline reached the final output. |

## 25 December 2026 · Team guide checks

Development and demo interpreters imported each listed script in a fresh process without credentials, stdout or working-directory changes. Offline runs used isolated data and scripted replies with network access blocked. Live service behavior, model decisions and token usage remain unverified.

| Script | Status | Offline result |
| --- | --- | --- |
| [debug_team.py](debug_team.py) | PASS (offline) | Observed the debug delegation and token count. A scripted CLI follow-up reused the session and selected a different specialist. |
| [followup_suggestions.py](followup_suggestions.py) | PASS (offline) | Checked the complete and async streaming paths, including the second model ID, three suggestions, malformed suggestions and a failed streaming request. |
