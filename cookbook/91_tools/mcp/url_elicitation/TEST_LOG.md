# Test Log

## 28 December 2026 · [Calendar Agent in AgentOS](link_agentos.py)

**Status:** PASS (local)

**Description:** Started the AgentOS app with a real stdio MCP server, a temporary SQLite database, a custom loopback port and scripted model replies in both development and demo Python.

**Result:** The agent paused with a calendar link. Continuing early returned the same URL with a new pause ID. Answering the earlier pause left the run paused. Submitting the local form and confirming the current tool call completed the original run. A separate run declined successfully. The previous documentation path resolved to this script. No live OpenAI call, browser UI or external calendar was used.

## 28 December 2026 · [Calendar link checks](_calendar_link.py)

**PASS** Replayed all five [calendar clients](README.md) in development and demo Python. With scripted model replies and an in-memory server, early acceptance showed the same link again. Submitting the local form completed the connection. Decline, unexpected links, skipped calls and missing tools were covered. No browser, network connection or external calendar was used.

### link_run.py

**Status:** PASS

**Description:** Agent (`gpt-5.6-luna`) connects a calendar through the local `link_server.py` with `protocol_mode="auto"` and `pause_on_elicitation=True`. The `connect_calendar` tool asks the user to open a sign-in page the server serves on `127.0.0.1:8765` (URL elicitation); the run pauses with a `url_action` requirement and the console asks for an explicit Continue or Decline. Driven by a script acting as the user, with real HTTP requests to the page. Run on 2026-12-10.

**Result:** The run paused with "Sign in to your calendar to let the agent read your events." and a link carrying a sign-in token. `continue` before signing in: the server checked, found the sign-in unfinished, and the run paused again on the same link with "The sign-in is not finished yet." Opening the link showed the Connect page; submitting it answered "Calendar connected."; `continue` then completed the run: "Your calendar is connected." `decline` called `reject()`, the server received decline, and the agent reported the connection was not made. Re-run 2026-12-10 after rebasing on main (PR4 merged), without `protocol_mode`. The page answers 404 to a token it did not issue (GET and POST), to a token carrying `"><script>`, and to a real token on another path; nothing is reflected. An answer of `maybe` is refused and asked again. Re-run 2026-12-14 from `url_mode/`, after Continue became `confirm()`: `continue` before signing in paused again on the same link with "The sign-in is not finished yet."; after pressing Connect on the page ("Calendar connected."), `continue` completed the run with "Your calendar is connected."; `decline` ended it with "Your calendar wasn't connected."

---

### team_link_handler.py

**Status:** PASS

**Description:** A team (`gpt-5.6-luna`) delegates to a Calendar Agent member whose `connect_calendar` tool, on the local `link_server.py`, asks the user to sign in on a page (URL elicitation). `elicitation_handler` shows the link and asks for Continue or Decline; the run never pauses. Driven by a script acting as the user, with real HTTP requests to the page. Run on 2026-12-15.

**Result:** `continue` before signing in: the server found the sign-in unfinished and the handler was asked again with "The sign-in is not finished yet." After pressing Connect on the page ("Calendar connected."), `continue` completed the team's run: "Your calendar is connected successfully." `decline`: the server received decline and the team reported the calendar was not connected.

---

### team_link_run.py

**Status:** PASS

**Description:** A team (`gpt-5.6-luna`) delegates to a Calendar Agent member whose `connect_calendar` tool on `link_server.py`, with `pause_on_elicitation=True`, asks the user to sign in on a page. The link pauses the team's run, stamped with the member; `confirm()` or `reject()` and the team's `acontinue_run` route the reply back. Driven by a script acting as the user, with real HTTP requests to the page. Run on 2026-12-15.

**Result:** `continue` before signing in: the team paused again on the same link with "The sign-in is not finished yet." After pressing Connect on the page, `continue` completed the run: "Your calendar is connected successfully." `decline`: the team reported the calendar was not connected.

---

### workflow_link_handler.py

**Status:** PASS

**Description:** A workflow whose step's Calendar Agent (`gpt-5.6-luna`) calls `connect_calendar` on `link_server.py`; `elicitation_handler` shows the link and asks for Continue or Decline. Driven by a script acting as the user, with real HTTP requests to the page. Run on 2026-12-15.

**Result:** `continue` before signing in: asked again with "The sign-in is not finished yet." After pressing Connect, `continue` completed: "Your calendar is connected." `decline`: "Your calendar wasn't connected." The workflow never paused.

---

### workflow_link_run.py

**Status:** PASS

**Description:** A workflow whose step's Calendar Agent calls `connect_calendar` with `pause_on_elicitation=True`: the link pauses the workflow with a step requirement; `confirm()` or `reject()` and the workflow's `acontinue_run` route the reply back. Driven by a script acting as the user, with real HTTP requests to the page. Run on 2026-12-15.

**Result:** "Step 'Connect' asks:" the sign-in link. `continue` before signing in paused the workflow again on the same link; after pressing Connect, `continue` completed: "Your calendar is connected." `decline`: "Calendar connection was canceled."

---

## Terminal links, 25 December 2026

The development and demo environments used FastMCP 4.2.11 and 4.1.0 respectively. Both exercised the local server code in memory with synthetic model and terminal input. Imports and missing-key exits opened no sessions. All clients closed after success, missing tools, skipped calls and invalid tool arguments. The last three cases stopped before printing a model answer. No subprocess, live service or provider calls ran.

The replay called the local page’s GET and POST handlers directly with a synthetic token. No browser or HTTP connection opened. Both ports 8765 and 9876 were checked in the generated links and server parameters. Unexpected links were declined without displaying them. Only `continue` and `decline` resolved the terminal prompt. The pause clients retained their run and session IDs in temporary SQLite databases.

### link_run.py

**Status:** PASS (offline)

**Description:** `python cookbook/91_tools/mcp/url_elicitation/link_run.py` · Confirmed or rejected an agent’s pending calendar link.

**Result:** Early confirmation paused the same run again. Simulated submission allowed completion. Rejection returned the server’s decline.

---

### team_link_handler.py

**Status:** PASS (offline)

**Description:** `python cookbook/91_tools/mcp/url_elicitation/team_link_handler.py` · Handled a team member’s link while the team stayed active.

**Result:** The server asked again after early acceptance. The team relayed completion and decline without a paused run.

---

### team_link_run.py

**Status:** PASS (offline)

**Description:** `python cookbook/91_tools/mcp/url_elicitation/team_link_run.py` · Continued a paused team through the Calendar Agent.

**Result:** The requirement identified the correct member. Early confirmation paused again. Confirmation after simulated submission and rejection both reached the member.

---

### workflow_link_handler.py

**Status:** PASS (offline)

**Description:** `python cookbook/91_tools/mcp/url_elicitation/workflow_link_handler.py` · Answered the Connect step’s link through a callback.

**Result:** The workflow completed without pausing for both acceptance and decline. Early acceptance prompted again for the same token.

---

### workflow_link_run.py

**Status:** PASS (offline)

**Description:** `python cookbook/91_tools/mcp/url_elicitation/workflow_link_run.py` · Resolved the workflow’s Connect step requirement and continued the same run.

**Result:** Early confirmation produced another step requirement. A simulated page submission completed the workflow. Rejection returned the server’s decline.

---
