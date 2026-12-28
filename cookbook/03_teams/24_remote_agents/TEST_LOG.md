# Remote team member test log

## 28 December 2026 · Delegate over loopback

**PASS** Checked the remote member and local summarizer, direct responses and an unavailable service in both interpreters. Used loopback traffic and scripted replies.

## 27 December 2026 · Local checks

Temporary data and scripted model responses. No live provider calls.

### basic_remote_member.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/03_teams/24_remote_agents/basic_remote_member.py` from the repository root.

**Result:** A temporary loopback server handled the remote lookup and delegation. Verified the direct answer, provider errors and the message when no server was listening.

---

### basic_remote_member.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Ran `python cookbook/03_teams/24_remote_agents/basic_remote_member.py` in the development and demo environments with an isolated loopback service and simulated OpenAI responses. Importing the script required no credentials and created no files.

**Result:** An actual AgentOS bound to a temporary loopback port served the Explorer configuration and a streamed agent run. The scripted leader delegated to Explorer and then Summarizer. Both member responses reached the leader. A direct reply, unavailable server, failed leader and failed Explorer were checked. The client and server shut down cleanly. Live model behavior and costs remain unverified.

---
