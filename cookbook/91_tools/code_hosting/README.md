# Code hosting

Read pull requests and issues or preview a GitHub star. Run the examples from the repository root.

## Preview an action

Run locally with `agno` installed. The default command previews the action even if your keys are already set. Each optional flag can incur provider charges. Check the destination before opting in. If delivery is uncertain, check the provider’s dashboard before trying again.

```bash
python cookbook/91_tools/code_hosting/composio_tools.py
```

### [Composio](composio_tools.py)

The preview names the GitHub repository. For a real star, install `openai` and a compatible `composio-agno` release that exports the legacy `Action` and `ComposioToolSet` APIs. Set `OPENAI_API_KEY` and connect the intended GitHub account to Composio. Append `--star` only if you want to star `agno-agi/agno` with that account. The hook rejects a different owner or repository. Review the tool result and check the star on GitHub.

## Read issues and pull requests

Pick one row and run its script from the repository root. Each example gives the model one read tool. Use a test account with access only to data you can share. A tool filter limits operations. The provider credentials determine which records the tool can access.

Install `agno openai` and set `OPENAI_API_KEY`. Add the packages and environment variables in the table. Live runs send prompts and results to the model provider and can incur charges. Keep credentials in your environment and out of prompts.

| Example | Additional packages | Environment | What to try |
| --- | --- | --- | --- |
| [GitHub](github_tools.py) | `PyGithub` | `GITHUB_ACCESS_TOKEN` | Ask for five open pull requests from `agno-agi/agno`. Override with `--repo owner/repo`. For Enterprise, set `GITHUB_BASE_URL` to the trusted API URL ending in `/api/v3`. |
| [GitLab](gitlab_tools.py) | `python-gitlab httpx` | `GITLAB_ACCESS_TOKEN` | Read one page of merge requests, including descriptions. Try `--async` or `--project group/project`. Set `GITLAB_BASE_URL` for a trusted self-managed instance. |

Run from the repository root.

```bash
python cookbook/91_tools/code_hosting/github_tools.py --repo agno-agi/agno
python cookbook/91_tools/code_hosting/gitlab_tools.py --async
```

## Read from a test account

Use test accounts with read permissions. Provider calls can incur charges. For the agent examples, install `openai` and set `OPENAI_API_KEY` as well. Those examples send the tool results to the model, which can include workspace or repository data.

| Example | Mode | Additional package | Settings | What to try |
| --- | --- | --- | --- | --- |
| [Review open pull requests](bitbucket_tools.py) | Agent | `requests` | `BITBUCKET_USERNAME`, `BITBUCKET_TOKEN`, `BITBUCKET_WORKSPACE`, `BITBUCKET_REPO_SLUG` | Use an Atlassian account email, a scoped API token, a workspace name and a repository slug. Try a second repository you can read. |
