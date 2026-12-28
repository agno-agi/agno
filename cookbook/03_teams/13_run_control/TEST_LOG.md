# Test log

## 28 December 2026 · Keep cancellation visible to clients

**PASS** Reproduced a remote cancellation being treated as successful when a completion event followed it. The regression test now preserves the reason. Tested both client modes against the app in process with scripted replies, plus unavailable server, immediate timer cancellation, normal completion and saved SQLite cancellation in both environments. Also replayed model inheritance, retries, background polling and cancellation, usage, caching and member cancellation. No external server, provider or PostgreSQL requests.

## 27 December 2026 · Offline replay

**PASS** · Checked the following scripts offline.

- [background_execution.py](background_execution.py)
- [background_execution_metrics.py](background_execution_metrics.py)
- [model_inheritance.py](model_inheritance.py)
- [response_caching.py](response_caching.py)
- [retries.py](retries.py)
- [team_cancel_while_member_runs.py](team_cancel_while_member_runs.py)

The checks used temporary state and simulated responses where needed. Live services and model choices remain unverified.

## 27 December 2026 · Local checks

Temporary data and scripted model responses. No live provider calls.

### response_caching.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/03_teams/13_run_control/response_caching.py` from the repository root.

**Result:** Two identical requests used three transport calls in total. The writer cache stayed at one file.

---

### model_inheritance.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/03_teams/13_run_control/model_inheritance.py` from the repository root.

**Result:** Without credentials, Researcher inherited the leader model, Editor kept its own model and Analyst inherited the nested team model.

---

### retries.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/03_teams/13_run_control/retries.py` from the repository root.

**Result:** Three injected timeouts triggered waits of 1, 2 and 4 seconds before the writer and editor succeeded. Four consecutive failures raised the final error. The waits were intercepted.

---

### background_execution.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/03_teams/13_run_control/background_execution.py` from the repository root.

**Result:** Repeated both completion and cancellation with the in-memory database and checked the stored outcomes.

---

## 25 December 2026 · Offline member cancellation

Development and demo interpreters imported the script without credentials, output or local files. Runs used isolated state and simulated OpenAI responses with network access blocked. No live provider behavior was tested.

### team_cancel_while_member_runs.py

**Status:** PASS (offline, saved text discrepancy reproduced)

**Description:** Run `python cookbook/03_teams/13_run_control/team_cancel_while_member_runs.py` from the repository root.

**Result:** A cancellation after two 30-character fragments left two linked CANCELLED records with assistant messages in independently reopened SQLite. The parent repeated the second fragment, while the member retained a third. The example reported that difference. A short answer completed normally. A direct answer from the team did not trigger cancellation. Both model error paths raised. PostgreSQL selection used a SQLite substitute.

---

## 25 December 2026 · Local execution

Development and demo interpreters ran these examples in isolated directories. Model and external service responses were simulated. No live provider behavior was tested.

### cancel_run_persistence.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/03_teams/13_run_control/cancel_run_persistence.py` from the repository root.

**Result:** A delegated research response did not count toward the leader’s 60-character threshold. Reopening SQLite showed the cancelled leader response and message. A short answer completed, and a provider error raised. PostgreSQL selection and missing configuration were checked with a local substitute.

---

## 25 December 2026 · Offline team checks

Both development and demo interpreters imported each script with no credentials, output or working-directory changes. Network access was blocked. Model responses came from local HTTP fixtures. Live provider behavior and usage remain unverified.

| Script | Status | Observed result |
| --- | --- | --- |
| [background_execution_metrics.py](background_execution_metrics.py) | PASS (offline) | The in-memory run went from pending to completed. The leader and analyst each reported 22 tokens, the session 44. A simulated rejected request produced an error status and raised. |
| [model_inheritance.py](model_inheritance.py) | PASS (offline) | Inspection made no model requests. With `--run`, Researcher and Writer used Terra, Analyst inherited the Analysis team's model and Editor used its own. |

## 2026-12-24 · Background team runs

Offline checks in the development and demo environments used temporary directories and blocked network access. Model and external data responses were local fixtures. Live provider responses, data freshness and service access remain unverified. Imports made no requests. Ruff, scoped mypy and the folder pattern check passed. The focused team tests passed in both environments (55 tests each). The commands below identify the entry points replayed offline. Running them directly can incur charges.

### background_execution.py

**Status:** PASS (offline)

**Description:** Start a team run, read its status and optionally request cancellation.

```bash
python cookbook/03_teams/13_run_control/background_execution.py
python cookbook/03_teams/13_run_control/background_execution.py --cancel
```

**Result:** Two fresh runs progressed from PENDING to COMPLETED and two delayed runs from PENDING to CANCELLED. Each used a new in-memory database.

---

## 2026-12-24 · Check the actual cancellation outcome

Each command below identifies an entry point replayed twice in both the development and demo environments. The offline checks used temporary state and local model responses. Imports made no requests or `tmp/` directory. Ruff, scoped mypy and the pattern check passed. Live responses, timing and provider access remain unverified.

### cancel_run.py

**Status:** PASS (offline)

**Description:** Request cancellation from a timer and read the parent team's terminal event.

`python cookbook/03_teams/13_run_control/cancel_run.py`

**Result:** The fast request finished normally. A held response let the timer cancel a real run. The script kept the cancellation despite a later completion event. A simulated provider failure returned a separate error status.

# Validation run 2026-02-15T00:41:43

## Pattern Check
**Status:** PASS
**Notes:** Passed.

## OpenAIChat references
- TEST_LOG.md

---

### remote_team.py

**Status:** PASS

**Description:** Cookbook execution attempt

**Result:** ============================================================
RemoteTeam Examples
============================================================

1. Remote Team Example:

RemoteTeam server is not available. Start a remote AgentOS instance at http://localhost:7778 and rerun this cookbook.
Original error: Failed to connect to remote server at http://localhost:7778

---

### model_inheritance.py

**Status:** PASS

**Description:** Cookbook execution attempt

**Result:** DEBUG ************* Team ID: content-production-team *************              
INFO Agent 'Researcher' inheriting model from Team: gpt-5.2                     
INFO Agent 'Writer' inheriting model from Team: gpt-5.2                         
INFO Agent 'Analyst' inheriting model from Team: gpt-5.2                        
Researcher model: gpt-5.2
Writer model: gpt-5.2
Editor model: gpt-5.2
Analyst model: gpt-5.2
DEBUG ************* Team ID: content-production-team *************              
DEBUG ***** Session ID: 1154c4ca-764a-4803-b7c4-d32b9be0817d *****              
DEBUG Creating new TeamSession: 1154c4ca-764a-4803-b7c4-d32b9be0817d            
DEBUG *** Team Run Start: dd941de2-3a4b-461b-9087-f6cb0bc8e3e3 ***              
DEBUG Processing tools for model                                                
DEBUG Added tool delegate_task_to_member                                        
DEBUG --------------- OpenAI Response Stream Start ---------------              
DEBUG ---------------------- Model: gpt-5.2 ----------------------              
DEBUG ========================== system ==========================              
DEBUG You coordinate a team of specialized AI agents t

---

### retries.py

**Status:** PASS

**Description:** Cookbook execution attempt

**Result:** INFO Setting default model to OpenAI Chat                                       
DEBUG ****** Team ID: afed51f9-7928-4a60-848a-11b071aa87e5 *******              
INFO Agent 'Sarah' inheriting model from Team: gpt-5.6-luna
INFO Agent 'Mike' inheriting model from Team: gpt-5.6-luna
DEBUG ***** Session ID: 373b904d-3f70-4b17-aaac-c4be5b4be980 *****              
DEBUG Creating new TeamSession: 373b904d-3f70-4b17-aaac-c4be5b4be980            
DEBUG *** Team Run Start: fbd7af19-51e4-44aa-bc67-17a2a81c83b6 ***              
DEBUG Processing tools for model                                                
DEBUG Added tool delegate_task_to_member                                        
DEBUG --------------- OpenAI Response Stream Start ---------------              
DEBUG ---------------------- Model: gpt-5.6-luna -----------------------
DEBUG ========================== system ==========================              
DEBUG You coordinate a team of specialized AI agents to fulfill the user's      
      request. Delegate to members when their expertise or tools are needed. For
      straightforward requests you can handle directly — including

---

### background_execution.py

**Status:** PASS

**Description:** Cookbook execution attempt

**Result:** ============================================================
Team Background Run with Polling
============================================================
DEBUG ****************** Team ID: researchteam *******************              
DEBUG ***** Session ID: a805abb1-ed3f-4e88-84fc-12a1dee6b48c *****              
DEBUG Creating new TeamSession: a805abb1-ed3f-4e88-84fc-12a1dee6b48c            
DEBUG Added RunOutput to Team Session                                           
DEBUG Created or updated TeamSession record:                                    
      a805abb1-ed3f-4e88-84fc-12a1dee6b48c                                      
INFO Background run dd74364d-42c6-447e-8b23-c2259a75785a created with PENDING   
     status                                                                     
Run ID: dd74364d-42c6-447e-8b23-c2259a75785a
Session ID: a805abb1-ed3f-4e88-84fc-12a1dee6b48c
Status: RunStatus.pending

Polling for completion...
DEBUG Added RunOutput to Team Session                                           
DEBUG Created or updated TeamSession record:                                    
      a805abb1-ed3f-4e88-84fc-12a1dee6b48c                                      
DEBUG *

---

### cancel_run.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### cancel_run_persistence.py

**Status:** PASS

**Description:** Cancels a team run mid-stream and verifies partial content and messages are preserved in the database.

**Result:** Completed successfully. Status=CANCELLED, content preserved, 3 messages persisted.

---

### team_cancel_while_member_runs.py

**Status:** PASS

**Description:** Cancels a team run while a member agent is actively streaming. Verifies that cancellation propagates from the team to the in-flight member, and both runs are persisted with status=cancelled and partial content preserved.

**Result:** Completed successfully. Two runs persisted (member + team), both Status=CANCELLED with partial content preserved (178 + 171 chars).

---

## 25 December 2026 · Local service checks

### remote_team.py

**Status:** PASS (local HTTP)

**Description:** Started the `--serve` app on an isolated loopback port and called it with the default client and `--stream` in the development and demo environments.

**Result:** Both clients printed the coordinator's answer once after a simulated delegation. The member's draft was absent. Both surfaced simulated model errors. Conflicting options failed and an unavailable service produced a startup hint. Each interpreter used eight simulated model requests. This supersedes an earlier connection failure recorded as a pass.

### background_execution.py

**Status:** PASS (offline)

**Result:** Both environments polled a real background team run with an in-memory database and printed the completed answer from a simulated model.
