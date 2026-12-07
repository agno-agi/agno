# Test Log

### agent.py

**Status:** PASS

**Description:** Agent (`gpt-5.6-luna`) books a table through the local `server.py`, whose `book_table` tool elicits party size and time over stdio with the default `protocol_mode="legacy"`. Run in a pseudo-terminal with answers typed after a pause, as a person would.

**Result:** Accept: `4` and `7pm` returned "Your table at Luigi's is booked for 4 people at 7:00 PM." Invalid input: `four` printed "Please enter a whole number." and asked again. Decline: an empty answer returned `ElicitResult(action="decline")` and the agent asked the user for the details. The prompts stay visible while the agent waits. Also checked the same handler over streamable HTTP against a local FastMCP server: accept and decline both work on `legacy` and `auto`.

---

### pause_run.py

**Status:** PASS

**Description:** Agent (`gpt-5.6-luna`) plans a trip through the local `pause_server.py` with `protocol_mode="auto"` and `pause_on_elicitation=True`. The `plan_trip` tool asks two questions in turn through `InputRequiredResult`; each pauses the run, and `acontinue_run` sends the answer back.

**Result:** The run paused on "Which city do you fly from?", continued with `Porto`, paused again on "How many nights do you stay?", continued with `4`, and finished: "Your Lisbon trip is planned for 4 nights, flying from Porto." The string `4` from the console reached the server as the integer its form asks for.

---
