import re
from dataclasses import dataclass
from difflib import get_close_matches
from typing import Any, Collection, Dict, FrozenSet, List, Optional, Sequence

DEFAULT_EVENTS = ("issues.opened", "issue_comment.created")

# The events about an issue or pull request, with GitHub's actions for each. These are the ones a trigger
# can describe to its run and tie to a conversation.
ITEM_EVENTS: Dict[str, FrozenSet[str]] = {
    "issues": frozenset(
        "assigned closed deleted demilestoned edited field_added field_removed labeled locked milestoned opened pinned "
        "reopened status_changed transferred typed unassigned unlabeled unlocked unpinned untyped".split()
    ),
    "issue_comment": frozenset("created deleted edited pinned unpinned".split()),
    "pull_request": frozenset(
        "assigned auto_merge_disabled auto_merge_enabled closed converted_to_draft demilestoned dequeued edited "
        "enqueued labeled locked milestoned opened ready_for_review reopened review_request_removed review_requested "
        "stacked synchronize unassigned unlabeled unlocked".split()
    ),
    "pull_request_review": frozenset("dismissed edited submitted".split()),
    "pull_request_review_comment": frozenset("created deleted edited".split()),
}

# author_association values that show the sender works on the repository.
TRUSTED_ASSOCIATIONS = frozenset({"OWNER", "MEMBER", "COLLABORATOR"})

# Who may start a run through a trigger: people GitHub shows as working on the repository, or anyone.
ALLOW_MEMBERS = "members"
ALLOW_ANYONE = "anyone"


@dataclass(frozen=True)
class GitHubEvent:
    """One verified webhook delivery, reduced to what handlers act on. The full payload stays available."""

    delivery_id: str
    name: str
    action: Optional[str]
    repository: str
    sender: str
    sender_type: str
    issue: Optional[Dict[str, Any]]
    comment: Optional[Dict[str, Any]]
    payload: Dict[str, Any]
    # Set when a GitHub App sent the delivery: the installation whose token acts on this repository.
    installation_id: Optional[int] = None
    # Set on pull request events, in the shape of ``issue``.
    pull_request: Optional[Dict[str, Any]] = None

    @property
    def kind(self) -> str:
        """The event and action together, e.g. "issues.opened"."""
        return f"{self.name}.{self.action}" if self.action else self.name

    @property
    def number(self) -> Optional[int]:
        """The issue or pull request the event is about."""
        subject = self.issue or self.pull_request
        return subject["number"] if subject else None

    @property
    def key(self) -> Optional[str]:
        """What groups events into one conversation: the issue or pull request, e.g. "owner/name#12"."""
        number = self.number
        return f"{self.repository}#{number}" if number is not None else None


def _issue(value: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(value, dict) or not isinstance(value.get("number"), int):
        return None
    return {
        "number": value["number"],
        "title": value.get("title") or "",
        "body": value.get("body") or "",
        "url": value.get("html_url"),
        "state": value.get("state"),
        "author": (value.get("user") or {}).get("login"),
        # GitHub sends pull request conversations as issues with this key.
        "pull_request": "pull_request" in value,
    }


def _comment(value: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(value, dict) or value.get("id") is None:
        return None
    return {
        "id": value["id"],
        "body": value.get("body") or "",
        "url": value.get("html_url"),
        "author": (value.get("user") or {}).get("login"),
    }


def parse_event(name: str, delivery_id: str, payload: Dict[str, Any]) -> Optional[GitHubEvent]:
    """The event a delivery describes, or None when it names no repository."""
    repository = (payload.get("repository") or {}).get("full_name")
    if not isinstance(repository, str):
        return None
    sender = payload.get("sender") or {}
    action = payload.get("action")
    installation = (payload.get("installation") or {}).get("id")
    return GitHubEvent(
        delivery_id=delivery_id,
        name=name,
        action=action if isinstance(action, str) else None,
        repository=repository.lower(),
        sender=str(sender.get("login") or ""),
        sender_type=str(sender.get("type") or ""),
        issue=_issue(payload.get("issue")),
        comment=_comment(payload.get("comment")),
        payload=payload,
        installation_id=installation if isinstance(installation, int) else None,
        pull_request=_issue(payload.get("pull_request")),
    )


def ignore_reason(
    event: GitHubEvent,
    repositories: Collection[str],
    events: Collection[str],
    handle_bot_events: bool = False,
) -> Optional[str]:
    """Why an event is not handled, or None when it is."""
    if event.repository not in repositories:
        return f"repository {event.repository} is not watched"
    if event.kind not in events:
        return f"{event.kind} is not handled"
    # Bots include this integration's own GitHub App, so what it posts is not handled again.
    if event.sender_type == "Bot" and not handle_bot_events:
        return f"sent by {event.sender}"
    return None


def kind_problem(kind: str) -> Optional[str]:
    """Why an event name looks wrong for a trigger, or None. GitHub adds events, so this is a warning's text."""
    name, _, action = kind.partition(".")
    actions = ITEM_EVENTS.get(name)
    if actions is None:
        close = get_close_matches(kind, [f"{event}.{each}" for event in ITEM_EVENTS for each in ITEM_EVENTS[event]], 1)
        hint = f" Did you mean '{close[0]}'?" if close else ""
        return (
            f"'{kind}' is not an issue or pull request event.{hint} If GitHub sends it, the run is told only the "
            "repository and the sender, unless prepare= builds its input from the payload."
        )
    if action in actions:
        return None
    if not action:
        return f"'{kind}' names no action, so it never fires: write '{name}.{sorted(actions)[0]}' or another action."
    close = get_close_matches(action, sorted(actions), 1)
    hint = f" Did you mean '{name}.{close[0]}'?" if close else ""
    return f"'{action}' is not a known action of GitHub's '{name}' event.{hint}"


# A code block or code span, kept as it is, or an HTML comment, which GitHub does not show. Whichever
# starts first wins. A comment that is never closed hides the rest of the text.
_CODE_OR_COMMENT = re.compile(
    r"(?P<code>^ {0,3}(?P<fence>`{3,}|~{3,}).*?(?:^ {0,3}(?P=fence)|\Z)|(?<![\\`])(?P<tick>`+)(?!`)[^\n]*?(?<!`)(?P=tick)(?!`))"
    r"|<!--.*?(?:-->|\Z)",
    re.DOTALL | re.MULTILINE,
)


def visible_text(text: str) -> str:
    """Text without its HTML comments, which a reader on GitHub never sees. Comments shown in code stay."""
    return _CODE_OR_COMMENT.sub(lambda match: match.group("code") or "", text)


def _login(value: Any) -> str:
    return str(((value or {}).get("user") or {}).get("login") or "")


def sender_association(event: GitHubEvent) -> Optional[str]:
    """What the payload says about the sender's tie to the repository, when it says anything.

    GitHub puts author_association on what the sender wrote: the comment for a comment event, the
    issue or pull request when the sender opened it. For anything else, such as a label added by
    someone other than the author, the payload carries no association for the sender.
    """
    for name in ("comment", "review", "issue", "pull_request"):
        written = event.payload.get(name)
        if isinstance(written, dict) and event.sender and _login(written) == event.sender:
            association = written.get("author_association")
            return association if isinstance(association, str) else None
    return None


def label_names(event: GitHubEvent) -> List[str]:
    """The labels on the event's issue or pull request, lowercased."""
    subject = event.payload.get("issue") or event.payload.get("pull_request") or {}
    labels = subject.get("labels") if isinstance(subject, dict) else None
    return [str(label.get("name") or "").lower() for label in labels or [] if isinstance(label, dict)]


def start_refusal(
    event: GitHubEvent, labels: Optional[Sequence[str]] = None, allow: str = ALLOW_MEMBERS
) -> Optional[str]:
    """Why an event may not start a run for a trigger, or None when it may.

    On a public repository anyone can open an issue or comment, so by default only people GitHub
    shows as working on the repository start a run. A labeled event with a label filter is let
    through on the label when somebody other than the author added it: labeling another person's
    issue takes triage access. A label on the sender's own issue proves nothing, because an issue
    template applies its labels for whoever opens the issue, so the sender is checked as usual.
    """
    wanted = [labels.lower()] if isinstance(labels, str) else [label.lower() for label in labels or []]
    labeled = event.action == "labeled"
    if wanted:
        if labeled:
            added = str((event.payload.get("label") or {}).get("name") or "").lower()
            if added not in wanted:
                return f"the label added, {added or 'none'}, is not one of {wanted}"
        elif not set(wanted) & set(label_names(event)):
            return f"none of the labels {wanted} is on #{event.number}"
    if allow == ALLOW_ANYONE:
        return None
    author = (event.issue or event.pull_request or {}).get("author")
    if labeled and wanted and event.sender and event.sender != author:
        return None
    association = sender_association(event)
    if association in TRUSTED_ASSOCIATIONS:
        return None
    shown = f"author_association {association}" if association else "no association for the sender"
    return (
        f"{event.sender or 'the sender'} is not shown as a member or collaborator of {event.repository} "
        f'({shown}). To let them start a run, pass allow="anyone" to on(), or use the issues.labeled '
        "event with labels=[...] so that a maintainer starts it by adding a label"
    )
