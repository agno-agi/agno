# Knowledge test log

## 28 December 2026 · Preview and search local knowledge

**PASS** Ran all five scripts twice in both interpreters with temporary indexes and scripted model, embedding and search responses. The demo checks used the development LanceDB package. Confirmed fixed and model-selected filters excluded the other profile. A second session retrieved the new time and existing lead. The release checklists stayed separate. Three --search tests covered two named projects and a miss without creating a team.

## 27 December 2026 · Offline replay

**PASS** · Checked the following scripts offline.

- [team_with_knowledge.py](team_with_knowledge.py)

The checks used temporary state and simulated responses where needed. Live services and model choices remain unverified.

## 25 December 2026 · Team knowledge and learning

Development and demo interpreters imported each listed script in a fresh process without credentials or working-directory changes. Two runs used real local LanceDB, fixed embeddings, scripted model responses and a local search reply. The demo interpreter used the development environment's installed LanceDB packages. External calls were blocked. Live provider decisions, service behavior and billing remain unverified.

| Script | Status | Offline result |
| --- | --- | --- |
| [team_with_knowledge.py](team_with_knowledge.py) | PASS (offline) | The leader searched the temporary support pilot note with hybrid retrieval. The web researcher returned a simulated public reference. |

## 2026-12-24 · Offline verification

Imported each script without credentials or working-directory changes. The development interpreter ran the examples with network access blocked and scripted responses. Each example ran twice in an isolated working directory. Vector search used real temporary LanceDB tables with fixed embeddings. All temporary tables were removed. Live provider behavior and model choices remain unverified.

The related team tests passed (17 cases).

```bash
python -m pytest -q libs/agno/tests/unit/team/test_knowledge_retriever_tool_priority.py libs/agno/tests/unit/team/test_apply_to_context.py
```

| Script | Status | Observed result |
| --- | --- | --- |
| [team_with_knowledge.py](team_with_knowledge.py) | PASS (offline) | The leader retrieved the support pilot from a real hybrid LanceDB search. It delegated to the Web Researcher, which called a simulated web search. |
| [team_with_knowledge_filters.py](team_with_knowledge_filters.py) | PASS (offline) | Verified that only the Jordan Mitchell record reached the Interviewer after the fixed filter. |
| [team_with_agentic_knowledge_filters.py](team_with_agentic_knowledge_filters.py) | PASS (offline) | The scripted leader supplied the Taylor Brooks filter. Only that profile appeared in the search result and the delegated task. |
| [team_with_custom_retriever.py](team_with_custom_retriever.py) | PASS (offline) | Checked both automatic references and the search tool. The general request returned release sign-off steps. The mobile dependency selected the store review checklist. Both were passed to the Planner. |
| [team_update_knowledge.py](team_update_knowledge.py) | PASS (offline) | The editor called `add_to_knowledge`. The reader retrieved the existing triage lead and the new 09:30 UTC schedule from LanceDB and passed them to the Coordinator. |

## Validation run 2026-02-15T00:58:04

### Pattern Check

**Status:** PASS

**Notes:** No pattern violations detected.

### OpenAIChat references

**Found in:**
- TEST_LOG.md

---

### team_with_knowledge.py

**Status:** FAIL

**Description:** Example execution attempt

**Result:** FAIL. Traceback (most recent call last):
  File "/Users/ab/conductor/workspaces/agno/tallinn/libs/agno/agno/vectordb/lancedb/lance_db.py", line 8, in <module>
    import lancedb
ModuleNotFoundError: No module named 'lancedb'

During handling of the above exception, another exception occurred:

Traceback (most recent call last):
  File "/Users/ab/conductor/workspaces/agno/tallinn/cookbook/03_teams/04_knowledge/team_with_knowledge.py", line 16, in <module>
    from agno.vectordb.lancedb import LanceDb, SearchType
  File "/Users/ab/conductor/workspaces/agno/tallinn/libs/agno/agno/vectordb/lancedb/__init__.py", line 1, in <module>
    from agno.vectordb.lancedb.lance_db import LanceDb, SearchType
  File "/Users/ab/conductor/workspaces/agno/tallinn/libs/agno/agno/vectordb/lancedb/lance_db.py", line 11, in <module>
    raise ImportError("`lancedb` not installed. Please install using `pip install lancedb`")
ImportError: `lancedb` not installed. Please install using `pip install lancedb`

---

### team_with_knowledge_filters.py

**Status:** FAIL

**Description:** Example execution attempt

**Result:** FAIL. Traceback (most recent call last):
  File "/Users/ab/conductor/workspaces/agno/tallinn/libs/agno/agno/vectordb/lancedb/lance_db.py", line 8, in <module>
    import lancedb
ModuleNotFoundError: No module named 'lancedb'

During handling of the above exception, another exception occurred:

Traceback (most recent call last):
  File "/Users/ab/conductor/workspaces/agno/tallinn/cookbook/03_teams/04_knowledge/team_with_knowledge_filters.py", line 17, in <module>
    from agno.vectordb.lancedb import LanceDb
  File "/Users/ab/conductor/workspaces/agno/tallinn/libs/agno/agno/vectordb/lancedb/__init__.py", line 1, in <module>
    from agno.vectordb.lancedb.lance_db import LanceDb, SearchType
  File "/Users/ab/conductor/workspaces/agno/tallinn/libs/agno/agno/vectordb/lancedb/lance_db.py", line 11, in <module>
    raise ImportError("`lancedb` not installed. Please install using `pip install lancedb`")
ImportError: `lancedb` not installed. Please install using `pip install lancedb`

---

### team_with_agentic_knowledge_filters.py

**Status:** FAIL

**Description:** Example execution attempt

**Result:** FAIL. Traceback (most recent call last):
  File "/Users/ab/conductor/workspaces/agno/tallinn/libs/agno/agno/vectordb/lancedb/lance_db.py", line 8, in <module>
    import lancedb
ModuleNotFoundError: No module named 'lancedb'

During handling of the above exception, another exception occurred:

Traceback (most recent call last):
  File "/Users/ab/conductor/workspaces/agno/tallinn/cookbook/03_teams/04_knowledge/team_with_agentic_knowledge_filters.py", line 16, in <module>
    from agno.vectordb.lancedb import LanceDb
  File "/Users/ab/conductor/workspaces/agno/tallinn/libs/agno/agno/vectordb/lancedb/__init__.py", line 1, in <module>
    from agno.vectordb.lancedb.lance_db import LanceDb, SearchType
  File "/Users/ab/conductor/workspaces/agno/tallinn/libs/agno/agno/vectordb/lancedb/lance_db.py", line 11, in <module>
    raise ImportError("`lancedb` not installed. Please install using `pip install lancedb`")
ImportError: `lancedb` not installed. Please install using `pip install lancedb`

---

### team_with_custom_retriever.py

**Status:** FAIL

**Description:** Example execution attempt

**Result:** FAIL. Timeout after 120s

---

### team_update_knowledge.py

**Status:** FAIL

**Description:** Example execution attempt

**Result:** FAIL. Traceback (most recent call last):
  File "/Users/ab/conductor/workspaces/agno/tallinn/libs/agno/agno/vectordb/lancedb/lance_db.py", line 8, in <module>
    import lancedb
ModuleNotFoundError: No module named 'lancedb'

During handling of the above exception, another exception occurred:

Traceback (most recent call last):
  File "/Users/ab/conductor/workspaces/agno/tallinn/cookbook/03_teams/04_knowledge/team_update_knowledge.py", line 12, in <module>
    from agno.vectordb.lancedb import LanceDb
  File "/Users/ab/conductor/workspaces/agno/tallinn/libs/agno/agno/vectordb/lancedb/__init__.py", line 1, in <module>
    from agno.vectordb.lancedb.lance_db import LanceDb, SearchType
  File "/Users/ab/conductor/workspaces/agno/tallinn/libs/agno/agno/vectordb/lancedb/lance_db.py", line 11, in <module>
    raise ImportError("`lancedb` not installed. Please install using `pip install lancedb`")
ImportError: `lancedb` not installed. Please install using `pip install lancedb`

---
