# Test log

## 28 December 2026 · Inspect a delegated task

**PASS** Both interpreters checked the Atlas context, the text passed to Writer, the direct answer path, and a rejected request. The scripted model saw three blockers, Writer received the sample task and the leader received the draft. Also checked clock, introduction, examples, shared member interactions and tool history with local fixtures. No live location lookup.

## 27 December 2026 · Offline replay

**PASS** · All 9 scripts in this section passed offline checks.

The checks used temporary state and simulated responses where needed. Live services and model choices remain unverified.

## 27 December 2026 · Local checks

Temporary data and scripted model responses. No live provider calls.

### share_member_interactions.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/03_teams/08_context_management/share_member_interactions.py` from the repository root.

**Result:** The billing request contained the fictional support code in member interaction context.

---

### turn_context.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/03_teams/08_context_management/turn_context.py` from the repository root.

**Result:** The leader saw three open release blockers and the writer received that count in its assignment.

---

## 25 December 2026 · Team context and compaction

Both development and demo interpreters imported these scripts without the OpenAI package, credentials, output or file writes. Each entry point ran in a temporary directory with network access blocked and synthetic OpenAI responses. Token counts used a local estimate. Compaction, archive lookup and SQLite storage ran locally. Live model replies, routing choices and costs remain unverified.

| Script | Status | Observed result |
| --- | --- | --- |
| [compaction/team_compaction.py](compaction/team_compaction.py) | PASS (offline) | The team replaced the first exchange with a summary and kept the latest turn. All four chat messages remained in storage. A rerun used a fresh session. A failed summary stopped the example before the reminder. |
| [compaction/team_compaction_events.py](compaction/team_compaction_events.py) | PASS (offline) | The third streamed run emitted start, compaction start, compaction completion and run completion in order. Short responses produced zero compactions. A simulated provider error raised an exception. |
| [compaction/team_compaction_members.py](compaction/team_compaction_members.py) | PASS (offline) | Only the researcher had a compaction record. Its request contained the summary and the most recent exchange. The leader retained earlier messages. A direct-answer control produced zero records. |
| [compaction/team_compaction_searchable_archive.py](compaction/team_compaction_searchable_archive.py) | PASS (offline) | The search returned the original F17 row with 88 units. A second run reported that the leader skipped search. Provider and summarizer failures stopped the run. |
| [datetime_format.py](datetime_format.py) | PASS (offline) | The leader’s request included the formatted New York time and the simulated reply streamed to the terminal. |
| [introduction.py](introduction.py) | PASS (offline) | The introduction occurred once in the saved chat and once per model request. The second prompt included the first reply. |

## 25 December 2026 · Offline team checks

Both development and demo interpreters imported each script with no credentials, output or working-directory changes. Network access was blocked. Model responses came from local HTTP fixtures. Live provider behavior and usage remain unverified.

| Script | Status | Observed result |
| --- | --- | --- |
| [additional_context.py](additional_context.py) | PASS (offline) | The first leader request contained support lead and EMEA. The role placeholder was resolved. |
| [custom_system_message.py](custom_system_message.py) | PASS (offline) | The serialized instructions exactly matched the override. The leader called Coach. |
| [location_context.py](location_context.py) | PASS (offline) | The default included local time without a lookup. With detection enabled, intercepted IP services supplied a fictional location that appeared in the prompt. |

## 2026-12-24 · Compare examples with earlier tool calls

Each command below identifies an entry point replayed twice in both the development and demo environments. The offline checks used temporary state and local model responses. Imports made no requests or `tmp/` directory. Ruff, scoped mypy and the pattern check passed. Live responses, timing and provider access remain unverified.

### few_shot_learning.py

**Status:** PASS (offline)

**Description:** Give a support team examples of when to troubleshoot and when to escalate.

`python cookbook/03_teams/08_context_management/few_shot_learning.py`

**Result:** The leader received the example messages, then delegated to the helper and specialist on successive questions.

### filter_tool_calls_from_history.py

**Status:** PASS (offline)

**Description:** Limit the delegation calls replayed from earlier team requests.

`python cookbook/03_teams/08_context_management/filter_tool_calls_from_history.py`

**Result:** Three delegation calls were stored. The last request contained exactly one earlier delegation and used explicit history.

# Validation run 2026-02-15T00:39:12

## Pattern Check
**Status:** PASS
**Notes:** Passed.

## OpenAIChat references
- TEST_LOG.md

---

### custom_system_message.py

**Status:** PASS

**Description:** Cookbook execution attempt

**Result:** DEBUG ******************* Team ID: team-coach ********************              
DEBUG ***** Session ID: 3f1e6bb5-474b-4119-9a11-6e949101e73d *****              
DEBUG Creating new TeamSession: 3f1e6bb5-474b-4119-9a11-6e949101e73d            
DEBUG *** Team Run Start: 63ea0a3a-9400-4323-9166-6c5a15dab613 ***              
DEBUG Processing tools for model                                                
DEBUG Added tool delegate_task_to_member                                        
DEBUG --------------- OpenAI Response Stream Start ---------------              
DEBUG -------------------- Model: gpt-5-mini ---------------------              
DEBUG ========================== system ==========================              
DEBUG You are a performance coach for remote teams. Every answer must end with  
      one concrete next action.                                                 
DEBUG =========================== user ===========================              
DEBUG How should my team improve meeting quality this week?                     
DEBUG ======================== assistant =========================              
DEBUG Good question — small, focused changes this week can make me

---

### additional_context.py

**Status:** PASS

**Description:** Cookbook execution attempt

**Result:** DEBUG ******************* Team ID: policy-team *******************              
DEBUG ***** Session ID: a3da80ec-f0d8-4a18-a6ae-9d14a3b37523 *****              
DEBUG Creating new TeamSession: a3da80ec-f0d8-4a18-a6ae-9d14a3b37523            
DEBUG Resolving dependencies                                                    
DEBUG *** Team Run Start: 826614ab-1f73-42a3-975e-e0b91342ee52 ***              
DEBUG Processing tools for model                                                
DEBUG Added tool delegate_task_to_member                                        
DEBUG --------------- OpenAI Response Stream Start ---------------              
DEBUG -------------------- Model: gpt-5-mini ---------------------              
DEBUG ========================== system ==========================              
DEBUG You coordinate a team of specialized AI agents to fulfill the user's      
      request. Delegate to members when their expertise or tools are needed. For
      straightforward requests you can handle directly — including using your   
      own tools — respond without delegating.                                   
                                                                  

---

### introduction.py

**Status:** PASS

**Description:** Cookbook execution attempt

**Result:** DEBUG ****** Team ID: 37039468-b0b4-4330-9ab6-2757f9385fd6 *******              
DEBUG **** Session ID: introduction_session_mountain_climbing ****              
DEBUG *** Team Run Start: f40fb86b-0664-4f80-8152-240d3877014f ***              
DEBUG Processing tools for model                                                
DEBUG Added tool delegate_task_to_member                                        
DEBUG Getting messages from previous runs: 6                                    
DEBUG Adding 6 messages from history                                            
DEBUG ------------------ OpenAI Response Start -------------------              
DEBUG ---------------------- Model: gpt-5.2 ----------------------              
DEBUG ========================== system ==========================              
DEBUG You coordinate a team of specialized AI agents to fulfill the user's      
      request. Delegate to members when their expertise or tools are needed. For
      straightforward requests you can handle directly — including using your   
      own tools — respond without delegating.                                   
                                                                  

---

### few_shot_learning.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### filter_tool_calls_from_history.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### location_context.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

## Team compaction, 2026-11-28

Ran with `.venv/bin/python`, `gpt-5.6-luna` and PostgreSQL from `./cookbook/scripts/run_pgvector.sh`.

### compaction/team_compaction.py

**Status:** PASS

**Description:** A team of two members answers six questions, then `team.compact()` folds the leader's conversation and a seventh question asks for a fact from the first.

**Result:** Compacted 10 messages (1867 -> 1265 tokens, archived). The team answered that the budget was 4,000 dollars. 26 messages were still stored in the session.

---

### compaction/team_compaction_events.py

**Status:** PASS

**Description:** Five long questions on the async streamed path with a low threshold, printing the run and compaction events.

**Result:** Run with `compact_at_tokens=3_000`: each fold printed `TeamRunStarted`, `TeamCompactionStarted`, `TeamCompactionCompleted` in that order, for example 26210 -> 13486 tokens. One turn of this demo is about 13,000 tokens, so that threshold folded on every run and warned. The file now sets 20,000; it was not run again at that value.

---

### compaction/team_compaction_searchable_archive.py

**Status:** PASS

**Description:** A 30-row parts list is folded under a 150-token summary budget, then one row is asked for.

**Result:** Compacted 4 messages (793 -> 193 tokens). The leader called `search_compacted_history` with `PART-1017|1017` and answered bin F17, 88 in stock, which matches the list.

---

### compaction/team_compaction_members.py

**Status:** PASS

**Description:** A member with `add_history_to_context=True` and its own `Compaction(compact_at_tokens=2_000)` is delegated five questions.

**Result:** The member's history was folded twice (6807 -> 1234 and 2102 -> 1338 tokens). Both records carry `owner_id=researcher`. The leader's threshold of 100,000 was not reached, so it has no record.

---

### turn_context.py

**Status:** PASS

**Description:** Supplied a project name and the current blocker count to a team leader through a callable.

**Result:** The leader delegated the update to the writer with both values. The final answer reported three open release blockers for Atlas.

---
