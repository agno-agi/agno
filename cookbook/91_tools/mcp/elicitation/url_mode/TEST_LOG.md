# Test Log

### link_run.py

**Status:** PASS

**Description:** Agent (`gpt-5.6-luna`) connects a calendar through the local `link_server.py` with `protocol_mode="auto"` and `pause_on_elicitation=True`. The `connect_calendar` tool asks the user to open a sign-in page the server serves on `127.0.0.1:8765` (URL elicitation); the run pauses with a `url_action` requirement and the console asks for an explicit Continue or Decline. Driven by a script acting as the user, with real HTTP requests to the page. Run on 2026-12-10.

**Result:** The run paused with "Sign in to your calendar to let the agent read your events." and a link carrying a sign-in token. `continue` before signing in: the server checked, found the sign-in unfinished, and the run paused again on the same link with "The sign-in is not finished yet." Opening the link showed the Connect page; submitting it answered "Calendar connected."; `continue` then completed the run: "Your calendar is connected." `decline` called `reject()`, the server received decline, and the agent reported the connection was not made. Re-run 2026-12-10 after rebasing on main (PR4 merged), without `protocol_mode`. The page answers 404 to a token it did not issue (GET and POST), to a token carrying `"><script>`, and to a real token on another path; nothing is reflected. An answer of `maybe` is refused and asked again. Re-run 2026-12-14 from `url_mode/`, after Continue became `confirm()`: `continue` before signing in paused again on the same link with "The sign-in is not finished yet."; after pressing Connect on the page ("Calendar connected."), `continue` completed the run with "Your calendar is connected."; `decline` ended it with "Your calendar wasn't connected."

---
