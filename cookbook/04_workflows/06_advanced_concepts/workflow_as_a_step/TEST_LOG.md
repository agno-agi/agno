# Test Log

## 25 December 2026 · Offline checks

Development and demo used temporary state with external connections blocked. Provider responses, where needed, were simulated.

### cookbook/04_workflows/06_advanced_concepts/workflow_as_a_step/nested_workflow_pass_direct_workflow.py

**Status:** PASS

**Description:** See how Agno names the step it creates for a nested workflow.

**Result:** The first step was named Count votes and the report showed that three of four chose Friday.

---

### cookbook/04_workflows/06_advanced_concepts/workflow_as_a_step/nested_workflow_with_condition.py

**Status:** PASS

**Description:** Choose which draft to send to the next step using a condition.

**Result:** The default draft changed from seven to four. The text-only draft passed through unchanged.

---

### cookbook/04_workflows/06_advanced_concepts/workflow_as_a_step/nested_workflow_with_loop.py

**Status:** PASS

**Description:** Carry the previous selection into the next pass of a nested loop.

**Result:** The second pass retained the first title. The loop stopped before the third title and passed both readings to the newsletter.

---

### cookbook/04_workflows/06_advanced_concepts/workflow_as_a_step/nested_workflow_events.py

**Status:** PASS

**Description:** Follow a headline from the inner editor to the outer newsletter.

**Result:** The editor ran at depth one. The newsletter completed at depth zero. Each step kept its ID and the two workflow run IDs were distinct.

---

### cookbook/04_workflows/06_advanced_concepts/workflow_as_a_step/nested_workflow_with_router.py

**Status:** PASS

**Description:** Select a specialist in a nested workflow and pass the answer to an editor.

**Result:** Each of the three prompts selected the intended specialist. In all three cases the second model request used the specialist’s reply.

---

## 24 December 2026 · Workflow guide checks

Development and demo Python both ran the scripts from isolated temporary directories. Imports ran without keys. Model calls, where needed, used local responses with network access blocked.

### [nested_workflow.py](nested_workflow.py)

**PASS** · Named and direct nesting emitted depths 1 and 0 and a $25 receipt.

### [deeply_nested_workflow.py](deeply_nested_workflow.py)

**PASS** · Three levels combined two parallel results into a total of 23 and a peak of 8.
