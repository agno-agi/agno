"""Terminal views over recorded results. No runner, knowledge or model access."""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING, Any, Mapping, Sequence, Union

from rich import box
from rich.console import Console
from rich.markup import escape
from rich.table import Table
from rich.text import Text

if TYPE_CHECKING:
    from agno.eval.comparison import SuiteComparison
    from agno.eval.repeat import RepeatedResult
    from agno.eval.search import SearchCase
    from agno.eval.suite import Case


def _number(value: Any, unit: str = "") -> str:
    if value is None:
        return "—"
    if unit == "USD":
        return ("-" if value < 0 else "") + f"${abs(value):.5f}"
    if unit == "ms":
        return f"{value:,.1f} ms" if abs(value) >= 0.05 else "0.0 ms"
    return f"{value:.3g}"


def _table(*columns: str) -> Table:
    table = Table(box=box.SIMPLE_HEAD, header_style="bold cyan", padding=(0, 1))
    for i, label in enumerate(columns):
        table.add_column(label, justify="right" if i else "left")
    return table


def _catalog(
    console: Console, suites: Mapping[str, Sequence[Union[Case, SearchCase]]], defaults: Sequence[str]
) -> None:
    from agno.eval.search import SearchCase

    table = _table("Suite", "Type", "Cases", "Default")
    table.columns[1].justify = "left"
    table.columns[3].justify = "center"
    for name, cases in suites.items():
        kinds = {"Search" if isinstance(c, SearchCase) else "Team" if c.team is not None else "Agent" for c in cases}
        table.add_row(
            Text(name, style="bold"),
            " / ".join(sorted(kinds)),
            str(len(cases)),
            Text("✓", style="green") if name in defaults else "",
        )
    console.print("Evaluations", style="bold")
    console.print(table)


def _case_list(console: Console, title: str, cases: Sequence[Union[Case, SearchCase]], *, default_timeout: int) -> None:
    from agno.eval.search import SearchCase
    from agno.eval.suite import _component_id, _input_text

    table = Table(box=box.SIMPLE_HEAD, header_style="bold cyan", padding=(0, 1))
    named = any(c.name for c in cases)
    tagged = any(c.tags for c in cases)
    if named:
        table.add_column("Name", style="bold", max_width=max(12, console.width // 4))
    table.add_column("Question", overflow="fold")
    if tagged:
        table.add_column("Tags", style="cyan", max_width=max(10, console.width // 5))
    runs_component = not any(isinstance(c, SearchCase) for c in cases)
    if runs_component:
        table.add_column("Component")
        table.add_column("Timeout")
    for case in cases:
        question = case.query if isinstance(case, SearchCase) else _input_text(case)
        row = [Text(case.name or "—")] if named else []
        row.append(Text(" ".join(question.split()) or "—"))
        if tagged:
            row.append(Text(", ".join(case.tags)))
        if not isinstance(case, SearchCase):
            timeout = case.timeout_seconds if case.timeout_seconds is not None else default_timeout
            row += [Text(_component_id(case)), Text(str(timeout))]
        table.add_row(*row)
    console.print(Text(f"{title}  ·  {len(cases)} {'case' if len(cases) == 1 else 'cases'}", style="bold"))
    console.print(table)


def _measurements(console: Console, report: Any) -> None:
    if not report.measurements or (report.total == 1 and not any(m.threshold is not None for m in report.measurements)):
        return
    table = _table("Measurement", "Value", "Observed", "Limit", "Gate")
    for metric in report.measurements:
        name = metric.name
        params = metric.parameters
        if "k" in params:
            name += f"@{params['k']}"
        if "percentile" in params:
            name += f" p{params['percentile']:g}"
        limit = (
            "—"
            if metric.threshold is None
            else ("≥ " if metric.direction == "min" else "≤ ") + _number(metric.threshold, metric.unit)
        )
        table.add_row(
            escape(name),
            _number(metric.value, metric.unit),
            f"{metric.count}/{metric.total}",
            limit,
            {None: "—", True: "[green]PASS", False: "[red]FAIL"}[metric.passed],
        )
    console.print(table)


def _detail(console: Console, row: Any, *, verbose: bool) -> None:
    def line(label: str, text: str) -> None:
        # Preserve indentation on multiline answers, including Markdown snippets.
        for index, part in enumerate(Text(text).wrap(console, max(1, console.width - 18))):
            heading = "" if index else label
            console.print(f"  [cyan]{heading:15}[/cyan] {escape(part.plain)}", highlight=False)

    console.rule(escape(row.name), align="left")
    line("Question", row.question or "—")
    r = row.retrieval
    if r:
        rank = r.get("first_rank")
        state = r.get("state")
        if state != "observed":
            line("Retrieval", r.get("error") or state)
        else:
            line(
                "Retrieval",
                f"#{rank}  {r['ranked'][rank - 1]}"
                if rank
                else "No expected hit"
                if r.get("sources")
                else f"{len(r['ranked'])} pages",
            )
            for page in r.get("pages", []):
                if page["path"] in r["sources"]:
                    line(
                        "Evidence",
                        f"{page['path']}  {page['revision']}  {page['coverage']}"
                        + (" · expansion unavailable" if page["unavailable"] else ""),
                    )
            if r.get("truncated") or r.get("partial"):
                line("Search", f"Partial or truncated · {r['omitted_count']} omitted")
            if r.get("expected_terms"):
                missing = r.get("missing_terms")
                if missing is None:
                    line("Context", "Unknown")
                else:
                    line("In context", ", ".join(t for t in r["expected_terms"] if t not in missing) or "None")
                    if missing:
                        line("Missing", ", ".join(missing))
                for term, tool in r.get("recovered_by", {}).items():
                    line("Recovered", f"{term} via {tool}")
    if verbose and row.response is not None:
        from agno.utils.pprint import pprint_run_response

        pprint_run_response(row.response, markdown=True)
        line("Session", row.session_id)
    else:
        line("Answer", row.output or "—")
    checks = row.scorer_results
    line("Checks", f"{sum(c.status == 'PASS' for c in checks)}/{len(checks)} passed")
    for check in checks:
        console.print(
            f"                  {escape(check.name)} {check.status}  {escape(check.reason or '')}", highlight=False
        )
        revisions = (check.detail or {}).get("revisions")
        if revisions and isinstance(revisions, dict):
            line("Citations", ", ".join(f"{p} ({v})" for p, v in revisions.items()))
    t, u = row.timing, row.usage
    if t:
        for label, key in (
            ("Retrieval time", "retrieval_ms"),
            ("First request", "first_request_ms"),
            ("Provider TTFT", "provider_ttft_ms"),
            ("First text", "first_text_ms"),
            ("Last text", "last_text_ms"),
            ("Completion", "completion_ms"),
        ):
            if key in t or key == "provider_ttft_ms":
                line(label, _number(t.get(key), "ms"))
        if not t["complete"]:
            line("Stream", "INCOMPLETE")
        line(
            "Work",
            f"Model requests {t['model_requests']} · Tool calls {_number(u.get('tool_calls'))}  "
            + ", ".join(row.tools_called),
        )
    if u:
        line(
            "Reader cost",
            _number(u.get("reader_cost"), "USD")
            + ("  ·  follow-ups " + _number(u.get("followup_cost"), "USD") if "followup_cost" in u else ""),
        )
        line(
            "Evaluation",
            "Judge " + _number(u.get("judge_cost"), "USD") + "  ·  total " + _number(u.get("total_cost"), "USD"),
        )
        coverage = u.get("cost_coverage", {}).get("total", {})
        if coverage.get("unpriced_calls"):
            known = coverage.get("priced_calls", 0)
            line(
                "Priced calls",
                f"{known}/{known + coverage['unpriced_calls']} · subtotal " + _number(coverage.get("cost"), "USD"),
            )


def _call_coverage(cost: Mapping[str, Any]) -> str:
    if not cost.get("unpriced_calls"):
        return ""
    priced = cost["priced_calls"]
    coverage = f" · {priced}/{priced + cost['unpriced_calls']} calls priced"
    if cost.get("call_subtotal") is not None and cost["call_subtotal"] != cost.get("subtotal"):
        coverage += " · call subtotal " + _number(cost["call_subtotal"], "USD")
    return coverage


def _repeated(console: Console, report: RepeatedResult, verbose: bool) -> None:
    s = report.aggregate
    search = "corpus_revisions" in s
    label = "hits" if search else "passed"
    console.rule(escape(f"{s['suite_id']}   {report.status}" + ("   sampled" if s["sampled"] else "")), align="left")
    count = s["total_cases"]
    console.print(
        f"{count} {'case' if count == 1 else 'cases'} × {report.configuration['repeat']} runs · "
        f"{s['passed']}/{s['executions']} {label} ({s['pass_rate']:.1%})"
    )
    if len(report.runs) <= 10:
        by_run = [
            f"{sum(c['outcomes'][i] == 'PASS' for c in s['cases'])}/{count} {status}"
            for i, status in enumerate(s["run_statuses"])
        ]
        console.print("Runs   " + " · ".join(by_run))
    totals = Counter(c["classification"] for c in s["cases"])
    console.print(
        f"{totals['always_passed']} always {'hit' if search else 'passed'} · "
        f"{totals['always_failed']} always {'missed' if search else 'failed'} · "
        f"{totals['inconsistent']} inconsistent · {totals['incomplete']} incomplete"
    )
    console.print(
        f"{s['failed']} {'misses' if search else 'failed'} · {s['errors']} case errors · {s['skipped']} skipped"
        + (f" · {s['incomplete_streams']} incomplete streams" if s["incomplete_streams"] else "")
    )
    for error in s["run_errors"]:
        console.print(f"Run {error['run']} error · {error['reason']}", markup=False, style="red")
    if s["corpus_changed"]:
        console.print("Corpus changed between runs. Ranking metrics omitted.", style="red")
    table = _table("Case", "Hits" if search else "Passed", "Result", "Checks / reasons")
    table.columns[-1].justify = "left"
    varying = set(s["varying_rankings"])
    for case in s["cases"]:
        outcomes = case["outcomes"]
        if not verbose and count > 10 and case["name"] not in varying and case["classification"] == "always_passed":
            continue
        state = case["classification"].replace("_", " ")
        if search:
            state = state.replace("passed", "hit").replace("failed", "missed")
        if case["name"] in varying:
            state += " · ranking changed"
        reasons = list(dict.fromkeys(r["reason"] for r in case["reasons"]))
        checks = [
            f"{name} {counts.get('PASS', 0)}/{sum(counts.values())}"
            for name, counts in case["scorers"].items()
            if verbose or not reasons or counts.get("FAIL") or counts.get("ERROR")
        ]
        detail = ", ".join(checks + reasons)
        table.add_row(
            Text(case["name"]),
            f"{outcomes.count('PASS')}/{len(outcomes)}",
            state,
            Text(detail if verbose or len(detail) <= 100 else detail[:99] + "…"),
        )
    if table.row_count:
        console.print(table)
    if table.row_count < count:
        console.print(f"{count - table.row_count} stable passes hidden. Use --verbose for every case.", style="dim")
    for key, values in s["latency"].items():
        console.print(
            f"{key.removesuffix('_ms').replace('_', ' ')}   p50 {values['p50']:,.1f} ms   p95 {values['p95']:,.1f} ms   ({values['count']}/{report.total})"
        )
    if not search:
        tools = ", ".join(f"{name} × {n}" for name, n in s["tools"].items())
        console.print(f"Tool calls {s['tool_calls']}" + (f" · {tools}" if tools else ""), markup=False)
        tokens = s["tokens"]
        console.print(
            f"Tokens {tokens['total_tokens']:,} · {tokens['input_tokens']:,} in · {tokens['output_tokens']:,} out · {s['token_coverage']}/{report.total} reported"
            if tokens
            else "Tokens unknown"
        )
        for key, cost in s["spend"].items():
            console.print(
                f"{key.replace('_', ' ').capitalize()}  {_number(cost['subtotal'], 'USD')} observed · "
                f"{_number(cost['average'], 'USD')} average · {cost['count']}/{cost['total']} priced"
                + _call_coverage(cost)
            )
    if report.measurements:
        console.print("Pooled measurements · thresholds apply to each full run", style="dim")
        _measurements(console, report)
    for m in s["metric_failures"]:
        metric = m["name"]
        if "k" in m["parameters"]:
            metric += f"@{m['parameters']['k']}"
        if "percentile" in m["parameters"]:
            metric += f" p{m['parameters']['percentile']:g}"
        console.print(
            f"Run {m['run']} failed {metric} · {_number(m['value'], m['unit'])} (limit {_number(m['threshold'], m['unit'])})",
            markup=False,
            style="red",
        )
    if verbose:
        for i, run in enumerate(report.runs, 1):
            console.print(f"Run {i}", style="bold")
            _report(console, run, verbose=True)


def _report(console: Console, report: Any, *, verbose: bool = False) -> None:
    from agno.eval.repeat import RepeatedResult
    from agno.eval.search import SearchEvalResult

    if isinstance(report, RepeatedResult):
        _repeated(console, report, verbose)
        return
    if isinstance(report, SearchEvalResult):
        console.rule(
            escape(f"{report.id}   {report.status}   {report.total} searches   {report.error_count} errors"),
            align="left",
        )
        if report.error:
            console.print(f"  {report.error}", style="red", markup=False)
        for result in report.results:
            if verbose or report.total == 1 or result.error:
                rank = result.first_rank
                text = f"#{rank} {result.ranked[rank - 1]}" if rank else "miss"
                console.print(f"  {result.query}  ·  {result.error or text}  ·  {result.latency_ms:g} ms", markup=False)
    else:
        label = (report.manifest or {}).get("suite_id", "Eval Summary")
        console.rule(escape(f"{label}   {report.status}   {report.passed}/{report.total} passed"), align="left")
        if verbose or report.total == 1:
            for row in report.results:
                _detail(console, row, verbose=verbose)
        else:
            ranked = any(row.retrieval.get("sources") for row in report.results)
            terms = any(row.retrieval.get("missing_terms") is not None for row in report.results)
            priced = any(row.usage.get("reader_cost") is not None for row in report.results)
            columns = {"Rank": ranked, "Missing": terms, "Reader": priced}
            labels = ("Case", "Answer", "Rank", "Missing", "Tools", "First text", "Complete", "Reader")
            table = _table(*(label for label in labels if columns.get(label, True)))
            for row in report.results:
                t, r = row.timing, row.retrieval
                state = "SKIPPED" if row.skipped else "ERROR" if row.error else "PASS" if row.passed else "FAIL"
                rank_label = (
                    str(r["first_rank"])
                    if r.get("first_rank")
                    else "miss"
                    if r.get("state") == "observed" and r.get("sources")
                    else "—"
                )
                cells = (
                    escape(row.name),
                    "[green]PASS" if state == "PASS" else f"[red]{state}",
                    rank_label,
                    str(len(r["missing_terms"])) if r.get("missing_terms") is not None else "—",
                    _number(row.usage.get("tool_calls")),
                    _number(t.get("first_text_ms"), "ms"),
                    _number(t.get("completion_ms"), "ms"),
                    _number(row.usage.get("reader_cost"), "USD"),
                )
                table.add_row(*(cell for label, cell in zip(labels, cells) if columns.get(label, True)))
            console.print(table)
        if report.total > 1:
            costs = []
            for key, item in report.spend.items():
                label = key.removesuffix("_cost").capitalize()
                coverage = f" ({item['count']}/{item['total']} priced)" if item["count"] < item["total"] else ""
                coverage += _call_coverage(item)
                if item["count"] < item["total"]:
                    label += " subtotal"
                costs.append(label + " " + _number(item["subtotal"], "USD") + coverage)
            console.print("  " + "   ·   ".join(costs))
        if report.failed:
            console.print(f"{report.failed} failed", style="red")
        if report.incomplete and report.total > 1:
            console.print(f"{report.incomplete} incomplete streams", style="yellow")
        for row in report.results:
            if row.error or not row.passed:
                reason = row.error or next(
                    (c.reason for c in row.scorer_results if c.status == "FAIL" and c.reason), "failed check"
                )
                console.print(f"{row.name}  {reason}", style="red", markup=False)
    _measurements(console, report)


def _comparison(console: Console, report: SuiteComparison, verbose: bool = False) -> None:
    s = report.summary
    console.rule(escape(f"{report.suite_id}   Comparison" + ("   sampled" if s.sampled else "")), align="left")
    if "pass_rate" in s.paired:
        console.print("Pass counts require all repetitions. Rates use comparable cases.")
        console.print("Improved and regressed describe observed rates. Small samples can vary.", style="dim")
    console.print(
        f"  {s.comparable} comparable   ·   {s.passed_both} passed both   ·   {s.baseline_passed} → {s.candidate_passed} passes"
    )
    console.print("  " + "   ·   ".join(f"{v} {k}" for k, v in s.counts.items()))
    if s.comparable < sum(s.counts.values()):
        console.print(f"  Excluded {sum(s.counts.values()) - s.comparable} from paired measurements", style="yellow")
    timed = int(s.paired.get("first_text_ms", {}).get("count", 0))
    if timed < s.passed_both and any(
        c.candidate and c.candidate.timing.get("model_requests") is not None for c in report.cases
    ):
        console.print(f"  Complete stream pairs {timed}/{s.passed_both} passing pairs", style="yellow")
    table = _table("Paired measurements", "Baseline", "Candidate", "Paired Δ", "Pairs")
    for k, m in s.paired.items():
        unit = "ms" if k.endswith("_ms") else "USD" if k.endswith("_cost") else ""
        name = k.removesuffix("_ms").replace("_", " ").capitalize()
        table.add_row(
            name + (" p50" if unit == "ms" else ""),
            *[_number(m[key], unit) for key in ("baseline", "candidate", "delta")],
            str(int(m["count"])),
        )
    if s.paired:
        console.print(table)
        if any(key.endswith("_ms") for key in s.paired):
            console.print("  Timing deltas summarize paired changes for cases that passed both runs.", style="dim")
    for row in report.cases:
        if verbose or row.outcome != "unchanged":
            outcome = "same verdict" if row.outcome == "unchanged" else row.outcome
            console.print(
                f"  {outcome.upper():12} {row.name}",
                markup=False,
                style="red" if row.outcome == "regressed" else "cyan",
            )
            if row.outcome == "skipped":
                reasons = [
                    item.exclusion_reason for item in (row.baseline, row.candidate) if item and item.exclusion_reason
                ]
                for reason in dict.fromkeys(reasons):
                    console.print(f"    {reason}", markup=False)
            if row.baseline and row.candidate and "pass_rate" in row.deltas:
                console.print(f"    {row.baseline.pass_rate:.1%} → {row.candidate.pass_rate:.1%}")
            if verbose or row.outcome == "regressed":
                for side, item in (("Before", row.baseline), ("After", row.candidate)):
                    if item:
                        console.print(f"    {side}   {item.output or '—'}  {item.reason or ''}", markup=False)
