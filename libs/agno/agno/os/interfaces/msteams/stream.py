import asyncio
import re
import time
from typing import Any, Dict, List, Optional, Tuple

import httpx2
from microsoft_teams.api import Account, ApiClient
from microsoft_teams.api.activities import MessageActivityInput
from microsoft_teams.api.models import ConversationAccount, ConversationReference, Entity, MentionEntity
from microsoft_teams.common.http import MiddlewareContext, MiddlewareNext

from agno.os.interfaces.msteams.formatting import _format_markdown, _render_mentions, _split_message

# The SDK's stream types come through helpers, whose import guard explains a missing or partial install
from agno.os.interfaces.msteams.helpers import (
    _MAX_RETRIES,
    _MAX_RETRY_AFTER_SECONDS,
    _NEVER_SENT,
    _RETRY_STATUSES,
    HttpStream,
    MSTeamsConfig,
    TerminalStreamError,
    _format_exception,
    _quiet_logger,
    _retry_delay,
    _sdk_client,
    _teams_io,
    send_teams_message_async,
)
from agno.utils.log import log_error, log_warning

# Teams accepts one streaming request per second for each stream
_STREAM_INTERVAL_SECONDS = 1.0
# Teams refuses a stream's chunks 10 minutes after its first one, so a new message takes over at 9
_STREAM_ROTATE_SECONDS = 540.0
# Teams takes an informative update of at most 1 KB and 1,000 characters
_INFORMATIVE_CHAR_LIMIT = 1000
_INFORMATIVE_BYTE_LIMIT = 1024

_CONTINUED_PREFIX = "_(continued)_\n"
# The mark as sent above a paragraph line, with the hard break formatting gives it
_CONTINUED_LINE = "_(continued)_  \n"
# A code block cut by a rotation closes in the old message and reopens in the new one
_FENCE_CLOSE = "\n```"
_FENCE_OPEN = "```\n"
# A streamed message waits at most this long in total on throttling before its updates are given up; the SDK's close
# waits 30 s for its queue, and the reply must not take that long to finish
_STREAM_THROTTLE_BUDGET_SECONDS = 10.0
# Teams' 403 text when a stream reaches its 10-minute limit
_STREAM_TIME_LIMIT_ERROR = "exceeded streaming time"


class _StreamStopped(TerminalStreamError):
    """Teams did not take a stream request. Fixed text and no cause, so nothing from the response reaches a log."""

    def __init__(self) -> None:
        super().__init__("Teams stream request failed")


class _StreamGuard:
    """SDK middleware for one streamed message: paces its requests, retries throttling, records what Teams took.

    Every failure other than Teams' 10-minute limit raises `_StreamStopped`, which the SDK does not retry. Until
    Teams confirms the opening request with the message's id, nothing more is sent: the SDK would otherwise stand
    in a placeholder id, or a second request could open a second message.
    """

    def __init__(self) -> None:
        # The SDK sends stream updates from tasks nobody awaits, so asyncio reports the stops this guard raises when
        # those tasks are collected
        _quiet_logger(
            "asyncio", lambda record: record.exc_info is not None and isinstance(record.exc_info[1], _StreamStopped)
        )
        # Set once the opening request has an outcome
        self.opened = asyncio.Event()
        self.stream_id: Optional[str] = None
        # The message text Teams last took
        self.confirmed = ""
        self.failed = False
        # Why the last request failed, as safe diagnostics only: error type, method and status
        self.error = ""
        self.timed_out = False
        # Set once Teams takes the final request, or an edit, so the message is finished
        self.finished = False
        self._started_at: Optional[float] = None
        self._throttled_for = 0.0

    async def send(self, context: MiddlewareContext, next: MiddlewareNext) -> httpx2.Response:
        opener = self.stream_id is None
        if self.failed and opener:
            raise _StreamStopped()
        attempt = 0
        reconnected = False
        while True:
            # Teams takes one request a second per stream, retries included
            if self._started_at is not None:
                wait = self._started_at + _STREAM_INTERVAL_SECONDS - time.monotonic()
                if wait > 0:
                    await asyncio.sleep(wait)
            self._started_at = time.monotonic()
            try:
                response = await next()
            except httpx2.HTTPStatusError as e:
                status = e.response.status_code
                if status == 403 and _STREAM_TIME_LIMIT_ERROR in e.response.text.lower():
                    # The SDK finishes a timed-out message by editing it in place
                    self.timed_out = True
                    raise
                delay = (
                    _retry_delay(e.response, attempt) if status in _RETRY_STATUSES and attempt < _MAX_RETRIES else None
                )
                if delay is not None and self._throttled_for + delay > _STREAM_THROTTLE_BUDGET_SECONDS:
                    delay = None
                if delay is None:
                    self._fail(opener, _format_exception(e))
                    raise _StreamStopped() from None
                self._throttled_for += delay
                await asyncio.sleep(delay)
                attempt += 1
                continue
            except _NEVER_SENT as e:
                # The request never left, so even the opening one can be sent again without opening a second message
                if reconnected:
                    self._fail(opener, _format_exception(e))
                    raise _StreamStopped() from None
                reconnected = True
                continue
            except Exception as e:
                self._fail(opener, _format_exception(e))
                raise _StreamStopped() from None
            break
        body = context.json if isinstance(context.json, dict) else {}
        if opener:
            try:
                data = response.json()
            except (ValueError, RecursionError):
                data = None
            stream_id = data.get("id") if isinstance(data, dict) else None
            if not isinstance(stream_id, str) or not stream_id:
                self._fail(opener, "response without the message id")
                raise _StreamStopped()
            self.stream_id = stream_id
            self.opened.set()
        stream_type = (body.get("channelData") or {}).get("streamType")
        if stream_type != "informative":
            self.confirmed = body.get("text") or ""
        self.finished = self.finished or stream_type == "final" or context.method == "PUT"
        return response

    def _fail(self, opener: bool, error: str) -> None:
        self.failed = True
        self.error = error
        if opener:
            self.opened.set()


_TAG = re.compile(r"<at>[^<]*</at>")


def _settled_length(text: str, names: Dict[str, str]) -> int:
    """How much of `text` can be shown: an `@` that may still become a tagged name waits until the name has ended."""
    longest = max(map(len, names), default=0)
    for at in range(max(0, len(text) - longest - 3), len(text)):
        if text[at] != "@":
            continue
        tail = text[at + 1 :]
        # The two characters after a name decide whether it is the whole name
        if any(name.startswith(tail) or (tail.startswith(name) and len(tail) < len(name) + 2) for name in names):
            return at
    return len(text)


def _tag_spans(text: str) -> List[Tuple[int, int]]:
    return [match.span() for match in _TAG.finditer(text)]


def _fence_open(text: str) -> bool:
    # An odd number of ``` lines leaves a code block open
    return sum(line.startswith("```") for line in text.split("\n")) % 2 == 1


def _source_length(source: str, shown: str) -> int:
    """How much of a message's source text `shown` holds: formatting only adds spaces before line breaks."""
    shown_lines, source_lines = shown.split("\n"), source.split("\n")
    whole = len(shown_lines) - 1
    return sum(len(line) + 1 for line in source_lines[:whole]) + min(len(shown_lines[-1]), len(source_lines[whole]))


class _MSTeamsStream:
    """One reply in Teams, streamed through the SDK's HttpStream across as many messages as Teams' limits need.

    A message opens lazily on the first update and is given new text at most once a second; a guard paces its
    requests to Teams' one a second. Text past one message, and a message about to reach its 10-minute lifetime,
    finish the current message and continue the reply in a new one; a code block cut there closes and reopens.
    Every call takes one lock, so the rotation timer and the run's own updates never interleave. A message Teams
    never confirmed is sent whole as an ordinary reply; one Teams stops taking is finished with all its text, by an
    edit in place when Teams refuses the final request, and only the text Teams never took follows as ordinary
    messages.
    """

    def __init__(
        self,
        service_url: str,
        conversation_id: str,
        config: MSTeamsConfig,
        reply_to_activity_id: Optional[str] = None,
        *,
        bot_identity: dict,
        mention_ids: Optional[Dict[str, str]] = None,
    ) -> None:
        self._service_url = service_url
        self._conversation_id = conversation_id
        self._config = config
        self._reply_to_activity_id = reply_to_activity_id
        self._bot_identity = bot_identity
        # Every request of every message names the bot and replies to the inbound message
        self._ref = ConversationReference(
            bot=Account.model_validate(bot_identity),
            conversation=ConversationAccount(id=conversation_id),
            channel_id="msteams",
            service_url=service_url,
            activity_id=reply_to_activity_id,
        )
        # One connection pool for the whole reply, closed by aclose()
        self._client = _sdk_client(config)
        self._lock = asyncio.Lock()
        self._timer: Optional["asyncio.Task[Any]"] = None
        # The current message's SDK stream and its guard
        self._http: Optional[HttpStream] = None
        self._guard: Optional[_StreamGuard] = None
        # The current message's API client, behind its guard, for editing a message whose final request was refused
        self._api: Optional[ApiClient] = None
        self._sent_at = 0.0
        # People the reply may tag, by name: Teams shows a tag only as `<at>Name</at>` text plus a mention entity,
        # which it renders on a streamed message's final
        self._mention_ids = dict(mention_ids or {})
        self._tagging = bool(self._mention_ids)
        # The model's text so far, how much of it the reply text holds, and whether a tool ran since it last grew
        self._raw = ""
        self._raw_done = 0
        self._after_tool = False
        # The message activity emitted last: the SDK finishes the message with its entities
        self._last_emit: Optional[MessageActivityInput] = None
        # The whole reply so far, with tags; how much of it earlier messages hold; and what this message starts with
        self._text = ""
        self._done = 0
        self._prefix = ""
        # The text the current message was given, its whole lines and how much of the line after them
        self._shown = ""
        self._lines = 0
        self._partial = 0
        # Set once Teams stops taking updates: the rest of the reply goes at the end
        self._fallback = False
        # The status a message shows before the reply's first words
        self._status = ""
        self._closed = False

    @property
    def opened(self) -> bool:
        return self._guard is not None and self._guard.stream_id is not None

    @property
    def closed(self) -> bool:
        return self._closed

    async def inform(self, text: str) -> None:
        """Show a short status, e.g. a tool being run, until the reply's first words arrive."""
        async with self._lock:
            self._after_tool = True
            self._check()
            if self._closed or self._fallback or self._text or not self._due():
                return
            self._status = text[:_INFORMATIVE_CHAR_LIMIT].encode()[:_INFORMATIVE_BYTE_LIMIT].decode(errors="ignore")
            with _teams_io():
                self._stream().update(self._status, text_format="plain")
            self._sent_at = time.monotonic()

    async def append(self, markdown_text: str) -> None:
        async with self._lock:
            if self._closed:
                return
            if self._after_tool and self._raw[-1:].strip() and markdown_text[:1].strip():
                # Text written after a tool starts a new paragraph, not the end of the sentence before it
                markdown_text = "\n\n" + markdown_text
            self._after_tool = False
            self._raw += markdown_text
            self._take(final=False)
            if self._due():
                await self._flush()

    async def flush(self) -> None:
        """Show the text so far now; a tool about to run sends no new text."""
        async with self._lock:
            if not self._closed:
                await self._flush()

    async def stop(self, markdown_text: Optional[str] = None, notice: Optional[str] = None) -> None:
        """End the reply with its full text, then a notice, e.g. an approval or error message. Safe to call twice."""
        async with self._lock:
            if self._closed:
                return
            self._closed = True
            self._cancel_timer()
            self._check()
            # The final text extends what was streamed; otherwise the text generated so far stands
            if markdown_text is not None and markdown_text.startswith(self._raw):
                self._raw = markdown_text
            self._take(final=True)
            self._drop_empty_reopen()
            self._skip_leading_space()
            own = self._text[self._done :]
            source = self._message_text() if own.strip() else ""
            if self._http is None:
                await self._send(source)
                await self._send(notice)
                return
            if not await self._confirmed():
                # A short reply stops before its first update's outcome is known, so its failure is logged here
                if not self._fallback:
                    self._fall_back()
                # Teams may or may not show the first update, so the whole message follows as an ordinary reply
                await self._send(source)
                await self._send(notice)
                return
            if source:
                grown, _, _ = self._grow(source, final=True)
                final = self._fit(self._shown + grown, source)
                more = source[_source_length(source, final) :]
            else:
                # A message that only showed a status ends with the notice; the status is never the answer
                final = self._shown or notice or ""
                notice = None if final == notice else notice
                more = ""
            fenced = bool(more.strip()) and _fence_open(final)
            if await self._finish(final + _FENCE_CLOSE if fenced else final):
                rest = (_CONTINUED_PREFIX + _FENCE_OPEN if fenced else _CONTINUED_PREFIX) + more if more.strip() else ""
            else:
                # The rest of the message after what Teams took continues below it
                taken = _source_length(source, self._guard.confirmed) if self._guard else 0
                rest = source[taken:] if taken else source
                rest = _CONTINUED_PREFIX + rest if taken and rest.strip() else rest
            await self._send(rest)
            await self._send(notice)

    async def aclose(self) -> None:
        """Release the timer and connections of a reply, including one that ends without a stop."""
        self._closed = True
        self._cancel_timer()
        await self._client.http.aclose()

    async def _send(self, text: Optional[str]) -> None:
        """Send text as ordinary messages; a code block cut between two of them closes and reopens."""
        if not text or not text.strip():
            return
        # Formatted, and each part measured with its continued mark, before it is cut: hard breaks lengthen the text,
        # and a part cut again when sent would go out unmarked
        text = _format_markdown(text, reasoning=False)
        prefix = ""
        while text.strip():
            measured = prefix + text
            part = _split_message(measured, protected=_tag_spans(measured))[0]
            if part != measured and len(part) <= len(prefix):
                # A line too long for the room left is cut at the size limit, not before it
                part = measured[: len(_split_message(measured.replace("\n", " "))[0])]
            text = measured[len(part) :]
            reopen = bool(text.strip()) and _fence_open(part)
            for name in self._mention_ids:
                # Back to the form the message sender tags, with its mention entity
                part = part.replace(f"<at>{name}</at>", f"@{name}")
            await send_teams_message_async(
                self._service_url,
                self._conversation_id,
                part + _FENCE_CLOSE if reopen else part,
                self._config,
                reply_to_activity_id=self._reply_to_activity_id,
                bot_identity=self._bot_identity,
                mention_ids=self._mention_ids or None,
            )
            # Every part after the first is marked as a continuation, reopening a cut code block
            prefix = _CONTINUED_PREFIX + _FENCE_OPEN if reopen else _CONTINUED_LINE

    def _take(self, final: bool) -> None:
        """Move the model's settled text into the reply text, with the names of people it tags as Teams tags.

        Streamed text can never be rewritten, so a name still being written waits, and a tag that a later word would
        undo (such as a closing backtick that turns it into code) stops tagging for the rest of the reply.
        """
        settled = len(self._raw) if final else _settled_length(self._raw, self._mention_ids)
        if settled <= self._raw_done:
            return
        if self._tagging and "@" in self._raw[self._raw_done : settled]:
            tagged = _render_mentions(self._raw[:settled], self._mention_ids)[0]
            if tagged.startswith(self._text):
                self._text, self._raw_done = tagged, settled
                return
            self._tagging = False
        self._text += self._raw[self._raw_done : settled]
        self._raw_done = settled

    def _entities(self, text: str) -> Optional[List[Entity]]:
        tagged = sorted(
            (text.find(f"<at>{name}</at>"), name) for name in self._mention_ids if f"<at>{name}</at>" in text
        )
        return [
            MentionEntity.model_validate(
                {
                    "type": "mention",
                    "text": f"<at>{name}</at>",
                    "mentioned": {"id": self._mention_ids[name], "name": name},
                }
            )
            for _, name in tagged
        ] or None

    def _due(self) -> bool:
        return time.monotonic() - self._sent_at >= _STREAM_INTERVAL_SECONDS

    def _message_text(self) -> str:
        return self._prefix + self._text[self._done :]

    def _stream(self) -> HttpStream:
        """The current message's SDK stream, opened on first use."""
        if self._http is None:
            self._guard = _StreamGuard()
            client = self._client.clone(share_http=True)
            client.use(self._guard)
            self._api = ApiClient(self._service_url, client)
            self._http = HttpStream(self._api, self._ref)
            self._timer = asyncio.create_task(self._expire_after(_STREAM_ROTATE_SECONDS))
        return self._http

    def _check(self) -> None:
        # The SDK sends from background tasks, so failures are read from the guard, not from exceptions
        if self._guard is not None and self._guard.failed and not self._fallback:
            self._fall_back()

    def _fall_back(self) -> None:
        self._fallback = True
        reason = (self._guard.error if self._guard is not None else "") or "no reply"
        log_warning(
            f"MSTeams: streaming update failed, sending the rest of the reply at the end: {reason}", exc_info=False
        )

    def _grow(self, source: str, final: bool) -> Tuple[str, int, int]:
        """Text to add to what the current message shows, for its whole text `source`, and the new position.

        A line's break is decided once, when the line ends, so the text Teams shows only ever grows.
        """
        lines = source.split("\n")
        ended = len(lines) - 1
        formatted = lines
        if final or ended > self._lines:
            # The line still being written stands in as a paragraph line ("x") until it ends
            head = source if final else "\n".join(lines[:ended]) + "\nx"
            formatted = _format_markdown(head, reasoning=False, headings=False).split("\n")
        parts = []
        partial = self._partial
        for index in range(self._lines, ended):
            parts.append(formatted[index][partial:] + "\n")
            partial = 0
        # A trailing carriage return waits for its line break, which hard-break spaces go before
        last = formatted[ended] if final else lines[ended].removesuffix("\r")
        parts.append(last[partial:])
        return "".join(parts), ended, len(last)

    def _fit(self, text: str, source: str) -> str:
        """The start of `text`, the current message's text for `source`, that fits one message and keeps what it shows."""
        tags = _tag_spans(text)
        first = (_split_message(text, protected=tags) or [""])[0]
        if first != text and _source_length(source, first) <= len(self._prefix):
            # A line (or a tag) too long for the room left is cut at the size limit, not before it, which would leave a
            # continuation holding only its prefix
            first = text[: len(_split_message(text.replace("\n", " "))[0])]
        return first if first.startswith(self._shown) else self._shown

    def _emit(self, text: str, lines: int, partial: int, entities: Optional[List[Entity]] = None) -> None:
        if text:
            self._last_emit = MessageActivityInput(text=text, text_format="extendedmarkdown", entities=entities)
            with _teams_io():
                self._stream().emit(self._last_emit)
            self._shown += text
        self._lines, self._partial = lines, partial
        self._sent_at = time.monotonic()

    def _skip_leading_space(self) -> None:
        # A continuation starts at its first word, not at the space or line break left before it by a cut
        if self._http is None and self._prefix == _CONTINUED_PREFIX:
            own = self._text[self._done :]
            self._done += len(own) - len(own.lstrip())

    def _drop_empty_reopen(self) -> None:
        # A cut code block that closes right away would reopen as an empty block, so neither fence is kept
        if self._http is not None or not self._prefix.endswith(_FENCE_OPEN):
            return
        own = self._text[self._done :]
        start = len(own) - len(own.lstrip("\n"))
        if not own[start:].startswith("```"):
            return
        end = own.find("\n", start)
        if end >= 0 or self._closed:
            self._done += end + 1 if end >= 0 else len(own)
            self._prefix = _CONTINUED_PREFIX

    async def _flush(self) -> None:
        self._check()
        if self._fallback:
            return
        if self._guard is not None and self._guard.timed_out:
            # Teams ended this message at 10 minutes; the SDK finishes it in place and the reply continues below
            await self._rotate(self._shown)
        self._drop_empty_reopen()
        self._skip_leading_space()
        own = self._text[self._done :]
        if not own.strip() or (
            self._prefix.endswith(_FENCE_OPEN)
            and self._http is None
            and own.lstrip("\n").startswith("`")
            and "\n" not in own.lstrip("\n")
        ):
            # A continuation opens once its first line shows whether a cut code block closes right away
            return
        while not self._fallback:
            source = self._message_text()
            grown, lines, partial = self._grow(source, final=False)
            whole = self._shown + grown
            first = self._fit(whole, source)
            if first == whole:
                self._emit(grown, lines, partial)
                return
            # Past one message, this one is finished with what fits and the reply continues in a new one
            await self._rotate(first)

    async def _rotate(self, shown: str) -> None:
        """Finish the current message showing `shown` and continue the reply in a new one."""
        source = self._message_text()
        if not shown.startswith(self._shown):
            # Teams finishes a message only with text that keeps what it already shows
            shown = self._shown
        grown, _, _ = self._grow(source, final=False)
        after = (self._shown + grown)[len(shown) :]
        fenced = _fence_open(shown)
        if fenced and after.lstrip("\n").startswith("```"):
            # The block closes right after the cut, so its fence ends this message instead of an empty block
            shown, fenced = shown + after[: after.index("```") + 3], False
        closing = shown + _FENCE_CLOSE if fenced else shown
        if self._http is not None:
            if not await self._finish(closing):
                self._fallback = True
                return
        else:
            # Nothing streamed yet, so this part goes as an ordinary message
            await self._send(closing)
        self._done += max(_source_length(source, shown) - len(self._prefix), 0)
        self._prefix = _CONTINUED_PREFIX + _FENCE_OPEN if fenced else _CONTINUED_PREFIX
        self._new_message()

    def _new_message(self) -> None:
        self._cancel_timer()
        self._http = self._guard = self._api = self._last_emit = None
        self._shown = ""
        self._lines = self._partial = 0

    async def _confirmed(self) -> bool:
        """Whether Teams confirmed the current message's first update, waiting for its outcome."""
        if self._guard is None:
            return False
        try:
            # Up to four attempts, each within the request timeout and a 30-second Retry-After
            timeout = (_MAX_RETRIES + 1) * (self._config.request_timeout + _MAX_RETRY_AFTER_SECONDS)
            await asyncio.wait_for(self._guard.opened.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            return False
        return self._guard.stream_id is not None

    async def _finish(self, text: str) -> bool:
        """Finish the current message showing `text`, which extends what it shows; True if Teams took it."""
        if self._http is None or self._guard is None or not await self._confirmed():
            return False
        entities = self._entities(text)
        if len(text) > len(self._shown):
            self._emit(text[len(self._shown) :], self._lines, self._partial, entities)
        elif self._http.count:
            # A refused update leaves the SDK's queue with no flush scheduled, and close waits 30 s for it to empty
            self._last_emit = MessageActivityInput(text="", text_format="extendedmarkdown", entities=entities)
            with _teams_io():
                self._http.emit(self._last_emit)
        elif entities and self._last_emit is not None:
            # The SDK finishes the message with the last emitted activity's entities, so no request is added for them
            self._last_emit.entities = entities
        reason = ""
        try:
            with _teams_io():
                await self._http.close()
        except Exception as e:
            # The guard's stop carries no detail of its own; the guard kept why Teams refused
            reason = self._guard.error if isinstance(e, _StreamStopped) else _format_exception(e)
        if self._guard.finished and self._guard.confirmed == text:
            return True
        # Teams did not take the final request, so the message would stay unfinished; an edit finishes it in place
        # without sending text the user already sees again
        log_warning(
            f"MSTeams: streamed reply could not be finished, editing it in place: {reason or self._guard.error or 'no reply'}",
            exc_info=False,
        )
        if await self._edit(text):
            return True
        log_warning(f"MSTeams: streamed reply could not be edited either: {self._guard.error}", exc_info=False)
        return False

    async def _edit(self, text: str) -> bool:
        """Replace the current message's text with a plain update, as the SDK does after Teams' 10-minute limit."""
        if self._api is None or self._guard is None or self._guard.stream_id is None:
            return False
        activity = MessageActivityInput(
            id=self._guard.stream_id,
            text=text,
            text_format="extendedmarkdown",
            reply_to_id=self._reply_to_activity_id or None,
            from_=self._ref.bot,
            conversation=self._ref.conversation,
            entities=self._entities(text),
        )
        try:
            with _teams_io():
                await self._api.conversations.update_activity(self._conversation_id, self._guard.stream_id, activity)
        except (_StreamStopped, KeyError):
            # KeyError: Teams took the edit but answered without an id, which the SDK reads
            pass
        return self._guard.finished and self._guard.confirmed == text

    async def _expire_after(self, seconds: float) -> None:
        await asyncio.sleep(seconds)
        async with self._lock:
            self._check()
            if self._closed or self._fallback or self._http is None:
                return
            try:
                if not self._text[self._done :].strip():
                    # Only a status is shown: it ends as it is, and the first words open a new message
                    if self._status and await self._finish(self._status):
                        self._new_message()
                        self._status = ""
                    else:
                        self._fallback = True
                else:
                    # Finished at its last line break, or with everything shown so far; the line still being written
                    # opens the new message
                    source = self._message_text()
                    grown, _, _ = self._grow(source, final=False)
                    whole = self._fit(self._shown + grown, source)
                    await self._rotate(whole[: max(whole.rfind("\n") + 1, len(self._shown))] or whole)
            except Exception as e:
                log_error(f"MSTeams: stream rotation failed: {_format_exception(e)}", exc_info=False)

    def _cancel_timer(self) -> None:
        timer, self._timer = self._timer, None
        if timer is not None and timer is not asyncio.current_task():
            timer.cancel()
