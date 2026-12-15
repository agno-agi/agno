# Coordinate two agents

A planner builds a workshop agenda. A writer uses the agenda to invite new contributors.

From the repository root, set `OPENAI_API_KEY` and run the example with the [demo environment](../../../scripts/demo_setup.sh).

```bash
.venvs/demo/bin/python cookbook/03_teams/01_quickstart/01_basic_coordination.py
```

Look for both members’ responses before the team’s invitation. Change the workshop length from 45 minutes to 20 and see how the plan changes.

## Files

Other examples may require additional services. Check each file before running it.

- [01_basic_coordination.py](01_basic_coordination.py) - Plan a workshop and write an invitation.
- 02_respond_directly_router_team.py - Demonstrates respond directly router team.
- 03_delegate_to_all_members.py - Demonstrates delegate to all members.
- 04_respond_directly_with_history.py - Demonstrates respond directly with history.
- 05_team_history.py - Demonstrates team history.
- 06_history_of_members.py - Demonstrates history of members.
- 07_share_member_interactions.py - Demonstrates share member interactions.
- 08_concurrent_member_agents.py - Demonstrates concurrent member agents.
- broadcast_mode.py - Demonstrates broadcast mode.
- 09_caching.py - Demonstrates cache team response.
- nested_teams.py - Demonstrates nested teams.
- task_mode.py - Demonstrates task mode.
