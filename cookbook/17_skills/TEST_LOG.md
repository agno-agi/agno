# Skills test log

### sample_skills/code-review/scripts/check_style.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/17_skills/sample_skills/code-review/scripts/check_style.py`. Pass `'orderTotal = 15'` as an argument or supply it on standard input.

**Result:** Both interpreters reported one naming issue on line 1. Ten checks per interpreter covered clean, malformed, multi-issue and long inputs in both modes. The typed line sort passed mypy.

---

## 2026-12-24 · Offline verification

Run these checks from the repository root with the development environment active.

```bash
python -m pytest -q libs/agno/tests/unit/team/test_team_skills.py
python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/17_skills
```

All seven team tests passed, including both helper executions through the team's registered tools. A separate run used a temporary working directory with network access blocked and scripted OpenAI response streams. Both examples ran the real Agno tool loop. Live model selection of tools and answer quality remain unverified.

### basic_skills.py

**Status:** PASS (offline)

**Description:** Ran the agent with a scripted request for the review instructions, guide and checker.

**Result:** The agent loaded the local skill and reference and ran the checker. The helper reported one naming issue on line 2 of the supplied function.

---

### basic_skills_team.py

**Status:** PASS (offline)

**Description:** Ran the team with scripted requests for the two skills and a delegation to the Implementer.

**Result:** Only the leader had skills. It ran the checker, delegated the task and used the Git workflow helper to produce a draft subject.

---

### sample_skills/code-review/scripts/check_style.py

**Status:** PASS (offline)

**Description:** Checked the helper through the skill tool, a command-line argument and standard input.

**Result:** The original script failed with an executable format error. Moving the interpreter line to the top fixed execution. The checker flagged camel case, trailing whitespace and invalid syntax. It accepted a clean example without executing its contents.

---

### sample_skills/git-workflow/scripts/commit_message.py

**Status:** PASS (offline)

**Description:** Exercised generation, validation and type listing through the skill tool. Also checked validation via standard input.

**Result:** Correcting the interpreter line fixed the same execution error. The helper accepted a scoped subject and a breaking change, rejected an unknown type and malformed scope, and warned on a long subject.
