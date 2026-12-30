"""Compact Slack results and links back to the work they describe."""

import json
import re
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from agno.os.interfaces.slack.context import EventContext, SlackContext
from agno.os.interfaces.slack.helpers import slack_delivery_kwargs

_PREVIEW = 700
# Characters the thread context quotes of a message.
_QUOTED = 800
# (?a:...) keeps a name, or a number, apart from the Japanese or Chinese text right beside it
_REPOSITORY = r"(?a:(?![0-9]+/[0-9]+\b)[a-z0-9_-]{1,39}/(?=[\w.-]*[\w-])[\w.-]{1,100})"
# A slash also joins words, branches and paths: a file in a folder is never a repository, and these others are one
# only in brackets or after a word such as "in"
_FILE = r"(?:src|docs|libs?|tests?|scripts)/[\w-]+\.\w{1,4}\b"
_NAMED = (
    rf"(?a:(?:(?:\b(?:in|from|of|for|at)\s+(?:the\s+)?[`*_\[<]*|[(\[][`*_]*)(?!{_FILE})|(?<![\w./@:-])(?<!branch )(?<!branch `)"
    rf"(?!{_FILE}|(?:src|tests?|feat|fix|chore|release|origin)/|[\w.-]+/[0-9]+\b|(?:ci/cd|and/or|read/write|yes/no|n/a|w/o)\b))"
    rf"({_REPOSITORY})(?![\w/]))"
)
_GITHUB_LINK = re.compile(
    rf"(?<![\w/=?&])https://github\.com/{_REPOSITORY}/(?:pull|issues)/[1-9][0-9]*\b", re.I | re.ASCII
)
_REPO_MENTION = re.compile(
    rf"(?P<prefix>\bgithub\.com/|\brepo(?:sitory)?\s+|#(?P<before>\d+)\s+in\s+|(?<![\w./-]))"
    rf"(?P<repo>{_REPOSITORY})"
    rf"(?:(?:/(?:pull|issues)/|(?:\s+(?:PR|pull request|issue)\s+)?#)(?P<after>\d+)\b)?",
    re.I | re.ASCII,
)
# "PR #42", "issue: #42", a table's "PR | #42" or "owner/name#42", with the repository after it or after its list:
# "PR #42 and PR #43 in owner/name" or "PR #42（owner/name）". A bare number can count anything.
_REFERENCE = re.compile(
    rf"(?<![a-z0-9./@:-])(?:({_REPOSITORY})|(PR|pull\s+request|issue)[\s*_|:(]*)#([1-9][0-9]*)(?![a-z0-9])"
    rf"(?:(?=(?:[*)\]]*(?:,|,?\s+(?:and|or|&))\s+(?:(?:PR|pull\s+request|issue)\s+)?[*\[]*#[0-9]+)*"
    rf"[*)\]]*(?:,?\s+(?:is\s+)?\(?(?:from|in|of|on|at|against)\s+|\s+\(?|[^\x00-\x7f]{{1,6}}\s*)(?:the\s+)?(?:repo(?:sitory)?\s+)?"
    rf"[*`\[<]*(?:https://github\.com/)?{_NAMED})|)",
    re.I,
)
# "In owner/name, PR #42" or "owner/name: PR #42"
_REPOSITORY_BEFORE = re.compile(rf"{_NAMED}(?a:\W)*$", re.I)
# "PRs #42, #43 and #44" or "the PR numbers are #42 and #43": the word counts for every number of its list
_LIST = re.compile(
    r"\b(PR|pull\s+request|issue)(?:s|\s+numbers)?(?:\s+are)?([\s*_:]+#[0-9]+(?:[*_]*(?:,|,?\s+(?:and|or|&))\s+[*_]*#[0-9]+)+)",
    re.I,
)
_CODE = re.compile(r"```.*?(?:```|$)|`[^`\n]*`", re.S)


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
    unseen = list({link.lower(): link for link in links if link.lower() not in seen}.values())
    missing = unseen[:5]
    # The name tells where the link goes, also when the text is about another repository
    parts = [
        f"[{'/'.join(link.split('/')[3:5])}#{link.rsplit('/', 1)[1]}]({link})" if markdown else link for link in missing
    ]
    if len(unseen) > len(missing):
        parts.append(f"{len(unseen) - len(missing)} more")
    if related and parts:
        parts.insert(0, "Related")
    return " · ".join(parts)


def _link_repository(link: str) -> str:
    return link.lower().split("github.com/")[1].rsplit("/", 2)[0]


def _references(text: str) -> List[Tuple[str, str, str, Set[str]]]:
    """The kind, number and repository of each reference, and the repositories it may mean."""
    held = {link.rsplit("/", 1)[1] for link in github_links([text])}
    text = _GITHUB_LINK.sub("", _CODE.sub(lambda m: "" if "#" in m[0] else m[0], text))
    text = _LIST.sub(lambda m: m[2].replace("#", f"{m[1]} #"), text)
    found = list(_REFERENCE.finditer(text))
    # A repository beside one number says nothing about another
    beside = {m.start(group) for m in found for group in (1, 4)}
    names = {m[1].rstrip(".").lower() for m in re.finditer(_NAMED, text, re.I) if m.start(1) not in beside}
    references = []
    for m in found:
        before = _REPOSITORY_BEFORE.search(text[max(0, m.start() - 200) : m.start()].rpartition("\n")[2])
        named = m[1] or m[4] or (before[1] if before else "")
        named = named.rstrip(".").lower()
        # Without one beside it, every repository of the text counts, unless the text has the number's own link
        references.append(((m[2] or "").lower(), m[3], named, {named} if named else set() if m[3] in held else names))
    return references


def _records(result: str) -> List[str]:
    """A tool result as one text for each Task or message it lists."""
    try:
        data = json.loads(result)
    except (ValueError, RecursionError):
        return [result]
    rows = data.get("data") if isinstance(data, dict) else data
    return [
        json.dumps(r, ensure_ascii=False).replace("\\n", "\n") for r in (rows if isinstance(rows, list) else [data])
    ]


def reply_links(event: EventContext, reply: str, *, read: Iterable[Any], streaming: bool) -> str:
    """Reuse links from the current turn, its tools and Super's earlier posts for explicit issue and PR references."""
    # Hundreds of numbers would hold up the server
    references = _references(reply) if (reply + event.text).count("#") <= 200 else []
    if not references:
        return ""
    thread = event.thread_context or []
    messages = [m.get("text") or "" for m in thread if m.get("speaker") == "assistant"]
    # A quote cut inside a link ends with another number's link, so its last word is left out.
    messages = [text if len(text) < _QUOTED else text.rpartition(" ")[0] for text in messages]
    links = github_links([event.text, (event.proactive_thread or {}).get("original post"), *messages, reply])
    results = [result for result in read if isinstance(result, str)]
    # A mention inside a thread comes without the posts that could rule out what a tool read
    if thread or event.thread_ts == event.message_ts:
        links += github_links(results)
    # Anyone in the thread can rule out a stale link. A numbered reference only affects that number.
    repos: Dict[Optional[str], Set[str]] = {}
    for text in (event.text, reply, *(m.get("text", "") for m in thread)):
        for mention in _REPO_MENTION.finditer(text.replace("`", "")):
            number = mention["before"] or mention["after"]
            if number or mention["prefix"]:
                repos.setdefault(number, set()).add(mention["repo"].rstrip(".").lower())
    records = [record for result in results for record in _records(result)]
    for text in (event.text, reply, *(m.get("text", "") for m in thread), *records):
        for _, number, _, possible in _references(text):
            repos.setdefault(number, set()).update(possible)
    # Super left a number without a link or a repository before, so what it means is not known
    for text in messages:
        held = {link.rsplit("/", 1)[1] for link in github_links([text])}
        for _, number, _, possible in _references(text):
            if not possible and number not in held:
                repos.setdefault(number, set()).add("")
    # Only a single matching destination is safe. The number alone is not unique across repositories.
    candidates = {link.lower(): link for link in links}
    matched = []
    for kind, number, named, _ in references:
        fits = [
            link
            for key, link in candidates.items()
            if key.endswith(f"/{number}")
            and named in ("", _link_repository(link))
            and (not kind or (kind == "issue") == ("/issues/" in key))
        ]
        # A repository the reply names with the number decides; without one, no other may be in play
        conflicts = set() if named else repos.get(None, set()) | repos.get(number, set())
        if len(fits) == 1 and not conflicts - {_link_repository(fits[0])}:
            matched += fits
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


def result_text(
    ctx: SlackContext, heading: str, content: Any, full_result: str, *, shorten: bool = True, links: Iterable[str] = ()
) -> str:
    """Use Slack's native Markdown parser for the agent's headings, lists, links and code."""
    parts = [f"**{heading}**" if ctx.markdown else heading]
    text = content.strip() if isinstance(content, str) else ""
    preview = _preview(text) if shorten else text
    if text:
        parts.append(preview)
    # The links the preview cut and those of the Task share one line
    held = github_links([text])
    found = missing_github_links("\n\n".join(parts), [*held, *links], ctx.markdown, related=not set(links) <= set(held))
    if found:
        parts.append(found)
    if preview != text:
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
