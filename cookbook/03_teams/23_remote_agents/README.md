# Use a remote member in a team

[Run the hybrid team](01_basic_remote_member.py) in two terminals. The local leader delegates to Explorer over HTTP, then passes the result to a local Summarizer. Explorer has a list of four fictional file names. It cannot read your repository or execute commands.

Use an activated environment in both terminals and set `OPENAI_API_KEY` privately in each. Model requests in both processes can incur charges. This example starts a local AgentOS without configuring authentication. Use a trusted computer and an available loopback port 7777. Keep the server private.

## Start Explorer

From the repository root, install the dependencies and start the server.

```bash
uv pip install -e "libs/agno[os]" openai
python cookbook/03_teams/23_remote_agents/01_basic_remote_member.py --serve
```

## Run the local team

Wait for the server to start. In the second terminal, run the same script without the flag.

```bash
python cookbook/03_teams/23_remote_agents/01_basic_remote_member.py
```

The client loads `explorer` from `http://127.0.0.1:7777` before the leader runs. It uses `team.arun()` because delegation to a `RemoteAgent` is asynchronous. The script streams the final answer and prints the member responses. Check for both Explorer and Summarizer. The model chooses which members to call.

The three sample Python files should support the conclusion that Python is the main language. Try changing `list_sample_files()`, restart the server and compare the result. Stop the server with Ctrl+C.

This example uses the AgentOS protocol. The [remote client examples](../../05_agent_os/20_remote/) include separate AgentOS and A2A setups.
