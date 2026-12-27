# Coordinate two agents

A planner builds a workshop agenda. A writer uses the agenda to invite new contributors.

These examples call OpenAI. Calls by the leader and members can incur charges. From the repository root, set `OPENAI_API_KEY` and run the example with the [demo environment](../../../scripts/demo_setup.sh).

```bash
.venvs/demo/bin/python cookbook/03_teams/00_quickstart/basic_coordination.py
```

Look for both members’ responses before the team’s invitation. Change the workshop length from 45 minutes to 20 and see how the plan changes.

## Explore team behavior

Replace the filename in the command above to run another script.

| Example | What to try |
| --- | --- |
| [basic_coordination.py](basic_coordination.py) | Have a planner and a writer produce an invitation. |
| [route_to_specialist.py](route_to_specialist.py) | Try the Spanish question, then ask in German. The chosen member receives the original question and answers directly. |
| [delegate_to_all_members.py](delegate_to_all_members.py) | Compare the two sample reports with the final exercise. Change the notes for one club and see if the recommendation changes. |

The clubs answer one at a time. Try [asynchronous broadcast](../01_modes/broadcast/concurrent_member_agents.py) to see two reviewers work concurrently, or [compare team modes](../01_modes/).
