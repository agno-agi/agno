"""Compact Slack results and links back to the work they describe."""

import re
from typing import Any, Dict, Iterable, List, Optional, Set

from agno.os.interfaces.slack.context import EventContext, SlackContext
from agno.os.interfaces.slack.helpers import slack_delivery_kwargs

_PREVIEW = 700
_REPOSITORY = r"[a-z0-9-]{1,39}/(?=[\w.-]*[\w-])[\w.-]{1,100}"
_GITHUB_LINK = re.compile(
    rf"(?<![\w/=?&])https://github\.com/{_REPOSITORY}/(?:pull|issues)/[1-9][0-9]*\b", re.I | re.ASCII
)
_REPO_MENTION = re.compile(
    rf"(?P<prefix>\bgithub\.com/|\brepo(?:sitory)?\s+|#(?P<before>\d+)\s+in\s+|(?<![\w./-]))"
    rf"(?P<repo>{_REPOSITORY})"
    rf"(?:(?:/(?:pull|issues)/|(?:\s+(?:PR|pull request|issue)\s+)?#)(?P<after>\d+)\b)?",
    re.I | re.ASCII,
)
_REFERENCE = re.compile(r"\b(PR|pull request|issue)\s+#([1-9][0-9]*)\b", re.I)


def github_links(texts: Iterable[Any]) -> List[str]:
    """Keep canonical issue and pull request URLs in order, without query strings or fragments."""
    return list(dict.fromkeys(m[0] for text in texts if isinstance(text, str) for m in _GITHUB_LINK.finditer(text)))


def task_github_links(task: Dict[str, Any], content: Any = None) -> List[str]:
    """Keep only URLs present in the Task or its result."""
    evidence = (e.get("link") for e in task.get("evidence") or [])
    return github_links([content, task.get("title"), task.get("brief"), *evidence])


def missing_github_links(visible: str, links: Iterable[str], markdown: bool, *, related: bool = False) -> str:
    """Keep links visible even when the model summary or compact preview omitted them."""
    seen = {link.lower() for link in github_links([visible])}
    parts = []
    for link in links:
        if link.lower() in seen:
            continue
        seen.add(link.lower())
        _, path, number = link.rsplit("/", 2)
        label = "PR" if path.lower() == "pull" else "Issue"
        parts.append(f"[{label} #{number}]({link})" if markdown else link)
        if len(parts) == 5:
            break
    if related and parts:
        parts.insert(0, "Related")
    return " · ".join(parts)


def reply_links(event: EventContext, reply: str, *, streaming: bool) -> str:
    """Reuse links from the current turn and Super's earlier posts for explicit issue and PR references."""
    references = _REFERENCE.findall(reply)
    if not references:
        return ""
    thread = event.thread_context or []
    messages = [m.get("text") for m in thread if m.get("speaker") == "assistant"]
    links = github_links([event.text, (event.proactive_thread or {}).get("original post"), *messages, reply])
    # Anyone in the thread can rule out a stale link. A numbered reference only affects that number.
    repos: Dict[Optional[str], Set[str]] = {}
    for text in (event.text, reply, *(m.get("text", "") for m in thread)):
        for mention in _REPO_MENTION.finditer(text.replace("`", "")):
            number = mention["before"] or mention["after"]
            if number or mention["prefix"]:
                repos.setdefault(number, set()).add(mention["repo"].rstrip(".").lower())
    # Only a single matching destination is safe. The number alone is not unique across repositories.
    by_number: Dict[str, Dict[str, str]] = {}
    for link in links:
        number = link.rsplit("/", 1)[1]
        by_number.setdefault(number, {})[link.lower()] = link
    matched = []
    for kind, number in references:
        candidates = by_number.get(number, {})
        if len(candidates) != 1:
            continue
        link = next(iter(candidates.values()))
        repo, path, _ = link.lower().removeprefix("https://github.com/").rsplit("/", 2)
        if (repos.get(None, set()) | repos.get(number, set())) - {repo}:
            continue
        if (kind.lower() == "issue") == (path == "issues"):
            matched.append(link)
    footer = missing_github_links(reply, matched, markdown=streaming)
    return "\n\n" + footer if footer else ""


def _preview(content: str) -> str:
    """Prefer a complete opening paragraph, list item or sentence over a hard cut."""
    if len(content) <= _PREVIEW:
        return content
    first = content[:_PREVIEW]
    for boundary in ("\n\n", "\n", ". "):
        end = first.find(boundary, 80) if boundary == "\n\n" else first.rfind(boundary)
        if end >= 80:
            if boundary == ". ":
                end += 1
            first = first[:end].rstrip()
            break
    else:
        first = (first.rpartition(" ")[0] or first).rstrip() + "…"
    # Do not leave a code fence open over the link and footer.
    if first.count("```") % 2:
        first += "\n```"
    return first


def result_text(ctx: SlackContext, heading: str, content: Any, full_result: str, *, shorten: bool = True) -> str:
    """Use Slack's native Markdown parser for the agent's headings, lists, links and code."""
    parts = [f"**{heading}**" if ctx.markdown else heading]
    if isinstance(content, str) and content.strip():
        text = content.strip()
        preview = _preview(text) if shorten else text
        parts.append(preview)
        if preview != text:
            links = missing_github_links(preview, github_links([text]), ctx.markdown)
            if links:
                parts.append(links)
            parts.append(full_result)
    # Slack parses blockquotes before decoding entities and leaves entities literal in code.
    # Escape only Slack mention openers in Markdown. The bot's own reply hint is added later.
    body = "\n\n".join(parts)
    if ctx.markdown:
        body = re.sub(r"<(?=[@!])", "&lt;", body)
    else:
        body = body.replace("<", "&lt;").replace(">", "&gt;")
    return re.sub(r"(?<!@)@+(?=(?:here|channel|everyone)\b)", "", body, flags=re.IGNORECASE)


def result_body(ctx: SlackContext, body: str) -> Dict[str, Any]:
    """Slack accepts up to 12,000 characters in markdown_text."""
    if ctx.markdown and len(body) <= 12000:
        return {"markdown_text": body, "unfurl_links": ctx.unfurl_links, "unfurl_media": ctx.unfurl_media}
    return {"text": body, **slack_delivery_kwargs(ctx.unfurl_links, ctx.unfurl_media, False)}
