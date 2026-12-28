<div align="center" id="top">
  <a href="https://agno.com">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="https://agno-public.s3.us-east-1.amazonaws.com/assets/logo-dark.svg">
      <source media="(prefers-color-scheme: light)" srcset="https://agno-public.s3.us-east-1.amazonaws.com/assets/logo-light.svg">
      <img src="https://agno-public.s3.us-east-1.amazonaws.com/assets/logo-light.svg" alt="Agno">
    </picture>
  </a>
</div>

<p align="center">
  The proactive agent platform<br/>
  <a href="README.ja.md">日本語</a>
</p>

## Introduction

Agno is a proactive agent platform. Give your agents goals like "fix issues reported in #bugs", "keep our docs in sync" or "turn customer questions into help articles". Agno monitors sources like GitHub and Slack, figures out what needs to be done and puts the right agents to work.

Agno can accomplish work using coding agents, custom agents, multi-agent teams and workflows. Your platform runs securely in your cloud, with access controlled using roles and service accounts. You own the code, data, and workflows that make your agents useful to your business.

**Build agents for your company and customers, run them in your cloud, put them to work.**

<img width="3266" height="2584" alt="agentos-home" src="https://github.com/user-attachments/assets/d79d0c02-2b8a-43f1-acb7-989bf5243e61" />

## Get started

Give this prompt to your coding agent to set up your agent platform locally. We'll use the Render template here. See the [setup guide](https://docs.agno.com/agent-platform/setup) for other cloud providers.

```text
Help me set up my agent platform.

Clone https://github.com/agno-agi/agentos-render into a folder called agent-platform, cd in, and run the setup-platform skill (in .agents/skills/).
```

Your coding agent will configure your local environment, start AgentOS and PostgreSQL, and check that Super Agent can answer a message. Add your model credentials to `.env` when prompted.

Connect your platform to [os.agno.com](https://os.agno.com) and [build your first agent](https://docs.agno.com/agent-platform/first-agent).

## Templates for every cloud

The Agno Agent Platform runs in your cloud. Choose the starter template for your cloud: [Docker](https://github.com/agno-agi/agentos-docker) · [Railway](https://github.com/agno-agi/agentos-railway) · [AWS](https://github.com/agno-agi/agentos-aws) · [GCP](https://github.com/agno-agi/agentos-gcp) · [Azure](https://github.com/agno-agi/agentos-azure) · [Fly.io](https://github.com/agno-agi/agentos-fly) · [Render](https://github.com/agno-agi/agentos-render) · [Modal](https://github.com/agno-agi/agentos-modal) · [Helm](https://github.com/agno-agi/agentos-helm)

## What's in your agent platform?

| Component | What you can do |
| --- | --- |
| [Agno SDK](https://docs.agno.com/features/sdk/overview) | Build agents, teams and workflows in Python. Choose your models, connect tools and give agents access to your knowledge base. |
| [AgentOS](https://docs.agno.com/features/runtime) | Run agents in your cloud. Embed them in your product through the [API](https://docs.agno.com/features/api), connect Claude and ChatGPT over [MCP](https://docs.agno.com/features/mcp-server) or talk to them in [Slack](https://docs.agno.com/agent-platform/connect-slack). |
| [Super Agent](https://docs.agno.com/features/super-agent) | Ask Super Agent to build agents and delegate work. Connect Slack to get a message when your team needs to make a decision. |
| [CompanyOS](https://docs.agno.com/features/company-os/overview) | Set goals, choose where agents look for work and track each task from proposal to review. |
| [Control Plane](https://docs.agno.com/features/control-plane) | Inspect conversations and traces, review approvals and manage who can run each agent. |

## Community

Follow [Agno on X](https://x.com/AgnoAgi) for releases and demos, or subscribe to [The Agno Loop](https://www.agno.com/the-agno-loop-newsletter).

See the [contributing guide](CONTRIBUTING.md) to contribute.

## License

Agno is distributed under the [Apache 2.0 license](LICENSE).

## Telemetry

Agno sends a telemetry event per agent so we know which model providers to prioritize. Prompts, messages, and outputs are never sent. Disable by setting `AGNO_TELEMETRY=false`.

<p align="right"><a href="#top">↑ Back to top</a></p>
