# Test log

## 28 December 2026 · Pause and resume

**PASS** Replayed member and leader approvals and declines, paired requests, direct answers, external results and missing input in both interpreters. Used scripted replies and local tools. No external actions.

## 27 December 2026 · Offline replay

**PASS** · All 14 scripts in this section passed offline checks.

The checks used temporary state and simulated responses where needed. Live services and model choices remain unverified.

## 25 December 2026 · Team approvals, streamed pauses and caller input

Each script below imported silently without an OpenAI package, credentials or file writes in the development and demo environments. Both ran 97 scripted cases and 243 focused team unit tests apiece. Network access was blocked. Synthetic OpenAI responses drove actual tool dispatch, pause handling and continuation. SQLite files stayed in temporary directories. Live model choices and costs remain unverified.

All 12 scripts handled a direct answer, a second pause and provider errors before and after the first decision. A failed non-streaming member can retain its earlier pause text in the error message even when the leader finishes. Check its status. The six interactive confirmation examples skipped the proposed action on `n`, Enter and `yes`. Each also received a pair of proposals and executed only the one approved with `y`.

| Script | Status | Observed result |
| --- | --- | --- |
| [confirmation_rejected.py](confirmation_rejected.py) | PASS (offline) | The account tool never ran. The member received the manager approval note on resumption. |
| [confirmation_rejected_stream.py](confirmation_rejected_stream.py) | PASS (offline) | The rejected account proposal produced zero executions. The team resumed its saved run and streamed the final reply. |
| [confirmation_required.py](confirmation_required.py) | PASS (offline) | Approving the Tokyo request returned the sample forecast. A refusal ran no tool. In a paired request only the approved city ran. |
| [confirmation_required_async.py](confirmation_required_async.py) | PASS (offline) | The asynchronous member resumed with the simulation result or a refusal. Only the second release ran in a mixed decision. |
| [confirmation_required_async_stream.py](confirmation_required_async_stream.py) | PASS (offline) | Both asynchronous streams completed under the same run ID. The approved release ran once and the rejected proposal never ran. |
| [confirmation_required_stream.py](confirmation_required_stream.py) | PASS (offline) | The stream resumed after an explicit choice. When two releases were proposed, only the approved release ran. |
| [external_tool_execution.py](external_tool_execution.py) | PASS (offline) | The member received the typed test delivery status. Blank input stopped the script before resumption. No email handler ran. |
| [external_tool_execution_stream.py](external_tool_execution_stream.py) | PASS (offline) | The caller returned the fixed listing for reports. Unknown names, different case and extra arguments yielded refusals. No external tool body or shell ran. |
| [team_tool_confirmation.py](team_tool_confirmation.py) | PASS (offline) | The leader owned the staging tool. The simulation ran only on approval, including after a readiness review. |
| [team_tool_confirmation_stream.py](team_tool_confirmation_stream.py) | PASS (offline) | The leader resumed by ID in SQLite after review. Approval and denial were independent for two services. No PostgreSQL connection was needed. |
| [user_input_required.py](user_input_required.py) | PASS (offline) | The model-facing tool had no destination or budget fields. The resumed tool received Lisbon and 900 euros. Either blank answer stopped the run. |
| [user_input_required_stream.py](user_input_required_stream.py) | PASS (offline) | The model supplied the city and date. The caller supplied only the passenger alias. A missing date or blank alias prevented execution. |

## 25 December 2026 · Offline team decisions

Development and demo interpreters imported the scripts without credentials, output or local files. Runs used isolated state and simulated OpenAI responses with network access blocked. No live provider behavior was tested.

### confirmation_required_with_dependencies.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/03_teams/20_human_in_the_loop/confirmation_required_with_dependencies.py` from the repository root.

**Result:** Approval removed DEMO from Sam’s in-memory list. Rejection and the default Enter response left both symbols. A direct answer made no change. A failed member after approval surfaced even when the leader completed.

---

### multi_round_user_input.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/03_teams/20_human_in_the_loop/multi_round_user_input.py` from the repository root.

**Result:** Each of two runs collected a name and then cuisine and budget. All three values reached the tool results. Blank input stopped either round, a third pause raised, and member and leader failures surfaced. The temporary SQLite file was gone on exit.

---

## Historical validation run 2026-02-15T00:44:18

## Pattern Check
**Status:** PASS
**Notes:** Passed.

## OpenAIChat references
- TEST_LOG.md

---

### confirmation_required.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** DEBUG ******************* Team ID: weatherteam *******************              
DEBUG ************* Session ID: team_weather_session *************              
DEBUG *** Team Run Start: 3c570e62-ff00-4cf6-acf7-a9cfe2fa5b04 ***              
DEBUG Processing tools for model                                                
DEBUG Added tool delegate_task_to_member                                        
DEBUG Getting messages from previous runs: 0                                    
DEBUG ------------------ OpenAI Response Start -------------------              
DEBUG ---------------------- Model: gpt-5.2 ----------------------              
DEBUG ========================== system ==========================              
DEBUG You coordinate a team of specialized AI agents to fulfill the user's      
      request. Delegate to members when their expertise or tools are needed. For
      straightforward requests you can handle directly — including using your   
      own tools — respond without delegating.                                   
                                                                                
      <team_members>                                              

---

### confirmation_rejected_stream.py

**Status:** PASS

**Description:** Cookbook execution attempt

**Result:** DEBUG ******************* Team ID: admin-team ********************              
DEBUG ***** Session ID: 5b3376eb-76d4-46d7-9f4e-bf190b54d145 *****              
DEBUG Creating new TeamSession: 5b3376eb-76d4-46d7-9f4e-bf190b54d145            
DEBUG *** Team Run Start: 82613f03-d664-44cb-9893-feda88d890c3 ***              
DEBUG Processing tools for model                                                
DEBUG Added tool delegate_task_to_member                                        
DEBUG --------------- OpenAI Response Stream Start ---------------              
DEBUG -------------------- Model: gpt-5-mini ---------------------              
DEBUG ========================== system ==========================              
DEBUG You coordinate a team of specialized AI agents to fulfill the user's      
      request. Delegate to members when their expertise or tools are needed. For
      straightforward requests you can handle directly — including using your   
      own tools — respond without delegating.                                   
                                                                                
      <team_members>                                              

---

### confirmation_required_async.py

**Status:** PASS

**Description:** Cookbook execution attempt

**Result:** DEBUG ******************* Team ID: devops-team *******************              
DEBUG ***** Session ID: 75b1c459-143f-49ff-8b46-bd8a39b8fa3a *****              
DEBUG *** Team Run Start: 778be127-e7c7-4bad-9f8d-10f16df34e32 ***              
DEBUG Creating new TeamSession: 75b1c459-143f-49ff-8b46-bd8a39b8fa3a            
DEBUG Processing tools for model                                                
DEBUG Added tool delegate_task_to_member                                        
DEBUG --------------- OpenAI Async Response Start ----------------              
DEBUG -------------------- Model: gpt-5-mini ---------------------              
DEBUG ========================== system ==========================              
DEBUG You coordinate a team of specialized AI agents to fulfill the user's      
      request. Delegate to members when their expertise or tools are needed. For
      straightforward requests you can handle directly — including using your   
      own tools — respond without delegating.                                   
                                                                                
      <team_members>                                              

---

### confirmation_rejected.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### external_tool_execution.py

**Status:** PASS

**Description:** Cookbook execution attempt

**Result:** DEBUG **************** Team ID: communicationteam ****************              
DEBUG ************** Session ID: team_email_session **************              
DEBUG *** Team Run Start: 78a4deb6-3eab-429f-be3e-e3242e8c6f49 ***              
DEBUG Processing tools for model                                                
DEBUG Added tool delegate_task_to_member                                        
DEBUG Getting messages from previous runs: 8                                    
DEBUG Adding 8 messages from history                                            
DEBUG ------------------ OpenAI Response Start -------------------              
DEBUG ---------------------- Model: gpt-5.2 ----------------------              
DEBUG ========================== system ==========================              
DEBUG You coordinate a team of specialized AI agents to fulfill the user's      
      request. Delegate to members when their expertise or tools are needed. For
      straightforward requests you can handle directly — including using your   
      own tools — respond without delegating.                                   
                                                                  

---

### confirmation_required_async_stream.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### external_tool_execution_stream.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** DEBUG ******************** Team ID: sre-team *********************              
DEBUG ***** Session ID: a66157f9-4d2e-477e-b105-55bcdc80771c *****              
DEBUG Creating new TeamSession: a66157f9-4d2e-477e-b105-55bcdc80771c            
DEBUG *** Team Run Start: b20e64f2-f4ec-4f6e-a4b6-02812dcb8fc8 ***              
DEBUG Processing tools for model                                                
DEBUG Added tool delegate_task_to_member                                        
DEBUG --------------- OpenAI Response Stream Start ---------------              
DEBUG -------------------- Model: gpt-5-mini ---------------------              
DEBUG ========================== system ==========================              
DEBUG You coordinate a team of specialized AI agents to fulfill the user's      
      request. Delegate to members when their expertise or tools are needed. For
      straightforward requests you can handle directly — including using your   
      own tools — respond without delegating.                                   
                                                                                
      <team_members>                                              

---

### user_input_required.py

**Status:** PASS

**Description:** Cookbook execution attempt

**Result:** DEBUG ******************* Team ID: travelteam ********************              
DEBUG ************* Session ID: team_travel_session **************              
DEBUG *** Team Run Start: 5a47ff42-3930-4c9f-957c-8a96006dc932 ***              
DEBUG Processing tools for model                                                
DEBUG Added tool delegate_task_to_member                                        
DEBUG Getting messages from previous runs: 2                                    
DEBUG Adding 2 messages from history                                            
DEBUG ------------------ OpenAI Response Start -------------------              
DEBUG -------------------- Model: gpt-5-mini ---------------------              
DEBUG ========================== system ==========================              
DEBUG You coordinate a team of specialized AI agents to fulfill the user's      
      request. Delegate to members when their expertise or tools are needed. For
      straightforward requests you can handle directly — including using your   
      own tools — respond without delegating.                                   
                                                                  

---

### user_input_required_stream.py

**Status:** PASS

**Description:** Cookbook execution attempt

**Result:** DEBUG ******************* Team ID: travel-team *******************              
DEBUG ***** Session ID: 128d8036-431a-4dab-85f0-f57bdf3a1477 *****              
DEBUG Creating new TeamSession: 128d8036-431a-4dab-85f0-f57bdf3a1477            
DEBUG *** Team Run Start: 02d920a0-522a-44a3-8a52-f5d633b845af ***              
DEBUG Processing tools for model                                                
DEBUG Added tool delegate_task_to_member                                        
DEBUG --------------- OpenAI Response Stream Start ---------------              
DEBUG -------------------- Model: gpt-5-mini ---------------------              
DEBUG ========================== system ==========================              
DEBUG You coordinate a team of specialized AI agents to fulfill the user's      
      request. Delegate to members when their expertise or tools are needed. For
      straightforward requests you can handle directly — including using your   
      own tools — respond without delegating.                                   
                                                                                
      <team_members>                                              

---

### confirmation_required_stream.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### team_tool_confirmation.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### team_tool_confirmation_stream.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---
