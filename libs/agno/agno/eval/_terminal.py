"""Terminal views over recorded results. No runner, knowledge or model access."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Mapping, Sequence, Union

from rich import box
from rich.console import Console
from rich.markup import escape
from rich.table import Table
from rich.text import Text

if TYPE_CHECKING:
    from agno.eval.comparison import SuiteComparison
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


def _case_list(console: Console, title: str, cases: Sequence[Union[Case, SearchCase]]) -> None:
    from agno.eval.search import SearchCase
    from agno.eval.suite import _input_text

    table = Table(box=box.SIMPLE_HEAD, header_style="bold cyan", padding=(0, 1))
    named = any(c.name for c in cases)
    tagged = any(c.tags for c in cases)
    if named:
        table.add_column("Name", style="bold", max_width=max(12, console.width // 4))
    table.add_column("Question", overflow="fold")
    if tagged:
        table.add_column("Tags", style="cyan", max_width=max(10, console.width // 5))
    for case in cases:
        question = case.query if isinstance(case, SearchCase) else _input_text(case)
        row = [Text(case.name or "—")] if named else []
        row.append(Text(" ".join(question.split()) or "—"))
        if tagged:
            row.append(Text(", ".join(case.tags)))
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
        if check.detail and check.detail.get("revisions"):
            line("Citations", ", ".join(f"{p} ({v})" for p, v in check.detail["revisions"].items()))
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


def _report(console: Console, report: Any, *, verbose: bool = False) -> None:
    from agno.eval.search import SearchEvalResult

    if isinstance(report, SearchEvalResult):
        console.rule(
            escape(f"{report.id}   {report.status}   {report.total} searches   {report.error_count} errors"),
            align="left",
        )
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
            table = _table("Case", "Answer", "Rank", "Missing", "Tools", "First text", "Complete", "Reader")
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
                table.add_row(
                    escape(row.name),
                    "[green]PASS" if state == "PASS" else f"[red]{state}",
                    rank_label,
                    str(len(r["missing_terms"])) if r.get("missing_terms") is not None else "—",
                    _number(row.usage.get("tool_calls")),
                    _number(t.get("first_text_ms"), "ms"),
                    _number(t.get("completion_ms"), "ms"),
                    _number(row.usage.get("reader_cost"), "USD"),
                )
            console.print(table)
        if report.total > 1:
            costs = []
            for key, item in report.spend.items():
                label = key.removesuffix("_cost").capitalize()
                coverage = f" ({item['count']}/{item['total']} priced)" if item["count"] < item["total"] else ""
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
    console.rule(escape(f"{report.suite_id}   Comparison" + ("   SAMPLE" if s.sampled else "")), align="left")
    console.print(
        f"  {s.comparable} comparable   ·   {s.passed_both} passed both   ·   {s.baseline_passed} → {s.candidate_passed} passes"
    )
    console.print("  " + "   ·   ".join(f"{v} {k}" for k, v in s.counts.items()))
    if s.comparable < sum(s.counts.values()):
        console.print(f"  Excluded {sum(s.counts.values()) - s.comparable} from paired measurements", style="yellow")
    if s.changed_settings:
        for setting in s.changed_settings:
            label = setting.removesuffix("_fingerprint").replace("_", " ")
            setting_values = {
                (str((c.baseline.target or {}).get(setting)), str((c.candidate.target or {}).get(setting)))
                for c in report.cases
                if c.baseline and c.candidate and setting in c.changes
            }
            detail = ""
            if len(setting_values) == 1 and not setting.endswith("_fingerprint"):
                old_value, new_value = setting_values.pop()
                detail = f"  {old_value} → {new_value}"
            console.print(f"  Changed  {label}{detail}", markup=False)
    timed = int(s.paired.get("first_text_ms", {}).get("count", 0))
    if timed < s.passed_both and any(
        c.candidate and c.candidate.timing.get("model_requests") is not None for c in report.cases
    ):
        console.print(f"  Complete stream pairs {timed}/{s.passed_both} passing pairs", style="yellow")
    table = _table("Paired measurements", "Baseline", "Candidate", "Paired Δ", "Pairs")
    for k, m in s.paired.items():
        if not verbose and k in ("first_request_ms", "last_text_ms"):
            continue
        unit = "ms" if k.endswith("_ms") else "USD" if k.endswith("_cost") else ""
        name = k.removesuffix("_ms").replace("_", " ").capitalize()
        for suffix in ("", "_p95") if unit == "ms" else ("",):
            label = name + (" p95" if suffix else " p50" if unit == "ms" else "")
            table.add_row(
                label,
                *[_number(m[key + suffix], unit) for key in ("baseline", "candidate", "delta")],
                str(int(m["count"])),
            )
    if s.paired:
        console.print(table)
        if any(key.endswith("_ms") for key in s.paired):
            console.print("  Timing deltas summarize paired changes for cases that passed both runs.", style="dim")
    for row in report.cases:
        changes = [k for k in row.changes if k not in s.changed_settings]
        if verbose or row.outcome != "unchanged" or changes:
            descriptions = []
            for key in changes:
                if row.baseline and row.candidate and key == "missing_terms":
                    before = row.baseline.retrieval.get(key)
                    after = row.candidate.retrieval.get(key)
                    if before is not None and after is not None:
                        descriptions.append(f"missing {', '.join(before) or 'none'} → {', '.join(after) or 'none'}")
                        continue
                if row.baseline and row.candidate and key == "recovered_by":
                    old_tools = sorted(set(row.baseline.retrieval.get(key, {}).values()))
                    new_tools = sorted(set(row.candidate.retrieval.get(key, {}).values()))
                    descriptions.append(f"recovery {', '.join(old_tools) or 'none'} → {', '.join(new_tools) or 'none'}")
                    continue
                descriptions.append("page evidence changed" if key == "pages" else key.replace("_", " "))
            outcome = "same verdict" if row.outcome == "unchanged" else row.outcome.replace("_", " ")
            console.print(
                f"  {outcome.upper():12} {row.name}",
                markup=False,
                style="red" if row.outcome == "regressed" else "cyan",
            )
            if descriptions:
                console.print("    " + "  ·  ".join(descriptions), markup=False)
            if verbose or row.outcome == "regressed":
                for side, item in (("Before", row.baseline), ("After", row.candidate)):
                    if item:
                        console.print(f"    {side}   {item.output or '—'}  {item.reason or ''}", markup=False)
