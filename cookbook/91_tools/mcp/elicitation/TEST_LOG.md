# Test Log

### agent.py

**Status:** PASS

**Description:** Agent (`gpt-5.6-luna`) books a table through the local `server.py`, whose `book_table` tool elicits party size and time over stdio with the default `protocol_mode="legacy"`. Run in a pseudo-terminal with answers typed after a pause, as a person would.

**Result:** Accept: `4` and `7pm` returned "Your table at Luigi's is booked for 4 people at 7:00 PM." Invalid input: `four` printed "Please enter a whole number." and asked again. Decline: an empty answer returned `ElicitResult(action="decline")` and the agent asked the user for the details. The prompts stay visible while the agent waits. Also checked the same handler over streamable HTTP against a local FastMCP server: accept and decline both work on `legacy` and `auto`.

---

### pause_run.py

**Status:** PASS

**Description:** Agent (`gpt-5.6-luna`) plans a trip through the local `pause_server.py` with `protocol_mode="auto"` and `pause_on_elicitation=True`. The `plan_trip` tool asks two questions in turn through `InputRequiredResult`; each pauses the run, and `acontinue_run` sends the answer back.

**Result:** The run paused on "Which city do you fly from?", continued with `Porto`, paused again on "How many nights do you stay?", continued with `4`, and finished: "Your Lisbon trip is planned for 4 nights, flying from Porto." The string `4` from the console reached the server as the integer its form asks for. Decline (2026-12-10): typing `decline` at either question called `reject()`; the server received `decline` and the tool returned "Trip to Lisbon not planned: the user declined to answer.", and the agent asked for the details in chat.

---

### pause_agentos.py

**Status:** PASS

**Description:** AgentOS serves the trip agent (`gpt-5.6-luna`) with `MCPTools(protocol_mode="auto", pause_on_elicitation=True)` on `pause_server.py`. Driven through the REST endpoints the AgentOS UI uses: `POST /agents/trip-agent/runs`, then `POST /agents/trip-agent/runs/{run_id}/continue` with the paused tools and their filled `user_input_schema`. Run on 2026-12-08.

**Result:** The run paused with a `city` (str) field, "Planning a trip to Lisbon. Which city do you fly from?"; continued with `Porto`, it paused again with a `nights` (int) field; continued with `4`, it completed with a 4-night Lisbon plan departing from Porto. No errors in the server log. The form itself was not checked in the UI. Re-run 2026-12-10 without `protocol_mode` (implied by `pause_on_elicitation`): paused on the city, continued with `Porto`, paused on nights, and a continue with `confirmed: false` declined it; the tool returned "Trip to Lisbon not planned: the user declined to answer." No response carried `resume_state`.

---

### url_mode/link_run.py

**Status:** PASS

**Description:** Agent (`gpt-5.6-luna`) connects a calendar through the local `url_mode/link_server.py` with `protocol_mode="auto"` and `pause_on_elicitation=True`. The `connect_calendar` tool asks the user to open a sign-in page the server serves on `127.0.0.1:8765` (URL elicitation); the run pauses with a `url_action` requirement and the console asks for an explicit Continue or Decline. Driven by a script acting as the user, with real HTTP requests to the page. Run on 2026-12-10.

**Result:** The run paused with "Sign in to your calendar to let the agent read your events." and a link carrying a sign-in token. `continue` before signing in: the server checked, found the sign-in unfinished, and the run paused again on the same link with "The sign-in is not finished yet." Opening the link showed the Connect page; submitting it answered "Calendar connected."; `continue` then completed the run: "Your calendar is connected." `decline` called `reject()`, the server received decline, and the agent reported the connection was not made. Re-run 2026-12-10 after rebasing on main (PR4 merged), without `protocol_mode`. The page answers 404 to a token it did not issue (GET and POST), to a token carrying `"><script>`, and to a real token on another path; nothing is reflected. An answer of `maybe` is refused and asked again.

---
