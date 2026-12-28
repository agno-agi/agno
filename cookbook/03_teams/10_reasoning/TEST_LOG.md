# Team reasoning test log

## 28 December 2026 · Calculate credits from the workshop policy

**PASS** Both sync and async paths passed in both interpreters with scripted responses and embeddings. Used temporary LanceDB and real calculator calls. The policy excluded instructors, multiplication returned 36 and Writer received both pieces of information. The demo replay used the development LanceDB package.

## 2026-12-24 · Offline team checks

Both development and demo environments imported the examples in this check without credentials. No agents or indexes were created at import. In the development environment, an offline harness ran the scripts listed in this table twice with network access blocked, fixed embeddings and scripted model responses. Each run used a real temporary LanceDB table and removed it on exit. Live provider behavior and model decisions remain unverified.

| Script | Status | Observed result |
| --- | --- | --- |
| [reasoning_multi_purpose_team.py](reasoning_multi_purpose_team.py) | PASS (offline) | Both the default command and `--async` ran twice. The Researcher found the three-credit policy, the calculator returned 36 and the Writer received the result. The team used `analyze`. |

Related unit tests passed.

```bash
python -m pytest -q libs/agno/tests/unit/tools/test_calculator.py
```

## Validation run 2026-02-15T00:39:43

## Pattern Check
**Status:** PASS
**Notes:** Passed.

## OpenAIChat references
- TEST_LOG.md

---

### reasoning_multi_purpose_team.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Traceback (most recent call last):
  File "/Users/ab/conductor/workspaces/agno/tallinn/libs/agno/agno/tools/e2b.py", line 19, in <module>
    from e2b_code_interpreter import Sandbox
ModuleNotFoundError: No module named 'e2b_code_interpreter'

During handling of the above exception, another exception occurred:

Traceback (most recent call last):
  File "/Users/ab/conductor/workspaces/agno/tallinn/cookbook/03_teams/10_reasoning/reasoning_multi_purpose_team.py", line 18, in <module>
    from agno.tools.e2b import E2BTools
  File "/Users/ab/conductor/workspaces/agno/tallinn/libs/agno/agno/tools/e2b.py", line 21, in <module>
    raise ImportError("`e2b_code_interpreter` not installed. Please install using `pip install e2b_code_interpreter`")
ImportError: `e2b_code_interpreter` not installed. Please install using `pip install e2b_code_interpreter`

---

