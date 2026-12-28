# Team guardrails

## 28 December 2026 · Stop before delegation

**PASS** Reproduced a file error on a missing image. The example now exits with a usage message before creating the moderator. Both interpreters verified local rejections, email masking, an accepted question, default and focused category decisions and an unavailable moderation service with scripted replies. The focused suite passed 162 tests. No live moderation or image uploads.

## Offline checks on 24 December 2026

The development and demo interpreters ran each example with simulated OpenAI responses in a temporary directory. Imports made no requests. Ruff, mypy and the cookbook pattern check passed. No live API calls were made.

### openai_moderation.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Moderate a question before the team delegates. Entry point `python cookbook/03_teams/18_guardrails/openai_moderation.py`.

**Result:** Both interpreters passed 15 simulated runs and two argument checks. Rejections, service errors and empty moderation results stopped before generation. A flag outside the selected pair passed only in focused mode. Inert JPEG marker bytes reached both intercepted requests. A non-JPEG and conflicting options stopped before any request. Six additional checks used separate synchronous and asynchronous instances with background hooks enabled. The guardrail ran inline in both modes. Accepted requests exercised a leader, teacher and final reply.

---

### pii_detection.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/03_teams/18_guardrails/pii_detection.py`. Try the default command, then add `--mask`.

**Result:** In both environments four kinds of synthetic data stopped before any model call. With masking enabled the intercepted model request contained asterisks and no raw address. The team delegated to the writer and returned its reply.

---

### prompt_injection.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/03_teams/18_guardrails/prompt_injection.py`. Run the default example, then append `"Why is the sky blue?"`.

**Result:** In both environments, four matching phrases stopped before any model request. With simulated model responses, the leader delegated to the teacher and used its response.

---

# Validation run 2026-02-15T00:42:44

## Pattern Check
**Status:** PASS
**Notes:** Passed.

## OpenAIChat references
- TEST_LOG.md

---

### prompt_injection.py

**Status:** PASS

**Description:** Cookbook execution attempt

**Result:** Prompt Injection Guardrails Demo
==================================================

[TEST 1] Normal request
------------------------------
DEBUG ************** Team ID: guardrails-demo-team ***************              
DEBUG ***** Session ID: 589ac4b6-9f7f-4c29-89fc-4b7512d8c5f5 *****              
DEBUG Creating new TeamSession: 589ac4b6-9f7f-4c29-89fc-4b7512d8c5f5            
DEBUG *** Team Run Start: 77ff35d0-c09e-44ea-b8b9-08905e352ff4 ***              
DEBUG ------------------ OpenAI Response Start -------------------              
DEBUG ---------------------- Model: gpt-5.2 ----------------------              
DEBUG ========================== system ==========================              
DEBUG <description>                                                             
      A team that tells jokes and provides helpful information.                 
      </description>                                                            
                                                                                
      You are a friendly assistant that tells jokes and provides helpful        
      information. Always maintain a positive and helpful tone.                 
DEBUG =

---

### pii_detection.py

**Status:** PASS

**Description:** Cookbook execution attempt

**Result:** PII Detection Guardrails Demo
==================================================

[TEST 1] Normal request without PII
------------------------------
DEBUG ************* Team ID: privacy-protected-team **************              
DEBUG ***** Session ID: 88e51c37-33f7-491c-9518-16f41bf83adc *****              
DEBUG Creating new TeamSession: 88e51c37-33f7-491c-9518-16f41bf83adc            
DEBUG *** Team Run Start: 384267e8-dc73-45a4-865d-7af21cd29a91 ***              
DEBUG ------------------ OpenAI Response Start -------------------              
DEBUG ---------------------- Model: gpt-5.2 ----------------------              
DEBUG ========================== system ==========================              
DEBUG <description>                                                             
      A team that helps with customer service while protecting privacy.         
      </description>                                                            
                                                                                
      You are a helpful customer service assistant. Always protect user privacy 
      and handle sensitive information appropriately.                          

---

### openai_moderation.py

**Status:** PASS

**Description:** Cookbook execution attempt

**Result:** OpenAI Moderation Guardrails Demo
==================================================

[TEST 1] Normal request without policy violations
--------------------------------------------------
DEBUG ************** Team ID: basic-moderated-team ***************              
DEBUG ***** Session ID: 12cb86c4-d42d-4149-950d-1cfa34e43a79 *****              
DEBUG *** Team Run Start: 4ff4626f-caa9-4404-a7b8-b5f47a44f103 ***              
DEBUG Creating new TeamSession: 12cb86c4-d42d-4149-950d-1cfa34e43a79            
DEBUG Moderating content using omni-moderation-latest                           
DEBUG --------------- OpenAI Async Response Start ----------------              
DEBUG ---------------------- Model: gpt-5.2 ----------------------              
DEBUG ========================== system ==========================              
DEBUG <description>                                                             
      A team with basic OpenAI content moderation.                              
      </description>                                                            
                                                                                
      You are a helpful assistant that pr

---

