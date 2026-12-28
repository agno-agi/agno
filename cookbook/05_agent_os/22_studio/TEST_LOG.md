# Test Log: 22_studio

## 28 December 2026 · Local Studio lifecycle

**PASS** Ran all nine examples with temporary databases and scripted provider replies as needed in both environments. Verified the keyless coach, unknown machine refusal, named and default learning, repeated HTTP creation and publication of version 1, registry refusal for the direct runner, dispatcher list/run tools, inline schema, workflow conflict and approval paths. No hosted model or remote Studio service.

## Studio review · 24 December 2026

The six checks below passed in the development and demo environments with temporary SQLite databases, in-process HTTP clients and simulated model responses. Imports created no databases. No real provider or server was contacted. The focused Studio tests also passed in both environments (186 each).

### studio_hitl_agent.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Review the proposed calculator agent before saving it. Run `python cookbook/05_agent_os/22_studio/studio_hitl_agent.py`.

**Result:** Interactive approval, decline and automatic approval worked. Declining saved no draft. Either question could come first. Invalid choices, altered proposals and a seventh continuation stopped before any extra draft was written.

---

### studio_hitl_agent_os.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Continue the paused AgentOS run using the HTTP client. Run `python cookbook/05_agent_os/22_studio/studio_hitl_agent_os.py`. Run the same command with `--demo` in a second terminal.

**Result:** The local app saved a draft owned by the requester and hid it from another scoped user. The client refused changed inputs, publication, a repeated decision and a seventh continuation. Drafts survived app restart.

---

### standalone_studio_agent.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Compose a tutor and try two concurrent workflow edits. Run `python cookbook/05_agent_os/22_studio/standalone_studio_agent.py --workflow-only`.

**Result:** The simulated Claude builder published two tutor versions under one author. The direct workflow ran with both keys absent, created draft 2 and returned version_conflict for the stale edit.

---

### inline_output_schema.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Load a stored schema and inspect structured output. Run `python cookbook/05_agent_os/22_studio/inline_output_schema.py`.

**Result:** The simulated response loaded as a Person with the expected role. The unsupported uniqueItems constraint returned invalid_request.

---

### studio_tools_agent.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Publish an arithmetic agent over HTTP. Run `python cookbook/05_agent_os/22_studio/studio_tools_agent.py`. Run the same command with `--demo` in a second terminal.

**Result:** The local app published version 1 for studio-demo-user. A second user could read it after publication. The client stopped on missing registry entries and a simulated connection failure.

---

### registry_learning.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Attach and detach a registered learning machine. Run `python cookbook/05_agent_os/22_studio/registry_learning.py`.

**Result:** The default local run reused the registered machine, then detached it. The optional provider run was skipped.

---

### studio_runner_direct.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Run a Studio agent directly. Run `python cookbook/05_agent_os/22_studio/studio_runner_direct.py`.

**Result:** Both local components appeared in the list. The greeter ran and the second runner refused the calculator without making a model request. Two runs per development and demo environment used SQLite and simulated model responses.

---

### studio_runner_dispatcher.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Delegate to a Studio component. Run `python cookbook/05_agent_os/22_studio/studio_runner_dispatcher.py`.

**Result:** The dispatcher listed the published component and ran the haiku writer. The sample haiku reached the dispatcher and the terminal showed its reply. Two runs per development and demo environment used SQLite and simulated model responses.

---

### registry_learning.py · 2026-12-24

**PASS local** — Ran `python cookbook/05_agent_os/22_studio/registry_learning.py` twice in both environments with sockets blocked. The example listed two namespaces, resolved the named machine by identity, refused an unknown name, showed user-specific and entity tools, initialized both default stores and detached the reference. A pre-existing database placeholder remained untouched on import and all runs. Checked the optional `--run` branch with a substitute for `print_response`. No live model call. The focused Studio, registry and learning suite passed 234 tests.

## Earlier checks

All seven examples record the 2026-08-18 live pass for the Studio 3.0 rewrite
(draft-by-default lifecycle, StudioResult envelopes, archive/restore), against
worktree commit `9ea0b121a` on branch `feat/studio-3.0`, loaded through
`PYTHONPATH=/Users/ab/code/worktrees/agno-studio-3.0/libs/agno` with
`.venvs/demo/bin/python`. Provider credentials came from the shell environment;
no credential values were recorded. Server-backed examples listened on port
`7777` and every listener was stopped after its run.

### standalone_studio_agent.py

**Status:** PASS

**Test mode:** LIVE

**Description:** The LLM-driven 3.0 ladder plus the direct-Python section. The
Claude agent discovered exact registry names, created a draft agent, validated
it, previewed the draft with `run_agent(version=1)`, published v1, appended a
draft v2 via `edit_agent`, listed both versions, and published v2. The direct
section then composed a workflow with a compound `loop` step, validated it,
appended a guarded edit, and hit the stale-guard refusal.

**Result:** Component `studio-math-tutor-93854a91` reached current version 2
with stages `['published', 'published']`; preview run answered 42 before any
publish. Direct section: `claim-review-8da0941f` validated, guarded edit
appended v2, stale guard returned `version_conflict` with `retryable: true`.

---

### studio_tools_agent.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Served the AgentOS app, then ran the `--demo` HTTP client:
POST to the studio agent's run endpoint as `studio-demo-user`, instructing a
`publish=true` create.

**Result:** Run `3a330d26` COMPLETED; component `api-math-guide-8ce75a74` v1
published, `ComponentResponse.user_id` reported owner `studio-demo-user`.

---

### studio_hitl_agent.py

**Status:** PASS

**Test mode:** LIVE (`--auto`)

**Description:** Console HITL flow: the run paused for user feedback, then a
user-input form (tool selection + instructions), then confirmation of the
gated `create_agent`, resolved deterministically.

**Result:** Pause sequence `['user_feedback', 'user_input', 'confirmation']`;
final run COMPLETED; `console-research-buddy-b1d193fb` created as a draft
(stages `['draft']`, no current version) owned by `console-hitl-user`.

---

### studio_hitl_agent_os.py

**Status:** PASS

**Test mode:** LIVE (server + `--demo`)

**Description:** The same three-pause HITL flow driven through the AgentOS
REST API with `user_id` form fields on run and continue.

**Result:** Pause sequence `['user_feedback', 'user_input', 'confirmation']`;
run `d8363ead` COMPLETED; `os-research-buddy-6974b5d3` created as an
unpublished draft owned by `agentos-hitl-user`.

---

### registry_and_components.py

**Status:** PASS

**Test mode:** LIVE (server + `--demo`)

**Description:** The 3.0 REST lifecycle end to end: create a draft, confirm
the draft-only component returns 404 on the public run endpoint, append a
config with a version guard, hit 409 on a stale guard, publish v2, rename,
archive (DELETE -> 204, GET -> 404), and restore.

**Result:** `registry-lifecycle-agent-386f6b59`: draft dispatch 404 before
publish; guarded append produced v2 and the stale guard 409'd; archive then
restore brought the component back at v2. Registry reported 5 resources.

---

### studio_runner_direct.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Created and published two agents through StudioTools
envelopes, listed them via `StudioRunnerTools`, ran one live, and demonstrated
the registry-guard refusal on a runner constructed without the registry.

**Result:** Live run COMPLETED. The registry-less refusal named the exact
missing tool functions (`add` ... `square_root`) and noted that reads and
edits still load the component.

---

### studio_runner_dispatcher.py

**Status:** PASS

**Test mode:** LIVE

**Description:** A dispatcher agent holding only `StudioRunnerTools` listed
agents/teams/workflows and dispatched the published `haiku-writer` on request.

**Result:** `run_agent(agent_id=haiku-writer, ...)` COMPLETED and returned a
haiku; discovery listed only what dispatch admits.

### registry_learning.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Added 2026-08-21 for the learning-in-Studio change, run from
worktree branch `feat/learning-in-studio` via
`PYTHONPATH=<worktree>/libs/agno .venv/bin/python` (the demo venv was not
present on this machine). Declared two `LearningMachine`s on the Registry
(`shared-brain` / `research-brain`, namespaces `shared` / `research`, model
declared), listed them with `list_learning`, created the published
`profile-coach` agent with `learning_name="shared-brain"`, read the stored
config, requested an undeclared name, rehydrated the agent through
`get_agent_by_id`, ran it as user `ash`, then detached with `learning_name=""`.

**Result:** `list_learning` printed both machines with per-store modes and
namespaces; the stored config carried `{'name': 'shared-brain'}` (a reference,
not the machine); `get_component` showed `learning_name: shared-brain`;
`my-own-brain` was refused with `learning_not_found`; the rehydrated agent held
the same machine object (`agent.learning is shared_brain: True`) with
`SqliteDb` injected and `gpt-5.5` as declared on the machine; the tool list for user `ash` included
`update_user_memory` plus the entity tools, and without a user only the entity
tools. The live run called `update_user_memory(task=User's name is Ash.)` and
answered "Got it, Ash."; the detach wrote a version with no `learning` key.

---

**Addendum (same day):** the `enable_learning=True` section was added after the
live pass and verified in a key-less re-run of the same file (the section needs
no provider): `note-taker` stored `learning: True`, rehydrated through
`get_agent_by_id`, and `initialize_agent` produced the default machine with
`user_profile` + `user_memory` on `gpt-5.5`; the rest of the output matched the
live pass.

---

### inline_output_schema.py

**Status:** PASS

**Description:** Created a published Agent through `StudioTools.create_agent` with a plain JSON Schema, read it back with `get_component`, loaded it with `get_agent_by_id`, ran it on `gpt-5.6-luna`, then submitted a schema using `uniqueItems`.

**Result:** The Agent loaded with a `Person` model and the run returned a `Person` instance with `nickname: None`, a field the text did not state. The `uniqueItems` schema was refused with `invalid_request` and the reason `at properties/tags: unsupported keyword(s): uniqueItems`.

---

## 2026-12-24 offline startup checks

Imported without creating files in both development and demo environments. Ran with temporary SQLite databases and scripted provider responses where needed. All network access was blocked.

### inline_output_schema.py

**Status:** PASS (offline)

**Result:** Created and reloaded a typed `Person`, returned Dana as a designer with no nickname, and refused `uniqueItems` with `invalid_request`.

### registry_and_components.py

**Status:** PASS (offline)

**Result:** Ran the HTTP demo against the app in memory. Observed a draft 404, stale write 409, published version 2, archive 204, disappearance and restore. The component survived another startup.

### standalone_studio_agent.py

**Status:** PASS (offline)

**Result:** Ran the Claude sequence with scripted tool calls. Checked two published versions, created the loop workflow, appended a draft and observed `version_conflict` on the stale edit.

### studio_hitl_agent.py

**Status:** PASS (offline)

**Result:** Resolved all three pauses with automatic approval and repeated with manual rejection. Only the approved run saved a draft. Automatic confirmation refused deletion, a different ID and immediate publication.

### studio_hitl_agent_os.py

**Status:** PASS (offline)

**Result:** Continued the same run through feedback, free text and confirmation. The draft survived a restart and stayed hidden from a second user. Automatic confirmation refused archiving, a different ID and immediate publication.

### studio_tools_agent.py

**Status:** PASS (offline)

**Result:** Ran the in-process HTTP demo and checked version 1 and its owner. A second user could read the published agent after restart.

### registry_and_components.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/05_agent_os/22_studio/registry_and_components.py` using temporary SQLite, both through the local app and over loopback in each environment.

**Result:** The client found the registered model and promoted a new draft to current version 1. Repeated invocations produced distinct component IDs. No provider calls. Separate regression checks covered draft dispatch, version conflicts and restore.

---
