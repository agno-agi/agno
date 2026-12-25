# Remote team member test log

### 01_basic_remote_member.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Ran `python cookbook/03_teams/23_remote_agents/01_basic_remote_member.py` in the development and demo environments with an isolated loopback service and simulated OpenAI responses. Importing the script required no credentials and created no files.

**Result:** An actual AgentOS bound to a temporary loopback port served the Explorer configuration and a streamed agent run. The scripted leader delegated to Explorer and then Summarizer. Both member responses reached the leader. A direct reply, unavailable server, failed leader and failed Explorer were checked. The client and server shut down cleanly. Live model behavior and costs remain unverified.

---
