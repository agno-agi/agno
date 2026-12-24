# Coordinate two agents

A planner builds a workshop agenda. A writer uses the agenda to invite new contributors.

These examples call OpenAI. Calls by the leader and members can incur charges. The sample forecasts, club notes and account details are local fixtures. From the repository root, set `OPENAI_API_KEY` and run the example with the [demo environment](../../../scripts/demo_setup.sh).

```bash
.venvs/demo/bin/python cookbook/03_teams/01_quickstart/01_basic_coordination.py
```

Look for both members’ responses before the team’s invitation. Change the workshop length from 45 minutes to 20 and see how the plan changes.

## Explore team behavior

Replace the filename in the command above to run another script. The history examples use a fresh in-memory SQLite database. Each run of the caching example gets its own temporary directory.

| Example | What to try |
| --- | --- |
| [01_basic_coordination.py](01_basic_coordination.py) | Have a planner and a writer produce an invitation. |
| [02_respond_directly_router_team.py](02_respond_directly_router_team.py) | Try the Spanish question, then ask in German. The chosen member receives the original question and answers directly. |
| [03_delegate_to_all_members.py](03_delegate_to_all_members.py) | Compare the two sample reports with the final exercise. Change the notes for one club and see if the recommendation changes. |
| [04_respond_directly_with_history.py](04_respond_directly_with_history.py) | The second request refers to Tokyo without naming it. The leader should supply the guide with the city and forecast. Both tools use fictional data. |
| [05_team_history.py](05_team_history.py) | Introduce Mira in German and ask for the name in Spanish. Set `add_team_history_to_members=False` to see what changes. |
| [06_history_of_members.py](06_history_of_members.py) | The German speaker introduces Mira and the Spanish speaker introduces Luis. Ask for each name again. Compare this with the shared history in 05. |
| [07_share_member_interactions.py](07_share_member_interactions.py) | Watch the profile lookup before Billing answers. The support code should travel in the shared interaction. The question itself contains no code. |
| [08_concurrent_member_agents.py](08_concurrent_member_agents.py) | Look for both reviewers starting before either one finishes, followed by a single checklist. Timing and order can vary. |
| [09_caching.py](09_caching.py) | Compare the file counts on the two identical requests. Each role uses a separate temporary folder. Editing the prompt can cause a new request. |
| [broadcast_mode.py](broadcast_mode.py) | Each reviewer gets the original question about undoing a sent message. Compare the three concerns with the team’s final decision. |
| [nested_teams.py](nested_teams.py) | Follow the pilot data from Research to Writing. Watch for the sample size and the unmeasured defect rate in the final brief. |
| [task_mode.py](task_mode.py) | Watch Engineer finish before the QA task is created. Look for a test just outside the 30-second window. This example can make several model calls. |

Start with 04, 05 and 06 to compare history shared with the leader, history shared with all members and history kept by individual members. In 07 the second member reads a previous member’s answer during the same run. Only share data that each member is allowed to see.

The coding clubs use synchronous broadcast, which asks one club at a time. The invitation reviewers in 08 use asynchronous broadcast to work concurrently.
