# Test Log

## 24 December 2026 · Workflow guide checks

Development and demo Python both ran the scripts from isolated temporary directories. Imports ran without keys. Model calls, where needed, used local responses with network access blocked.

### [nested_workflow.py](nested_workflow.py)

**PASS** · Named and direct nesting emitted depths 1 and 0 and a $25 receipt.

### [deeply_nested_workflow.py](deeply_nested_workflow.py)

**PASS** · Three levels combined two parallel results into a total of 23 and a peak of 8.
