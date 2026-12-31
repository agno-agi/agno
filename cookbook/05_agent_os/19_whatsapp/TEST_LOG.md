# Test Log: 19_whatsapp

## 28 December 2026 · Local status and webhook challenge

**PASS** Ran basic.py with the documented sample credentials and no model key. In-process requests returned available, echoed test and rejected a wrong token with HTTP 403. Replayed signed events on all six routes with simulated replies and checked sender routing, session reset and readback. Both interpreters used cached optional dependencies as needed. No live delivery.

**Date:** 2026-07-24

**Library source:** `/Users/ab/code/worktrees/agno-agent-os-rewrite/libs/agno`
at commit `a7ffb023da5f99a1c43fe28a181e379d855831ba`.

Each example was imported with sentinel credentials. The checks exercised only
the in-process AgentOS app, local routes, and Meta's GET verification challenge.
No model inference, signed webhook POST, Meta API call, or message/media
delivery was attempted.

Credentials required for a later live run:

| Files | Required environment |
|---|---|
| `basic.py`, `interactive.py`, `reasoning_agent.py` | `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_APP_SECRET`, `OPENAI_API_KEY` |
| `media.py` | `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_APP_SECRET`, `GOOGLE_API_KEY`, `FAL_API_KEY` |
| `multiple_instances.py` | `BASIC_WHATSAPP_ACCESS_TOKEN`, `BASIC_WHATSAPP_PHONE_NUMBER_ID`, `BASIC_WHATSAPP_VERIFY_TOKEN`, `RESEARCH_WHATSAPP_ACCESS_TOKEN`, `RESEARCH_WHATSAPP_PHONE_NUMBER_ID`, `RESEARCH_WHATSAPP_VERIFY_TOKEN`, process-wide `WHATSAPP_APP_SECRET`, `OPENAI_API_KEY` |

### basic.py

**Status:** PASS

**Test mode:** CONSTRUCTION_SMOKE

**Description:** Constructs one persistent Agent on the default WhatsApp
interface.

**Observed result:** `/health` returned `status=ok`; `/config` returned OS
`whatsapp-basic-os`, Agent `whatsapp-assistant`, and interface `/whatsapp`.
OpenAPI contained `GET /whatsapp/status` and `GET, POST /whatsapp/webhook`.
The status route returned `{"status": "available"}`, and the GET verification
challenge returned `basic-challenge`.

---

### interactive.py

**Status:** PASS

**Test mode:** CONSTRUCTION_SMOKE

**Description:** Constructs the focused reply-button, list, location, and
reaction tool configuration.

**Observed result:** `/health` returned `status=ok`; `/config` returned OS
`whatsapp-interactive-os`, Agent `whatsapp-concierge`, and interface
`/whatsapp`. OpenAPI contained the expected status and GET/POST webhook routes.
The status route returned `{"status": "available"}`, and the GET verification
challenge returned `interactive-challenge`.

---

### media.py

**Status:** PASS

**Test mode:** CONSTRUCTION_SMOKE

**Description:** Constructs the Gemini multimodal Agent, Gemini image tool, Fal
video tool, and a 60-second WhatsApp media timeout.

**Observed result:** With sentinel `GOOGLE_API_KEY` and `FAL_API_KEY`, `/health`
returned `status=ok`; `/config` returned OS `whatsapp-media-os`, Agent
`whatsapp-media-agent`, and interface `/whatsapp`. OpenAPI contained the
expected status and GET/POST webhook routes. The status route returned
`{"status": "available"}`, and the GET verification challenge returned
`media-challenge`.

---

### reasoning_agent.py

**Status:** PASS

**Test mode:** CONSTRUCTION_SMOKE

**Description:** Constructs a reasoning Agent with the WhatsApp interface's
`show_reasoning=True` behavior enabled.

**Observed result:** `/health` returned `status=ok`; `/config` returned OS
`whatsapp-reasoning-os`, Agent `whatsapp-reasoning-agent`, and interface
`/whatsapp`. OpenAPI contained the expected status and GET/POST webhook routes.
The status route returned `{"status": "available"}`, and the GET verification
challenge returned `reasoning-challenge`.

---

### multiple_instances.py

**Status:** PASS

**Test mode:** CONSTRUCTION_SMOKE

**Description:** Constructs two independently credentialed WhatsApp interfaces
under `/basic` and `/web-research`.

**Observed result:** With six bot-specific sentinel credentials, `/health`
returned `status=ok`; `/config` returned OS `whatsapp-multiple-os`, Agents
`whatsapp-basic-bot` and `whatsapp-research-bot`, and both interface prefixes.
Both status routes returned `{"status": "available"}`. OpenAPI contained GET
status and GET/POST webhook routes under both prefixes. The GET challenges
returned `basic-bot-challenge` and `research-bot-challenge`.

**Known live limitation:** Signed POST validation still reads one global
`WHATSAPP_APP_SECRET`; this construction smoke does not claim secure delivery
from two Meta apps with distinct app secrets.

---

## Folder Validation

- Cookbook pattern checker: 5 files checked, 0 violations.
- Ruff format check: 5 files already formatted.
- Ruff lint: all checks passed.
- In-memory compilation: all 5 Python files compiled.
- Documentation shape: 5 README file entries and 5 PASS construction-smoke
  records; every status is PASS.
- Stale-model, stale-path, emoji, and legacy-log scans: 0 hits.
- `git diff --check` passed for the new folder and mapped legacy deletions.

## 2026-12-25 · Offline webhook checks

Dev and demo Python 3.12 with locally cached optional packages. Imported
without provider SDKs or credentials and checked for no writes or output.
Checked loopback startup arguments and rejected incomplete or conflicting
settings. Exercised the actual app factories and routers in process with
synthetic credentials, intercepted runs and replies, and networking blocked.
Each prefix used temporary SQLite storage and resumed after a persisted
`/new` session change. No public webhook or provider delivery tested.

### basic.py

**Status:** PASS (offline)

**Result:** Verified a signed text event, rejected invalid verification and ignored repeated delivery.

### interactive.py

**Status:** PASS (offline)

**Result:** Checked button and list inputs. Intercepted all four tool calls and checked the sender and reaction target override plus missing-context rejection.

### media.py

**Status:** PASS (offline)

**Result:** Verified text dispatch, the 60-second transfer setting and a simulated empty Gemini image result. No media transfers or generation.

### multiple_instances.py

**Status:** PASS (offline)

**Result:** Both prefixes selected their respective bots. A mismatched phone ID still followed the prefix. Duplicate configured IDs failed startup.

### reasoning_agent.py

**Status:** PASS (offline)

**Result:** Checked separate reasoning and reply output.

---
