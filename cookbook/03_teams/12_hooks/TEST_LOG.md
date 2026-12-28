# Team hooks

## 28 December 2026 · Require contributions from both members

**PASS** Reproduced a whitespace-only answer earning credit before the fix. Both interpreters passed 14 offline cases across the three scripts, including a shared brief, rejected intake, an empty contribution, missing members, short plans, rejected reviews and a local notification preview. Regression tests cover empty, blank and missing text.

## 27 December 2026 · Offline replay

**PASS** · Checked the following scripts offline.

- [stream_hook.py](stream_hook.py)

The checks used temporary state and simulated responses where needed. Live services and model choices remain unverified.

## 25 December 2026 · Offline team checks

Both development and demo interpreters imported each script with no credentials, output or working-directory changes. Network access was blocked. Model responses came from local HTTP fixtures. Live provider behavior and usage remain unverified.

| Script | Status | Observed result |
| --- | --- | --- |
| [stream_hook.py](stream_hook.py) | PASS (offline) | Two text fragments produced a single preview addressed to the metadata recipient. The preview contained the complete response. |

## Offline checks on 24 December 2026

The development and demo interpreters ran each example with simulated OpenAI responses in a temporary directory. Imports made no requests. Ruff, mypy and the cookbook pattern check passed. No live API calls were made.

### pre_hook_input.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Check a task and send the same brief to both specialists. Entry point `python cookbook/03_teams/12_hooks/pre_hook_input.py`.

**Result:** Nine cases covered accepted, unclear, unrelated and single-specialist requests, low confidence, a negative safety assessment, malformed output and reviewer failure. Only the accepted brief reached the leader and both specialists.

---

### post_hook_output.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Check contributions, review the plan and credit the team. Entry point `python cookbook/03_teams/12_hooks/post_hook_output.py`.

**Result:** Twelve cases covered completed member runs, missing delegation, short plans and structured review. A failed or negative review withheld the draft. Accepted summaries included action items and both contributors.

---

# Validation run 2026-02-15T00:41:13

## Pattern Check
**Status:** PASS
**Notes:** Passed.

## OpenAIChat references
- TEST_LOG.md

---

### stream_hook.py

**Status:** PASS

**Description:** Cookbook execution attempt

**Result:** DEBUG ************** Team ID: financial-report-team **************              
DEBUG ***** Session ID: 715f0bab-4ced-41cb-905b-b9d8ad6dd975 *****              
DEBUG *** Team Run Start: b00aa94e-9eb8-4a52-9c1e-0bde25fe6ec5 ***              
DEBUG Creating new TeamSession: 715f0bab-4ced-41cb-905b-b9d8ad6dd975            
DEBUG Processing tools for model                                                
DEBUG Added tool get_current_stock_price from yfinance_tools                    
DEBUG Added tool get_company_info from yfinance_tools                           
DEBUG Added tool get_stock_fundamentals from yfinance_tools                     
DEBUG Added tool get_income_statements from yfinance_tools                      
DEBUG Added tool get_key_financial_ratios from yfinance_tools                   
DEBUG Added tool get_analyst_recommendations from yfinance_tools                
DEBUG Added tool get_company_news from yfinance_tools                           
DEBUG Added tool get_technical_indicators from yfinance_tools                   
DEBUG Added tool get_historical_stock_prices from yfinance_tools                
DEBUG ------------ OpenAI Async Response Stream Start ------------

---

### post_hook_output.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### pre_hook_input.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---
