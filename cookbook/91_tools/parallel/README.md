# Parallel tools

Start by comparing output formats. This command previews a task locally without credentials or network access.

```bash
python cookbook/91_tools/parallel/output_schemas.py --format json
```

Try `--format text` to see what changes. For live requests, install `agno` and `parallel-web` and set `PARALLEL_API_KEY`. Search and extraction also need `openai` and `OPENAI_API_KEY`. Provider usage can incur charges. Run from the repository root.

## Search and extraction

```bash
python cookbook/91_tools/parallel/news_search.py
python cookbook/91_tools/parallel/parallel_tools.py
```

## Choose a lesson

| Script | What to expect |
| --- | --- |
| [Search a single source](news_search.py) | Search the Python blog for recent releases. Look for a date and link next to each release. Change `include_domains` to try another publisher. |
| [Read a tutorial with Parallel](parallel_tools.py) | Read one page from the Python tutorial. Look for a list operation taken from the requested page. Try a different tutorial chapter. |
| [Look up a company](company_enrichment.py) | Collect a website and headquarters city as a JSON record. Preview the question and the two required fields for free. `--submit` starts one paid task and waits for its result. Keep the run ID in case retrieval times out. No CRM is updated. |
| [Retrieve a report by ID](market_research.py) | Compare public bike sharing prices in a research report. Preview the question for free. `--submit` starts one paid task. Pass `--result RUN_ID` in another run to read it. A two-minute wait can time out while the provider continues working. Reuse the same ID. |
| [Choose a research output format](output_schemas.py) | Compare four ways to specify a task result. Use `--format json`, `--format text`, `--format description` or `--format auto` for a free preview. `--submit` starts one paid task. Automatic formatting uses the pro processor. Read the returned run ID with `market_research.py --result RUN_ID`. |
| [Preview a daily product monitor](competitor_tracker.py) | Follow new product announcements from a company blog. The default preview is local. Each `--create` starts another paid daily monitor that continues after the process exits. Save the ID, wait for a cycle and use `investment_monitor.py --events MONITOR_ID`. Cancel that exact monitor in your Parallel account when finished. |
| [Check a monitor for changes](investment_monitor.py) | List existing monitors and read recent events from one of them. Run with `--events MONITOR_ID` to show up to five changes. An empty list means the current page has no events. This script never creates or cancels a monitor. |

## Read an existing report

Replace the sample ID with a run ID printed by a task script. This only retrieves a result.

```bash
python cookbook/91_tools/parallel/market_research.py --result RUN_ID
```
