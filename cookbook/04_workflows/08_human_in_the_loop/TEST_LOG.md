# Test Log

## 28 December 2026 · Local replay

**PASS** · All 47 review examples had local behavior checks using scripted terminal input, temporary state and simulated model responses when needed. The two deadline examples used real elapsed time. The historical entries below describe earlier versions of the examples.

## 2026-12-25 · Review decisions

Both development and demo environments imported the examples without credentials and ran them with temporary SQLite databases, scripted choices and network access blocked. The workflows used sample data and simulated business operations.

### [condition_on_error.py](condition/condition_on_error.py)

**Status:** PASS (offline)

**Description:** Compare skip, fail and pause on a validation error.

**Result:** Skip continued with a failed step result. Fail raised the expected missing-fields error. Choosing skip after a pause let the save step finish with no data.

---

### [decision_tree.py](decision_tree/decision_tree.py)

**Status:** PASS (offline)

**Description:** Choose analysis depth and report format.

**Result:** Two approvals produced the detailed formal report. Two refusals produced quick internal notes.

---

### [multi_component_decision_tree.py](decision_tree/multi_component_decision_tree.py)

**Status:** PASS (offline)

**Description:** Choose analysis depth, refinement and report format.

**Result:** Three approvals produced a formal report with a refinement pass. Three refusals skipped refinement and printed quick internal notes.

---

### [error_retry_skip_streaming.py](error/error_retry_skip_streaming.py)

**Status:** PASS (offline)

**Description:** Force a fetch failure and respond to the pause in a streamed workflow.

**Result:** Retry saved the processed fixture after recovery. Skip saved a report with no data. Both paths sent completion events.

---

### [loop_confirmation_streaming.py](loop/loop_confirmation_streaming.py)

**Status:** PASS (offline)

**Description:** Accept or reject refinement in the streamed run.

**Result:** Approval included a refinement result. Refusal passed the prepared data straight to the final step. Both paths completed.

---

### [router_nested_choices.py](router/router_nested_choices.py)

**Status:** PASS (offline)

**Description:** Select each of the three processing packages by name.

**Result:** Quick returned a scan, standard added analysis and a quality check, and only premium reported formatting and archiving. All operations were simulated.

---

### [confirmation_timeout.py](timeout/confirmation_timeout.py)

**Status:** PASS (offline)

**Description:** Leave a confirmation unanswered past its ten-second deadline.

**Result:** After eleven seconds the run skipped the simulated deletion. The report contained the prepared data.

---

## 24 December 2026 · Workflow guide checks

Development and demo Python both ran the scripts from isolated temporary directories. Imports ran without keys. Model calls, where needed, used local responses with network access blocked.

### [error_retry_skip.py](error/error_retry_skip.py)

**PASS** · The deliberate timeout paused. Retry returned 12 and skip reported no count.

### [router_user_selection.py](router/router_user_selection.py)

**PASS** · Selected total, streamed to the pause and selected peak, then rejected an invalid choice.

### [router_multi_selection.py](router/router_multi_selection.py)

**PASS** · Reversed the order of edits and rejected a duplicate.

### [router_confirmation.py](router/router_confirmation.py)

**PASS** · Approved billing and cancelled on an empty answer.

### [router_output_review.py](router/router_output_review.py)

**PASS** · Approved the first draft, rerouted to detailed and approved, then cancelled a separate run. A third reroute request also cancelled the workflow.

### [agent_confirmation.py](executor_hitl/agent_confirmation.py)

**PASS** · Approved and rejected a simulated model tool request. Rejection prevented the lookup.

### [step_confirmation_and_tool_confirmation.py](dual_level_hitl/step_confirmation_and_tool_confirmation.py)

**PASS** · The event stream showed step and tool pauses in order. Step rejection made no model request. Tool rejection prevented preview and both approvals printed it.

---

## 24 December 2026 · Workflow checks

The development and demo environments used isolated directories with network access blocked. Model calls used scripted responses. Review state used temporary SQLite.

### [steps/steps_pipeline_confirmation.py](steps/steps_pipeline_confirmation.py)

**PASS** Both direct and streamed confirmation produced three yes votes. A rejection or blank answer skipped the whole group in both modes.

### [condition/condition_user_decision.py](condition/condition_user_decision.py)

**PASS** The detailed, total, skip, missing fallback and cancel choices produced their respective outcomes.

### [loop/loop_confirmation.py](loop/loop_confirmation.py)

**PASS** Approval ran three batches and stopped at zero. A blank response skipped all batches.

### [loop/loop_iteration_review.py](loop/loop_iteration_review.py)

**PASS** Approval accepted the first revision. Rejecting it passed the reviewer’s travel feedback to the second request.

---

## Earlier checks

## 24 December 2026

Ran 21 scenarios in each of the development and demo environments. Both
used real workflow execution and temporary SQLite databases. The three
model lessons used scripted OpenAI responses with network access blocked.
All eight imports were quiet. The four related workflow test files passed
159 tests.

### confirmation/basic_step_confirmation.py

**Status:** PASS

**Description:** Decide whether to calculate the change in open support tickets before writing a weekly report.

**Result:** Confirmation produced -25%. Skipping the comparison still reached the report.

---

### loop/loop_iteration_review.py

**Status:** PASS

**Description:** Revise a workshop announcement in a loop and send feedback to the editor.

**Result:** An immediate approval finished in one call. The next request included the requested travel feedback after a rejection. Four rejections ended with the fifth revision.

---

### output_review/basic_output_review.py

**Status:** PASS

**Description:** Approve or reject a draft before it reaches an email preview.

**Result:** Approval showed the Monday preview. An empty answer cancelled the run before preview.

---

### output_review/output_review_with_retry.py

**Status:** PASS

**Description:** Send feedback to a Python step and inspect its next draft.

**Result:** The second draft included the laptop reminder and reached preview. Rejecting all four drafts cancelled without a fifth request.

---

### output_review/edit_output.py

**Status:** PASS

**Description:** Change a step’s output before the next step reads it.

**Result:** Approval preserved the draft. Editing replaced the preview text. Both rejection and an empty edit cancelled the run.

---

### output_review/conditional_output_review.py

**Status:** PASS

**Description:** Ask a reviewer to check only Q4 planning drafts longer than 200 characters.

**Result:** A 200-character draft passed directly. A 201-character draft paused for approval. Feedback led to a shorter draft that passed automatically. Three rejections cancelled the run.

---

### output_review/full_review_cycle.py

**Status:** PASS

**Description:** Choose which bicycle workshop plan the writer turns into an invitation.

**Result:** Approval reached the writer in two model calls. A retry sent the tire repair suggestion and used three calls. Cancellation stopped after the planner’s first call.

---

### timeout/hitl_timeout.py

**Status:** PASS

**Description:** See how a workflow handles a review that nobody answers.

**Result:** After six seconds, continuation applied the approval policy and produced the Thursday lunch preview without input.

---
