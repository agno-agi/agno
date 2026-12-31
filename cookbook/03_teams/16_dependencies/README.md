# Team dependencies

Choose where the data goes. You can fill a placeholder in the leader’s instructions, share a value with a member or let a tool read data privately. Use the tool example when the team needs only the calculated result.

Run from the Agno repository root in an activated environment with `OPENAI_API_KEY` set. Each script below can make multiple paid model requests. Use sample data.

```bash
uv pip install -e libs/agno openai
```

[dependencies_in_context.py](dependencies_in_context.py) · Fill two placeholders in team instructions with a profile and an agenda. Look for Mina and a 9:45 am start. Change the agenda and check the reminder. The two placeholders select the values the leader receives.

```bash
python cookbook/03_teams/16_dependencies/dependencies_in_context.py
```

[dependencies_to_members.py](dependencies_to_members.py) · The workshop coach teaches first graders by default. The second run overrides the audience with engineering students. The workshop stays the same. Change the audience override to another class.

```bash
python cookbook/03_teams/16_dependencies/dependencies_to_members.py
```

[dependencies_in_tools.py](dependencies_in_tools.py) · Read sprint metrics inside a team tool and share only the result. The sample completed 15 of 20 items. Check that the reviewer gets 75%. Try zero planned items to see the missing-data path.

```bash
python cookbook/03_teams/16_dependencies/dependencies_in_tools.py
```
