"""Declaring a trigger: when this happens, start a run of that target with this input."""

from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Dict, Optional, Sequence, Tuple, Union

# Called with the event before the run. False skips the event; a string replaces the input.
PrepareFunction = Callable[[Any], Union[None, bool, str, Awaitable[Union[None, bool, str]]]]

DEFAULT_CONTINUE_INPUT = "This is a new event in this conversation. Handle it using what was said and done before."


@dataclass(frozen=True)
class Schedule:
    """A trigger's event when it is a time: a cron expression, read in a timezone."""

    cron: str
    timezone: str = "UTC"


@dataclass(frozen=True)
class Events:
    """Event kinds from one source, with that source's filter. A source builds it: ``github.on("issues.opened")``."""

    source_id: str
    kinds: Tuple[str, ...]
    filters: Dict[str, Any] = field(default_factory=dict)
    # The source object, so AgentOS can check it is one of its interfaces.
    source: Any = field(default=None, repr=False, compare=False)


class Trigger:
    """Start a run of an agent, team or workflow when an event arrives or a schedule is due.

    The run's message is ``input`` followed by the event, marked as information from outside.
    A trigger declared in code has no owner and fires as the system.
    """

    def __init__(
        self,
        name: str,
        on: Union[Events, Schedule],
        input: str,
        agent: Optional[Any] = None,
        team: Optional[Any] = None,
        workflow: Optional[Any] = None,
        continue_on: Optional[Union[str, Sequence[str]]] = None,
        continue_input: Optional[str] = None,
        prepare: Optional[PrepareFunction] = None,
        description: Optional[str] = None,
        ignore_own_events: bool = True,
    ):
        """
        Args:
            name: Unique among the triggers of one AgentOS. The sessions a trigger starts are keyed by it.
            on: What starts the run: events from a source, e.g. ``github.on("issues.opened")``, or a ``Schedule``.
            input: The instruction for the run. The event is added after it.
            agent: The agent to run, as an object or an id. Give exactly one of agent, team and workflow.
            team: The team to run, as an object or an id.
            workflow: The workflow to run, as an object or an id.
            continue_on: Event kinds that only continue a conversation this trigger already started, e.g.
                "issue_comment.created": a reply on an issue the trigger handled becomes a new turn in the
                same session, and a comment on any other issue starts nothing.
            continue_input: The instruction for an event in ``continue_on``, in place of ``input``. Defaults
                to handling the event using the earlier conversation. The target sees that conversation only
                when it has its history on, e.g. ``Agent(add_history_to_context=True)``.
            prepare: Called with the event before the run; may be async, and a plain function runs in a
                thread. Returning False skips the event; returning a string replaces the instruction for
                this event. The source waits for it (GitHub for 10 seconds), so keep it quick.
            description: What the trigger is for.
            ignore_own_events: Skip what the target itself does at the source, such as the comment it posts
                on the issue it was run for. Without this, a trigger that continues on comments answers its
                own. An event is the target's own when it was made while a run for the same issue was going,
                by the account the run posts as. It is not recorded.
        """
        if not isinstance(name, str) or not name.strip():
            raise ValueError("A trigger needs a name")
        if not isinstance(on, (Events, Schedule)):
            raise ValueError(
                f"Trigger '{name}': on= takes events from a source, e.g. github.on(\"issues.opened\"), or a Schedule"
            )
        if not isinstance(input, str) or not input.strip():
            raise ValueError(f"Trigger '{name}' needs an input: the instruction for the run")
        targets = [(kind, value) for kind, value in (("agent", agent), ("team", team), ("workflow", workflow)) if value]
        if len(targets) != 1:
            raise ValueError(f"Trigger '{name}' needs exactly one of agent=, team= and workflow=")
        if isinstance(continue_on, str):
            continue_on = [continue_on]
        if isinstance(on, Schedule) and (continue_on or prepare is not None):
            raise ValueError(f"Trigger '{name}': continue_on and prepare work on events; a schedule has none")
        if isinstance(on, Events) and not on.kinds:
            raise ValueError(f"Trigger '{name}' names no event kind")
        if continue_input is not None and not continue_on:
            raise ValueError(f"Trigger '{name}': continue_input is the instruction for continue_on events; name some")
        if continue_input is not None and not continue_input.strip():
            raise ValueError(f"Trigger '{name}': continue_input is empty")
        if isinstance(on, Events) and on.source is not None:
            on.source.check_kinds(continue_on or ())

        self.name = name.strip()
        self.on = on
        self.input = input
        self.target_type, self.target = targets[0]
        self.continue_on = list(continue_on or [])
        self.continue_input = continue_input or DEFAULT_CONTINUE_INPUT
        self.prepare = prepare
        self.description = description
        self.ignore_own_events = ignore_own_events

    @property
    def is_schedule(self) -> bool:
        return isinstance(self.on, Schedule)

    @property
    def target_id(self) -> str:
        """The id of the agent, team or workflow this trigger runs."""
        if isinstance(self.target, str):
            return self.target
        target_id = getattr(self.target, "id", None)
        if not target_id:
            raise ValueError(f"Trigger '{self.name}': its {self.target_type} has no id; give it one, or name it by id")
        return str(target_id)

    def __repr__(self) -> str:
        return f"Trigger(name={self.name!r}, on={self.on!r}, {self.target_type}={getattr(self.target, 'id', self.target)!r})"
