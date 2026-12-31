# Skills

A cart has two $15 items on one order line. Why does the checkout return $15? Give an agent a local code review skill to investigate, then let a team propose the fix.

## Start locally

With `agno` installed, run this from the repository root. It reads the bundled
skills without executing their scripts or calling a model.

```bash
python cookbook/17_skills/00_quickstart/inspect_skills.py
```

Look for `code-review` and `git-workflow`, then read the review instructions.
Change the description in [the review skill](assets/code-review/SKILL.md)
and rerun the example to see what changes.

## Review the cart

| Section | What to try |
| --- | --- |
| [Quickstart](00_quickstart/) | Inspect the available skills, then have an agent trace the calculation and check the variable names. |
| [Teams](01_teams/) | Give the leader both skills and delegate the fix and regression test to an implementer. |

The agent and team examples send sample code to OpenAI and can incur charges.
They can also execute the bundled Python helpers locally. Review scripts before
adding a skill to the folder.

## How the skills load

`LocalSkills` reads [assets](assets/) relative to each script. Each skill has a `SKILL.md` with a name, description and instructions. Agno lists available skills in the system prompt. The agent or leader can then load the instructions, read a reference and run a helper when needed.

| Instructions | Reference | Helper |
| --- | --- | --- |
| [Code review](assets/code-review/SKILL.md) | [Python review guide](assets/code-review/references/style-guide.md) | [Check Python style](assets/code-review/scripts/check_style.py) |
| [Git workflow](assets/git-workflow/SKILL.md) | [Commit types](assets/git-workflow/references/commit-types.md) | [Draft or check a commit message](assets/git-workflow/scripts/commit_message.py) |

## Try the helpers offline

These commands need only Python 3. The first reports a naming issue on line 1. The second prints a draft subject, and the third checks it.

```bash
python3 cookbook/17_skills/assets/code-review/scripts/check_style.py 'orderTotal = 15'
python3 cookbook/17_skills/assets/git-workflow/scripts/commit_message.py generate fix 'count all units in a cart' cart
python3 cookbook/17_skills/assets/git-workflow/scripts/commit_message.py validate 'fix(cart): count all units in a cart'
```
