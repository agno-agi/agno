# Team quickstart test log

## 27 December 2026 · Local checks

Temporary data and scripted model responses. No live provider calls.

### basic_coordination.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/03_teams/00_quickstart/basic_coordination.py` from the repository root.

**Result:** The writer received the timed agenda. Its invitation reached the leader and the final answer streamed to the terminal.

---

### route_to_specialist.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/03_teams/00_quickstart/route_to_specialist.py` from the repository root.

**Result:** The Spanish member received the original question and its direct answer reached the terminal.

---

### delegate_to_all_members.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/03_teams/00_quickstart/delegate_to_all_members.py` from the repository root.

**Result:** Both club tools ran and both reports appeared in the final leader request.

---

## 25 December 2026 · Session and history checks

The development and demo environments both used isolated temporary directories and local imports without credentials. OpenAI responses were simulated with network access blocked. Token counts are fixture values.

### [../06_session/route_with_history.py](../06_session/route_with_history.py)

**PASS** · The leader's second model request for routing included Tokyo. The two specialists used local sample weather and activity tools.

### [../08_context_management/share_member_interactions.py](../08_context_management/share_member_interactions.py)

**PASS** · The second member received the first member’s fictional support code inside the interaction context.

### [../06_session/team_history.py](../06_session/team_history.py)

**PASS** · The Spanish member received the German introduction including Mira in the team history.

---

### route_to_specialist.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Route a multilingual question. Run `python cookbook/03_teams/00_quickstart/route_to_specialist.py`.

**Result:** The Spanish member received the unmodified input. Only the leader and that member were called. Ran twice per environment with scripted OpenAI Responses transport. Live model choices remain unverified.

---

### delegate_to_all_members.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Ask two coding clubs for advice. Run `python cookbook/03_teams/00_quickstart/delegate_to_all_members.py`.

**Result:** The library and school read separate local notes and both answers reached the leader. Ran twice per environment with scripted OpenAI Responses transport. Live model choices remain unverified.

---

### ../06_session/route_with_history.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Route a follow-up using team history. Run `python cookbook/03_teams/06_session/route_with_history.py`.

**Result:** The leader received the Tokyo forecast on turn two. The guide used the activities tool and received Ueno Park. Ran twice per environment with scripted OpenAI Responses transport. Live model choices remain unverified.

---

### ../06_session/team_history.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Share team history with a specialist. Run `python cookbook/03_teams/06_session/team_history.py`.

**Result:** The Spanish request contained the earlier German introduction in its team history. Ran twice per environment with scripted OpenAI Responses transport. Live model choices remain unverified.

---

### ../06_session/member_history.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Keep separate histories for each member. Run `python cookbook/03_teams/06_session/member_history.py`.

**Result:** The German follow-up included only Mira’s introduction. The Spanish one included only Luis’s. Ran twice per environment with scripted OpenAI Responses transport. Live model choices remain unverified.

---

### ../08_context_management/share_member_interactions.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Share member interactions within one run. Run `python cookbook/03_teams/08_context_management/share_member_interactions.py`.

**Result:** The local profile tool returned ALPINE-42. Billing received it in the interaction context even though the leader omitted it from the task. Ran twice per environment with scripted OpenAI Responses transport. Live model choices remain unverified.

---

### ../01_modes/broadcast/concurrent_member_agents.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Watch concurrent members in a stream. Run `python cookbook/03_teams/01_modes/broadcast/concurrent_member_agents.py`.

**Result:** Both async requests reached the test transport before either was released. The script displayed both names and the final team text. Ran twice per environment with scripted OpenAI Responses transport. Live model choices remain unverified.

---

### ../13_run_control/response_caching.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Cache leader and writer responses. Run `python cookbook/03_teams/13_run_control/response_caching.py`.

**Result:** The first turn made three requests. The repeat used the cache and made no further requests. Ran twice per environment with scripted OpenAI Responses transport. Live model choices remain unverified.

---

### ../01_modes/broadcast/review_undo_send.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Broadcast one product decision. Run `python cookbook/03_teams/01_modes/broadcast/review_undo_send.py`.

**Result:** All three reviewers received the same original question and the leader received all three reviews. Ran twice per environment with scripted OpenAI Responses transport. Live model choices remain unverified.

---

### ../01_modes/coordinate/nested_teams.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Pass evidence between two teams. Run `python cookbook/03_teams/01_modes/coordinate/nested_teams.py`.

**Result:** Both nested teams used both of their members. The writing team received the research summary. Ran twice per environment with scripted OpenAI Responses transport. Live model choices remain unverified.

---

### ../01_modes/tasks/plan_and_test.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Turn requirements into a launch checklist. Run `python cookbook/03_teams/01_modes/tasks/plan_and_test.py`.

**Result:** Both tasks completed. The second task included the 30-second requirement and the tester checked 31 seconds. An earlier variation that created both tasks up front left the second task blocked in a single model turn. Ran twice per environment with scripted OpenAI Responses transport. Live model choices remain unverified.

---

### basic_coordination.py (2026-12-15)

**Status:** PASS

**Test mode:** LIVE with `openai:gpt-6.1-terra` and a temporary working directory.

**Command:** `.venvs/demo/bin/python cookbook/03_teams/00_quickstart/basic_coordination.py`

**Description:** Asked the team to invite new contributors to a 45-minute workshop and inspected the member responses.

**Result:** The planner allocated 45 minutes across seven activities, from choosing an issue to responding to feedback. The writer also returned a response and the team run completed.

---

## Validation run 2026-02-15T00:34:21

## Pattern Check
**Status:** PASS
**Notes:** Passed.

## OpenAIChat references
- TEST_LOG.md

---

### basic_coordination.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### route_to_specialist.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### ../06_session/route_with_history.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### delegate_to_all_members.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### ../06_session/member_history.py

**Status:** PASS

**Description:** Cookbook execution attempt

**Result:** DEBUG *********** Team ID: multi-lingual-q-and-a-team ************              
DEBUG  Session ID: conversation_f43eb21b-84cb-49e7-90fb-56595df594e6            
DEBUG Creating new TeamSession:                                                 
      conversation_f43eb21b-84cb-49e7-90fb-56595df594e6                         
DEBUG *** Team Run Start: b1bbdea8-d5cc-4434-9717-7adc882fa687 ***              
DEBUG Processing tools for model                                                
DEBUG Added tool delegate_task_to_member                                        
DEBUG --------------- OpenAI Response Stream Start ---------------              
DEBUG ---------------------- Model: gpt-5.2 ----------------------              
DEBUG ========================== system ==========================              
DEBUG You coordinate a team of specialized AI agents to fulfill the user's      
      request. Delegate to members when their expertise or tools are needed. For
      straightforward requests you can handle directly — including using your   
      own tools — respond without delegating.                                   
                                                                  

---

### ../13_run_control/response_caching.py

**Status:** PASS

**Description:** Cookbook execution attempt

**Result:** DEBUG ****** Team ID: 383e3b9c-1acb-4d95-abc8-521b12bce557 *******              
DEBUG ***** Session ID: 3d473467-5739-4cda-ba00-986230573c74 *****              
DEBUG Creating new TeamSession: 3d473467-5739-4cda-ba00-986230573c74            
DEBUG *** Team Run Start: 6495ad93-b386-4a33-a46c-d2333cb9a568 ***              
DEBUG Processing tools for model                                                
DEBUG Added tool delegate_task_to_member                                        
INFO Cache hit for model response                                               
DEBUG Added RunOutput to Team Session                                           
DEBUG **** Team Run End: 6495ad93-b386-4a33-a46c-d2333cb9a568 ****              
┏━ Message ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
┃                                                                              ┃
┃ Write a very very very explanation of caching in software                    ┃
┃                                                                              ┃
┗━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┛
┏━ Response (0.5s) ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

---

### ../06_session/team_history.py

**Status:** PASS

**Description:** Cookbook execution attempt

**Result:** DEBUG *********** Team ID: multi-lingual-q-and-a-team ************              
DEBUG  Session ID: conversation_5f6ff1a0-f107-49ec-b18e-4fcd8ad2850a            
DEBUG Creating new TeamSession:                                                 
      conversation_5f6ff1a0-f107-49ec-b18e-4fcd8ad2850a                         
DEBUG *** Team Run Start: d7bb99ca-9dff-42f7-94f3-57ebd41c8d48 ***              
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

### ../08_context_management/share_member_interactions.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### ../01_modes/broadcast/concurrent_member_agents.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### ../01_modes/broadcast/review_undo_send.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### ../01_modes/coordinate/nested_teams.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### ../01_modes/tasks/plan_and_test.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### ../06_session/route_with_history.py

**Status:** PASS

**Description:** Example executed (demo run)

**Result:** PASS

---

### ../06_session/team_history.py

**Status:** PASS

**Description:** Example executed (demo run)

**Result:** PASS

---

### ../06_session/member_history.py

**Status:** PASS

**Description:** Example executed (demo run)

**Result:** PASS

---

### ../08_context_management/share_member_interactions.py

**Status:** PASS

**Description:** Example executed (demo run)

**Result:** PASS

---

### ../01_modes/broadcast/concurrent_member_agents.py

**Status:** PASS

**Description:** Example executed (demo run)

**Result:** PASS

---

### ../13_run_control/response_caching.py

**Status:** PASS

**Description:** Example executed (demo run)

**Result:** PASS

---

### ../01_modes/broadcast/review_undo_send.py

**Status:** PASS

**Description:** Example executed (demo run)

**Result:** PASS

---

### ../01_modes/coordinate/nested_teams.py

**Status:** FAIL

**Description:** Example execution attempt

**Result:** FAIL. Timeout after 120s

---

### ../01_modes/tasks/plan_and_test.py

**Status:** PASS

**Description:** Example executed (demo run)

**Result:** PASS

---
