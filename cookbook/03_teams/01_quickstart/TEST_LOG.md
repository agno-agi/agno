# Team quickstart test log

## 25 December 2026 · Session and history checks

The development and demo environments both used isolated temporary directories and local imports without credentials. OpenAI responses were simulated with network access blocked. Token counts are fixture values.

### [04_respond_directly_with_history.py](04_respond_directly_with_history.py)

**PASS** · The leader's second model request for routing included Tokyo. The two specialists used local sample weather and activity tools.

### [07_share_member_interactions.py](07_share_member_interactions.py)

**PASS** · The second member received the first member’s fictional support code inside the interaction context.

### [05_team_history.py](05_team_history.py)

**PASS** · The Spanish member received the German introduction including Mira in the team history.

---

### 02_respond_directly_router_team.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Route a multilingual question. Run `python cookbook/03_teams/01_quickstart/02_respond_directly_router_team.py`.

**Result:** The Spanish member received the unmodified input. Only the leader and that member were called. Ran twice per environment with scripted OpenAI Responses transport. Live model choices remain unverified.

---

### 03_delegate_to_all_members.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Ask two coding clubs for advice. Run `python cookbook/03_teams/01_quickstart/03_delegate_to_all_members.py`.

**Result:** The library and school read separate local notes and both answers reached the leader. Ran twice per environment with scripted OpenAI Responses transport. Live model choices remain unverified.

---

### 04_respond_directly_with_history.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Route a follow-up using team history. Run `python cookbook/03_teams/01_quickstart/04_respond_directly_with_history.py`.

**Result:** The leader received the Tokyo forecast on turn two. The guide used the activities tool and received Ueno Park. Ran twice per environment with scripted OpenAI Responses transport. Live model choices remain unverified.

---

### 05_team_history.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Share team history with a specialist. Run `python cookbook/03_teams/01_quickstart/05_team_history.py`.

**Result:** The Spanish request contained the earlier German introduction in its team history. Ran twice per environment with scripted OpenAI Responses transport. Live model choices remain unverified.

---

### 06_history_of_members.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Keep separate histories for each member. Run `python cookbook/03_teams/01_quickstart/06_history_of_members.py`.

**Result:** The German follow-up included only Mira’s introduction. The Spanish one included only Luis’s. Ran twice per environment with scripted OpenAI Responses transport. Live model choices remain unverified.

---

### 07_share_member_interactions.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Share member interactions within one run. Run `python cookbook/03_teams/01_quickstart/07_share_member_interactions.py`.

**Result:** The local profile tool returned ALPINE-42. Billing received it in the interaction context even though the leader omitted it from the task. Ran twice per environment with scripted OpenAI Responses transport. Live model choices remain unverified.

---

### 08_concurrent_member_agents.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Watch concurrent members in a stream. Run `python cookbook/03_teams/01_quickstart/08_concurrent_member_agents.py`.

**Result:** Both async requests reached the test transport before either was released. The script displayed both names and the final team text. Ran twice per environment with scripted OpenAI Responses transport. Live model choices remain unverified.

---

### 09_caching.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Cache leader and writer responses. Run `python cookbook/03_teams/01_quickstart/09_caching.py`.

**Result:** The first turn made three requests. The repeat used the cache and made no further requests. Ran twice per environment with scripted OpenAI Responses transport. Live model choices remain unverified.

---

### broadcast_mode.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Broadcast one product decision. Run `python cookbook/03_teams/01_quickstart/broadcast_mode.py`.

**Result:** All three reviewers received the same original question and the leader received all three reviews. Ran twice per environment with scripted OpenAI Responses transport. Live model choices remain unverified.

---

### nested_teams.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Pass evidence between two teams. Run `python cookbook/03_teams/01_quickstart/nested_teams.py`.

**Result:** Both nested teams used both of their members. The writing team received the research summary. Ran twice per environment with scripted OpenAI Responses transport. Live model choices remain unverified.

---

### task_mode.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Turn requirements into a launch checklist. Run `python cookbook/03_teams/01_quickstart/task_mode.py`.

**Result:** Both tasks completed. The second task included the 30-second requirement and the tester checked 31 seconds. An earlier variation that created both tasks up front left the second task blocked in a single model turn. Ran twice per environment with scripted OpenAI Responses transport. Live model choices remain unverified.

---

### 01_basic_coordination.py (2026-12-15)

**Status:** PASS

**Test mode:** LIVE with `openai:gpt-6.1-terra` and a temporary working directory.

**Command:** `.venvs/demo/bin/python cookbook/03_teams/01_quickstart/01_basic_coordination.py`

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

### 01_basic_coordination.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### 02_respond_directly_router_team.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### 04_respond_directly_with_history.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### 03_delegate_to_all_members.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### 06_history_of_members.py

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

### 09_caching.py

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

### 05_team_history.py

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

### 07_share_member_interactions.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### 08_concurrent_member_agents.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### broadcast_mode.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### nested_teams.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### task_mode.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### 04_respond_directly_with_history.py

**Status:** PASS

**Description:** Example executed (demo run)

**Result:** PASS

---

### 05_team_history.py

**Status:** PASS

**Description:** Example executed (demo run)

**Result:** PASS

---

### 06_history_of_members.py

**Status:** PASS

**Description:** Example executed (demo run)

**Result:** PASS

---

### 07_share_member_interactions.py

**Status:** PASS

**Description:** Example executed (demo run)

**Result:** PASS

---

### 08_concurrent_member_agents.py

**Status:** PASS

**Description:** Example executed (demo run)

**Result:** PASS

---

### 09_caching.py

**Status:** PASS

**Description:** Example executed (demo run)

**Result:** PASS

---

### broadcast_mode.py

**Status:** PASS

**Description:** Example executed (demo run)

**Result:** PASS

---

### nested_teams.py

**Status:** FAIL

**Description:** Example execution attempt

**Result:** FAIL. Timeout after 120s

---

### task_mode.py

**Status:** PASS

**Description:** Example executed (demo run)

**Result:** PASS

---
