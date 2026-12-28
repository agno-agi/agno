# Test log

## 28 December 2026 · State across turns

**PASS** All five scripts passed in both interpreters with local storage and scripted replies. Checked separate users, replacement of a shopping list with a pickup time, shared answers and nested list edits.

## 27 December 2026 · Offline replay

**PASS** · All 5 scripts in this section passed offline checks.

The checks used temporary state and simulated responses where needed. Live services and model choices remain unverified.

## 25 December 2026 · Team guide checks

Development and demo interpreters imported each listed script in a fresh process without credentials, stdout or working-directory changes. Offline runs used isolated data and scripted replies with network access blocked. Live service behavior, model decisions and token usage remain unverified.

| Script | Status | Offline result |
| --- | --- | --- |
| [change_state_on_run.py](change_state_on_run.py) | PASS (offline) | All four requests had the expected user name and age in the actual instructions, including both reloads. |
| [overwrite_stored_session_state.py](overwrite_stored_session_state.py) | PASS (offline) | The second SQLite state had the pickup time and no shopping list. The previous value was absent from the new state context. |
| [nested_shared_state.py](nested_shared_state.py) | PASS (offline) | Two nested teams shared ingredients across three requests. The chef received the grocery tool result. The list ended with eggs and the log contained three chores. Duplicate and clear operations were checked locally. |
| [state_sharing.py](state_sharing.py) | PASS (offline) | The routed advisor saw the stored profile in both turns. With `--report` the writer received the preceding research through shared interactions, independently of the delegation message. |
| [agentic_session_state.py](agentic_session_state.py) | PASS (offline) | Delegated updates to the shopping list persisted through the second question. The saved list contained only milk and bread. |

## 2026-12-24 · Keep a shared shopping list

Each command below identifies an entry point replayed twice in both the development and demo environments. The offline checks used temporary state and local model responses. Imports made no requests or `tmp/` directory. Ruff, scoped mypy and the pattern check passed. Live responses, timing and provider access remain unverified.

### agentic_session_state.py

**Status:** PASS (offline)

**Description:** Track shopping list changes across two requests in one team session.

`python cookbook/03_teams/21_state/agentic_session_state.py`

**Result:** The delegated shopper updated the shared list twice. The second request received the earlier list and the saved state ended with milk and bread.

# Validation run 2026-02-15T00:44:54

## Pattern Check
**Status:** PASS
**Notes:** Passed.

## OpenAIChat references
- TEST_LOG.md

---

### overwrite_stored_session_state.py

**Status:** PASS

**Description:** Cookbook execution attempt

**Result:** DEBUG ****** Team ID: b5adf0a2-0039-4bd4-a525-0c6aaca206ce *******              
DEBUG ***** Session ID: 9691a45b-e05f-4a55-9941-0db961a15c01 *****              
DEBUG Creating new TeamSession: 9691a45b-e05f-4a55-9941-0db961a15c01            
DEBUG *** Team Run Start: ad7c05be-b49d-4ea6-8674-3ddc09703572 ***              
DEBUG --------------- OpenAI Response Stream Start ---------------              
DEBUG ---------------------- Model: gpt-5.2 ----------------------              
DEBUG ========================== system ==========================              
DEBUG <additional_information>                                                  
      - Use markdown to format your answers.                                    
      </additional_information>                                                 
                                                                                
                                                                                
      <session_state>                                                           
      {'shopping_list': ['Potatoes'], 'current_session_id':                     
      '9691a45b-e05f-4a55-9941-0db961a15c01', 'current_run_id':   

---

### change_state_on_run.py

**Status:** PASS

**Description:** Cookbook execution attempt

**Result:** DEBUG ****** Team ID: 32ad73d4-c9ec-4c29-94bb-dfe3b75e1455 *******              
DEBUG *************** Session ID: user_1_session_1 ***************              
DEBUG Creating new TeamSession: user_1_session_1                                
DEBUG *** Team Run Start: 8e4da6d3-8186-43a2-8dde-05399c3ff1df ***              
DEBUG ------------------ OpenAI Response Start -------------------              
DEBUG ---------------------- Model: gpt-5.2 ----------------------              
DEBUG ========================== system ==========================              
DEBUG Users name is John and age is 30                                          
DEBUG =========================== user ===========================              
DEBUG What is my name?                                                          
DEBUG ======================== assistant =========================              
DEBUG Your name is John.                                                        
DEBUG ************************  METRICS  *************************              
DEBUG * Tokens:                      input=24, output=9, total=33               
DEBUG * Duration:                    1.1275s                      

---

### agentic_session_state.py

**Status:** PASS

**Description:** Cookbook execution attempt

**Result:** INFO Setting default model to OpenAI Chat                                       
DEBUG ****** Team ID: dbc4e82f-1b3a-47db-8965-7ba35dbb879c *******              
DEBUG ***** Session ID: 037b8647-a5fc-4072-a7e0-6c165af91d1a *****              
DEBUG Creating new TeamSession: 037b8647-a5fc-4072-a7e0-6c165af91d1a            
DEBUG *** Team Run Start: b5964e47-e837-4bac-9c6e-59aaf6c363de ***              
DEBUG Processing tools for model                                                
WARNING  Could not parse args for update_session_state:                         
         functools.partial(<function _update_session_state_tool at 0x1200cf560>,
         Team(members=[Agent(model=OpenAIResponses(id='gpt-5-mini',             
         name='OpenAIResponses', provider='OpenAI',                             
         supports_native_structured_outputs=True,                               
         supports_json_schema_outputs=False, _tool_choice=None,                 
         system_prompt=None, instructions=None, tool_message_role='tool',       
         assistant_message_role='assistant', cache_response=False,              
         cache_ttl=None, cache_dir=None, retries=0, delay_between_

---

### nested_shared_state.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### state_sharing.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---
