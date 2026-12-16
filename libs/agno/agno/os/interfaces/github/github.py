from dataclasses import asdict
from os import getenv
from typing import Any, Dict, List, Optional, Sequence, Union

from fastapi.routing import APIRouter

from agno.os.interfaces.base import BaseInterface
from agno.os.interfaces.github.events import (
    ALLOW_ANYONE,
    ALLOW_MEMBERS,
    DEFAULT_EVENTS,
    GitHubEvent,
    kind_problem,
    start_refusal,
    visible_text,
)
from agno.os.interfaces.github.router import DeliveryLog, EventHandler, attach_routes
from agno.triggers.source import Delivery, EventField
from agno.triggers.trigger import Events
from agno.utils.log import log_warning


class GitHub(BaseInterface):
    """Receive GitHub webhook deliveries for chosen repositories.

    Without a handler, GitHub is a source for triggers: ``github.on("issues.opened")`` names the
    events a trigger listens for, and every verified delivery for a watched repository is matched
    against the triggers declared on AgentOS. Their runs start in the background, so the delivery is
    answered once they are accepted, not when they finish.

    With a handler, each verified, watched event is handed to it and GitHub runs no agent itself:
    the handler decides what an event becomes, e.g. a Company Task. AgentOS still needs an agent,
    team, workflow, knowledge base or database to start; a handler that records events usually
    brings the database. It must record the event durably before returning, because GitHub does not
    retry a failed delivery on its own. GitHub also gives up on a delivery after 10 seconds, so the
    handler should record and return quickly, and leave slow work to run after it returns. A redelivery
    of one this process already handled doesn't run the handler again; a handler that must never act
    twice on one event across restarts also keys its own records durably.
    """

    type = "github"

    # Verifies GitHub's webhook signature (X-Hub-Signature-256) in its router, so it is excluded
    # from the central auth layer.
    authenticates_own_requests = True

    router: APIRouter

    def __init__(
        self,
        handler: Optional[EventHandler] = None,
        repositories: Optional[Union[str, Sequence[str]]] = None,
        webhook_secret: Optional[str] = None,
        events: Optional[Union[str, Sequence[str]]] = None,
        handle_bot_events: bool = False,
        prefix: str = "/github",
        tags: Optional[List[str]] = None,
    ):
        """
        Args:
            handler: Called with each verified, watched event; may be async. A sync handler runs in the
                threadpool. It may return a JSON-serializable dict, sent back under "result". Leave it
                out to send events to triggers.
            repositories: The repositories to watch, as "owner/name"; one may be given as a string.
            webhook_secret: The secret set on the webhook. Defaults to GITHUB_WEBHOOK_SECRET.
            events: The event and action pairs a handler receives, e.g. "issues.opened"; one may be given
                as a string. Defaults to new issues and comments. Triggers name their own events.
            handle_bot_events: Also handle events sent by bots, e.g. Dependabot. This includes the GitHub
                App's own account, so a handler that posts as the App must recognize its own events.
            prefix: Mount path; the webhook's payload URL is <prefix>/events.
            tags: OpenAPI tags.
        """
        secret = webhook_secret or getenv("GITHUB_WEBHOOK_SECRET")
        if not secret:
            raise ValueError("GitHub requires a webhook secret: pass webhook_secret or set GITHUB_WEBHOOK_SECRET")
        if repositories is None:
            raise ValueError("GitHub requires the repositories to watch, as owner/name")
        if handler is None and events is not None:
            raise ValueError(
                "GitHub events= chooses what a handler receives. Without a handler, each trigger names "
                'its events: Trigger(on=github.on("issues.opened"), ...)'
            )
        # A single string is one item, not a sequence of its characters.
        if isinstance(repositories, str):
            repositories = [repositories]
        if events is None:
            events = DEFAULT_EVENTS if handler is not None else ()
        if isinstance(events, str):
            events = [events]
        watched = {repository.strip().lower() for repository in repositories}
        if not watched or any(repository.count("/") != 1 or "" in repository.split("/") for repository in watched):
            raise ValueError("GitHub repositories must be given as owner/name")
        self.handler = handler
        self.webhook_secret = secret
        self.repositories = watched
        self.events = set(events)
        self.handle_bot_events = handle_bot_events
        self.deliveries = DeliveryLog()
        self.prefix = prefix
        self.tags = tags or ["GitHub"]
        # Set by AgentOS: where deliveries go when there is no handler.
        self.triggers: Optional[Any] = None

    @property
    def id(self) -> str:
        """The source id triggers point at: "github", or "github/<prefix>" for one mounted elsewhere."""
        name = self.prefix.strip("/")
        return "github" if name == "github" else f"github/{name}"

    @property
    def accepts_triggers(self) -> bool:
        """Whether deliveries go to triggers: true when there is no handler."""
        return self.handler is None

    def on(
        self,
        *events: str,
        labels: Optional[Union[str, Sequence[str]]] = None,
        allow: str = ALLOW_MEMBERS,
    ) -> Events:
        """The events a trigger listens for, e.g. ``Trigger(on=github.on("issues.opened"), ...)``.

        Args:
            events: Event and action pairs, e.g. "issues.opened", "issues.labeled", "pull_request.opened".
                A name that is not a known issue or pull request event is taken with a warning.
            labels: Only events about an issue or pull request that has one of these labels. For a
                labeled event, the label just added must be one of them.
            allow: Who may start a run. "members", the default, is people GitHub shows as an owner,
                member or collaborator of the repository: the issue's author for a new issue, the
                commenter for a comment. "anyone" lets every sender through. A labeled event with
                ``labels`` is let through on the label when somebody other than the issue's author
                added it, because labeling another person's issue takes triage access. A label on
                the sender's own issue, such as one an issue template applies, is not a gate: the
                sender is then checked like any other.
        """
        if self.handler is not None:
            raise ValueError("This GitHub interface has a handler; triggers need one without: GitHub(repositories=...)")
        if not events or not all(isinstance(kind, str) and kind for kind in events):
            raise ValueError('on() takes event kinds, e.g. github.on("issues.opened")')
        if allow not in (ALLOW_MEMBERS, ALLOW_ANYONE):
            raise ValueError(f'allow must be "{ALLOW_MEMBERS}" or "{ALLOW_ANYONE}", got {allow!r}')
        self.check_kinds(events)
        if isinstance(labels, str):
            labels = [labels]
        if labels and not all(isinstance(label, str) and label.strip() for label in labels):
            raise ValueError("labels= has an empty label, which no issue carries; leave labels out to take every event")
        filters: Dict[str, Any] = {"allow": allow}
        if labels:
            filters["labels"] = [label.lower() for label in labels]
        return Events(source_id=self.id, kinds=tuple(events), filters=filters, source=self)

    # -- What the trigger runtime asks of a source --

    def check_kinds(self, kinds: Sequence[str]) -> None:
        """Warn about event names GitHub is not known to send, such as "issue.opened"."""
        for kind in kinds:
            problem = kind_problem(kind)
            if problem:
                log_warning(f"GitHub trigger event: {problem}")

    def check(self, event: GitHubEvent, filters: Dict[str, Any]) -> Optional[str]:
        """Why an event does not pass a trigger's filter (its labels, and who may start a run), or None."""
        return start_refusal(event, labels=filters.get("labels"), allow=filters.get("allow") or ALLOW_MEMBERS)

    def describe(self, event: GitHubEvent) -> List[EventField]:
        """The event as a run reads it."""
        subject = event.issue or event.pull_request or {}
        fields = [EventField("repository", event.repository)]
        if subject:
            pull_request = event.pull_request is not None or bool(subject.get("pull_request"))
            fields.append(EventField("pull request" if pull_request else "issue", str(subject["number"])))
            fields.append(EventField("title", subject.get("title") or ""))
            fields.append(EventField("author", subject.get("author") or ""))
            fields.append(EventField("url", subject.get("url") or ""))
        if event.action == "labeled":
            fields.append(EventField("label added", str((event.payload.get("label") or {}).get("name") or "")))
        review = event.payload.get("review")
        if event.comment:
            fields.append(EventField("comment by", event.comment.get("author") or ""))
            fields.append(EventField("comment url", event.comment.get("url") or ""))
            written = event.payload.get("comment") or {}
            if written.get("path"):
                # A comment on a line of a pull request: which file and line, and the code it is about.
                fields.append(EventField("file", str(written["path"])))
                # GitHub empties line once the code has changed; original_line is where it was written.
                line = written.get("line") or written.get("original_line")
                if line:
                    fields.append(EventField("line", str(line)))
                fields.append(EventField("code", str(written.get("diff_hunk") or ""), block=True))
            fields.append(EventField("comment", visible_text(event.comment.get("body") or ""), block=True))
        elif isinstance(review, dict):
            fields.append(EventField("review by", str((review.get("user") or {}).get("login") or "")))
            fields.append(EventField("review state", str(review.get("state") or "")))
            fields.append(EventField("review url", str(review.get("html_url") or "")))
            fields.append(EventField("review", visible_text(str(review.get("body") or "")), block=True))
        elif subject:
            fields.append(EventField("body", visible_text(subject.get("body") or ""), block=True))
        else:
            fields.append(EventField("sender", event.sender))
        return fields

    def run_metadata(self, event: GitHubEvent) -> Dict[str, Any]:
        metadata: Dict[str, Any] = {"repository": event.repository, "delivery_id": event.delivery_id}
        if event.installation_id is not None:
            metadata["installation_id"] = event.installation_id
        return metadata

    def dump(self, event: GitHubEvent) -> Dict[str, Any]:
        return asdict(event)

    def load(self, stored: Dict[str, Any]) -> GitHubEvent:
        return GitHubEvent(**stored)

    async def _deliver(self, event: GitHubEvent) -> Optional[Dict[str, Any]]:
        """Hand a verified, watched event to the triggers declared on AgentOS."""
        if self.triggers is None:
            return None
        return await self.triggers.areceive(
            self,
            Delivery(source_id=self.id, delivery_id=event.delivery_id, kind=event.kind, key=event.key, event=event),
        )

    def get_router(self, use_async: bool = True, **kwargs) -> APIRouter:
        if self.handler is None and self.triggers is None:
            raise ValueError(
                "This GitHub interface has no handler and no trigger listens to it. Pass handler=, or declare "
                'a trigger on AgentOS: Trigger(on=github.on("issues.opened"), ...)'
            )
        self.router = attach_routes(
            router=APIRouter(prefix=self.prefix, tags=self.tags),  # type: ignore
            handler=self.handler if self.handler is not None else self._deliver,
            secret=self.webhook_secret,
            repositories=self.repositories,
            events=self.events,
            handle_bot_events=self.handle_bot_events,
            deliveries=self.deliveries,
        )
        return self.router
