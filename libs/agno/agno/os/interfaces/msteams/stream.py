import asyncio
import time
from typing import Any, Optional

from agno.os.interfaces.msteams.helpers import (
    MSTeamsConfig,
    _format_exception,
    _format_markdown,
    _post_activity,
    _split_message,
    send_teams_message_async,
)
from agno.utils.log import log_error, log_warning

# Teams accepts one streaming request per second for each stream
_STREAM_INTERVAL_SECONDS = 1.0
# Teams refuses a stream's chunks 10 minutes after its first one, so a new message takes over at 9
_STREAM_ROTATE_SECONDS = 540.0
# Teams drops an informative update longer than 1,000 characters
_INFORMATIVE_CHAR_LIMIT = 1000

_CONTINUED_PREFIX = "_(continued)_\n"
# A code block cut by a rotation closes in the old message and reopens in the new one
_FENCE_CLOSE = "\n```"
_FENCE_OPEN = "```\n"


def _fence_open(text: str) -> bool:
    # An odd number of ``` lines leaves a code block open
    return sum(line.startswith("```") for line in text.split("\n")) % 2 == 1


class MSTeamsStream:
    """One reply in Teams, across as many streamed messages as Teams' limits need.

    The stream opens lazily on the first update and sends the message's whole text at most once a second, as Teams
    requires. Text past one message, and a stream about to reach its 10-minute lifetime, finish the current message
    and continue the reply in a new one; a code block cut there closes and reopens. Every call takes one lock, so the
    rotation timer and the run's own updates never interleave. A stream Teams stops accepting keeps what it shows,
    and the rest of the reply follows as ordinary messages.
    """

    def __init__(
        self,
        service_url: str,
        conversation_id: str,
        config: MSTeamsConfig,
        reply_to_activity_id: Optional[str] = None,
        bot_identity: Optional[dict] = None,
    ) -> None:
        self._service_url = service_url
        self._conversation_id = conversation_id
        self._config = config
        self._reply_to_activity_id = reply_to_activity_id
        self._bot_identity = bot_identity
        self._lock = asyncio.Lock()
        self._timer: Optional["asyncio.Task[Any]"] = None
        self._stream_id: Optional[str] = None
        self._sequence = 0
        self._sent_at = 0.0
        # The whole reply so far; how much of it earlier messages hold; and what this message starts with
        self._text = ""
        self._done = 0
        self._prefix = ""
        # The text the current message shows
        self._streamed = ""
        # Set once Teams stops accepting updates: the rest of the reply is sent as messages at the end
        self._fallback = False
        # The status a message shows before the reply's first words
        self._status = ""
        self._closed = False

    @property
    def opened(self) -> bool:
        return self._stream_id is not None

    @property
    def closed(self) -> bool:
        return self._closed

    async def inform(self, text: str) -> None:
        """Show a short status, e.g. a tool being run, until the reply's first words arrive."""
        async with self._lock:
            if self._closed or self._fallback or self._text or not self._due():
                return
            status = text[:_INFORMATIVE_CHAR_LIMIT]
            if await self._update(status, "informative"):
                self._status = status

    async def append(self, markdown_text: str) -> None:
        async with self._lock:
            if self._closed:
                return
            self._text += markdown_text
            if self._due():
                await self._flush()

    async def flush(self) -> None:
        """Show the text so far now, waiting out the rest of the second; a tool about to run sends no new text."""
        async with self._lock:
            if self._closed or self._fallback or not self._pending():
                return
            wait = _STREAM_INTERVAL_SECONDS - (time.monotonic() - self._sent_at)
            if wait > 0:
                await asyncio.sleep(wait)
            await self._flush()

    async def stop(self, markdown_text: Optional[str] = None, notice: Optional[str] = None) -> None:
        """End the reply with its full text, then a notice, e.g. an approval or error message. Safe to call twice."""
        async with self._lock:
            if self._closed:
                return
            self._closed = True
            self._cancel_timer()
            # The final text extends what earlier messages hold; otherwise the text generated so far stands
            if markdown_text is not None and markdown_text.startswith(self._text[: self._done]):
                self._text = markdown_text
            self._drop_empty_reopen()
            # A message that only shows the continuation prefix has nothing of its own to send
            rest = self._message_text() if self._text[self._done :].strip() else ""
            if self.opened:
                parts = _split_message(rest) if rest.strip() else []
                # Teams finishes a message only with text that keeps what it already shows
                fits = parts and parts[0].startswith(self._streamed) and (not self._fallback or not self._streamed)
                final = parts[0] if fits else self._streamed
                if not final.strip():
                    # A message that only showed a status ends with the notice, or with the status itself
                    final, notice = (notice, None) if notice else (self._status, None)
                more = rest[len(final) :] if rest.startswith(final) else rest
                fenced = bool(more.strip()) and _fence_open(final)
                if final.strip() and await self._finish(final + _FENCE_CLOSE if fenced else final):
                    # The rest of the reply continues below the finished message
                    rest = (
                        (_CONTINUED_PREFIX + _FENCE_OPEN if fenced else _CONTINUED_PREFIX) + more
                        if more.strip()
                        else ""
                    )
            await self._send(rest)
            await self._send(notice)

    def close(self) -> None:
        """Release the timer of a reply that ends without a stop, e.g. on cancellation."""
        self._closed = True
        self._cancel_timer()

    async def _send(self, text: Optional[str]) -> None:
        """Send text as ordinary messages; a code block cut between two of them closes and reopens."""
        if not text or not text.strip():
            return
        parts = _split_message(text)
        reopen = False
        for index, part in enumerate(parts):
            if index:
                # Every part after the first is marked as a continuation, reopening a cut code block
                part = _CONTINUED_PREFIX + (_FENCE_OPEN if reopen else "") + part
            reopen = index < len(parts) - 1 and _fence_open(part)
            await send_teams_message_async(
                self._service_url,
                self._conversation_id,
                part + _FENCE_CLOSE if reopen else part,
                self._config,
                reply_to_activity_id=self._reply_to_activity_id,
                bot_identity=self._bot_identity,
            )

    def _due(self) -> bool:
        return time.monotonic() - self._sent_at >= _STREAM_INTERVAL_SECONDS

    def _message_text(self) -> str:
        return self._prefix + self._text[self._done :]

    def _drop_empty_reopen(self) -> None:
        # A cut code block that closes right away would reopen as an empty block, so neither fence is kept
        if self.opened or not self._prefix.endswith(_FENCE_OPEN):
            return
        own = self._text[self._done :]
        start = len(own) - len(own.lstrip("\n"))
        if not own[start:].startswith("```"):
            return
        end = own.find("\n", start)
        if end >= 0 or self._closed:
            self._done += end + 1 if end >= 0 else len(own)
            self._prefix = _CONTINUED_PREFIX

    def _pending(self) -> bool:
        # New text of the reply's own that the current message doesn't show yet
        return bool(self._text[self._done :].strip()) and self._message_text() != self._streamed

    async def _flush(self) -> None:
        if self._fallback:
            return
        self._drop_empty_reopen()
        own = self._text[self._done :].lstrip("\n")
        if not self._pending() or (
            self._prefix.endswith(_FENCE_OPEN) and not self.opened and own.startswith("`") and "\n" not in own
        ):
            # A continuation opens once its first line shows whether a cut code block closes right away
            return
        text = self._message_text()
        first = _split_message(text)[0]
        if first != text:
            # Past one message, this one is finished with what fits and the reply continues in a new one
            await self._rotate(first)
            if self._fallback:
                return
            text = _split_message(self._message_text())[0]
        if await self._update(text, "streaming"):
            self._streamed = text

    async def _rotate(self, shown: str) -> None:
        """Finish the current message with `shown` and continue the reply in a new one."""
        if not shown.startswith(self._streamed):
            # Teams finishes a message only with text that keeps what it already shows
            shown = self._streamed
        fenced = _fence_open(shown)
        after = self._message_text()[len(shown) :]
        if fenced and after.lstrip("\n").startswith("```"):
            # The block closes right after the cut, so its fence ends this message instead of an empty block
            fence_end = after.index("```") + 3
            shown, fenced = shown + after[:fence_end], False
        closing = shown + _FENCE_CLOSE if fenced else shown
        if self.opened:
            if not await self._finish(closing):
                self._fallback = True
                return
        else:
            # Nothing streamed yet, so this part goes as an ordinary message
            await send_teams_message_async(
                self._service_url,
                self._conversation_id,
                closing,
                self._config,
                reply_to_activity_id=self._reply_to_activity_id,
                bot_identity=self._bot_identity,
            )
        self._done += len(shown) - len(self._prefix)
        self._prefix = _CONTINUED_PREFIX + _FENCE_OPEN if fenced else _CONTINUED_PREFIX
        self._cancel_timer()
        self._stream_id = None
        self._sequence = 0
        self._streamed = ""

    def _activity(self, activity_type: str, text: str, stream_info: dict) -> dict:
        activity: dict = {"type": activity_type, "text": text, "entities": [{"type": "streaminfo", **stream_info}]}
        if self._reply_to_activity_id:
            activity["replyToId"] = self._reply_to_activity_id
        if self._bot_identity:
            activity["from"] = self._bot_identity
        return activity

    async def _update(self, text: str, stream_type: str) -> bool:
        """Send an informative or content update; a failed update stops the updates, not the reply."""
        self._sequence += 1
        stream_info: dict = {"streamType": stream_type, "streamSequence": self._sequence}
        if self._stream_id:
            stream_info["streamId"] = self._stream_id
        try:
            response = await _post_activity(
                self._service_url,
                self._conversation_id,
                self._activity("typing", text, stream_info),
                self._config,
                self._reply_to_activity_id,
                retry=False,
            )
        except Exception as e:
            self._fallback = True
            log_warning(
                f"Teams streaming update failed, sending the rest of the reply at the end: {_format_exception(e)}",
                exc_info=False,
            )
            return False
        self._sent_at = time.monotonic()
        if self._stream_id is None:
            self._stream_id = (response or {}).get("id")
            if self._stream_id is None:
                # Later updates continue a stream only by its id
                self._fallback = True
                return False
            self._timer = asyncio.create_task(self._expire_after(_STREAM_ROTATE_SECONDS))
        return True

    async def _finish(self, text: str) -> bool:
        # Teams finishes a stream only with text that keeps what it showed, whitespace aside, so headings stay as written
        text = _format_markdown(text, reasoning=False, headings=False)
        activity = self._activity("message", text, {"streamType": "final", "streamId": self._stream_id})
        activity["textFormat"] = "markdown"
        try:
            await _post_activity(
                self._service_url, self._conversation_id, activity, self._config, self._reply_to_activity_id
            )
        except Exception as e:
            log_warning(
                f"Teams streamed reply could not be finished, sending it as a message: {_format_exception(e)}",
                exc_info=False,
            )
            return False
        return True

    async def _expire_after(self, seconds: float) -> None:
        await asyncio.sleep(seconds)
        async with self._lock:
            if self._closed or self._fallback or not self.opened:
                return
            self._timer = None
            try:
                if not self._text[self._done :].strip():
                    # Only a status is shown: it ends as it is, and the first words open a new message
                    if self._status and await self._finish(self._status):
                        self._stream_id, self._sequence, self._status = None, 0, ""
                    else:
                        self._fallback = True
                else:
                    # Finished with everything written so far; the next words open a new message
                    await self._rotate(_split_message(self._message_text())[0])
            except Exception as e:
                log_error(f"Teams stream rotation failed: {_format_exception(e)}", exc_info=False)

    def _cancel_timer(self) -> None:
        timer, self._timer = self._timer, None
        if timer is not None and timer is not asyncio.current_task():
            timer.cancel()
