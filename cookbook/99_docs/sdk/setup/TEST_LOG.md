# Setup guide checks

## 28 December 2026

Development and demo Python ran in temporary directories. The tests used scripted Responses API replies with outbound traffic blocked.

### sorting_hat.py

**Status:** PASS offline

**Result:** The workspace exposed list, read and search. The tool returned all three filenames to the model. The streamed response included each name and the files remained unchanged.

### workbench.py

**Status:** PASS offline

**Result:** Import did not start Uvicorn or create the database. The launch path selected loopback port 7777. In-process HTTP requests listed the agent, read the itinerary and receipts and returned the scripted train time and total. The second question used the previous response ID. SQLite opened in temporary storage. Long-term memory and live model behavior were not tested.
