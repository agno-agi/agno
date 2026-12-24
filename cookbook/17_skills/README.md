# Skills

A cart has two $15 items on one order line. Why does the checkout return $15? Give an agent a local code review skill to investigate, then let a team propose the fix.

## Run the examples

From the repository root, run `./scripts/demo_setup.sh` if you need a demo environment. Set `OPENAI_API_KEY` before running the two examples below. Both make paid model calls. They can run the bundled Python helpers locally, so review any new scripts before adding them to your skills folder.

```bash
.venvs/demo/bin/python cookbook/17_skills/basic_skills.py
.venvs/demo/bin/python cookbook/17_skills/basic_skills_team.py
```

- [Agent](basic_skills.py) reviews the calculation and uses the style checker. Look for two distinct findings. The function skips the quantity and the variable `orderTotal` should use snake case.
- [Team](basic_skills_team.py) gives the skills to the leader. The leader reviews the code, delegates a fix and a test to the Implementer, then drafts a commit message. The helper only returns text. It never changes your Git repository.

Change `orderTotal` to `order_total` throughout the snippet and run the agent again. The naming issue should disappear while the calculation still needs a fix.

## How the skills load

`LocalSkills` reads [sample_skills](sample_skills/) relative to each script. Each skill has a `SKILL.md` with a name, description and instructions. Agno lists available skills in the system prompt. The agent or leader can then load the instructions, read a reference and run a helper when needed.

| Instructions | Reference | Helper |
| --- | --- | --- |
| [Code review](sample_skills/code-review/SKILL.md) | [Python review guide](sample_skills/code-review/references/style-guide.md) | [Check Python style](sample_skills/code-review/scripts/check_style.py) |
| [Git workflow](sample_skills/git-workflow/SKILL.md) | [Commit types](sample_skills/git-workflow/references/commit-types.md) | [Draft or check a commit message](sample_skills/git-workflow/scripts/commit_message.py) |

## Try the helpers offline

These commands need only Python 3. The first reports a naming issue on line 1. The second prints a draft subject, and the third checks it.

```bash
python3 cookbook/17_skills/sample_skills/code-review/scripts/check_style.py 'orderTotal = 15'
python3 cookbook/17_skills/sample_skills/git-workflow/scripts/commit_message.py generate fix 'count all units in a cart' cart
python3 cookbook/17_skills/sample_skills/git-workflow/scripts/commit_message.py validate 'fix(cart): count all units in a cart'
```
