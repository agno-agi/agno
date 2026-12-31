# Operations checks

25 December 2026. PASS in the development and demo environments. All imports ran without credentials. Model and embedding responses were scripted. HTTP checks used in-process requests. No live services or listeners were used. These checks cover control flow and data handling. They do not establish model quality or provider availability.

### [support.py](support.py)

**Status:** PASS

**Description:** Ask two specialists about a fictional checkout error. A second message on the same ticket clarifies the payment status.

**Result:** Two runs delegated to both specialists and reused ticket history. Temporary SQLite data disappeared on exit. A rejected request stopped the example.

---

### [incident.py](incident.py)

**Status:** PASS

**Description:** Turn a checkout incident into a triage assessment and a proposed plan. A failed assessment stops the workflow before planning.

**Result:** Two runs passed triage to planning with temporary SQLite storage. On a rejected first request the workflow stopped after one model call.

---

### [company_research.py](company_research.py)

**Status:** PASS

**Description:** Serve company profiles with a typed response. Only the search and fetch tools from the configured Parallel MCP endpoint are available.

**Result:** The service refused a missing key and rejected two unauthorized requests. A local MCP session listed three tools. Only search and fetch were exposed. A typed profile round-tripped with a missing optional field.
