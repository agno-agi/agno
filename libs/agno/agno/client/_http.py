"""HTTPX redirect and response handling for the shared AgentOS clients."""

from contextlib import closing
from time import monotonic
from typing import Any, Iterator, Optional, Union

from httpx import AsyncClient, Client, ReadTimeout, Request, Response, SyncByteStream, TooManyRedirects


def _redirect(client: Union[Client, AsyncClient], response: Response, hops: int) -> Optional[Request]:
    # HTTPX strips Authorization across origins but forwards custom credentials.
    # Let HTTPX build the next request, then check each hop before sending it.
    request = response.next_request
    if not client.follow_redirects or not isinstance(request, Request):
        return None
    origin, target = response.url, request.url
    same_origin = (origin.scheme, origin.host, origin.port) == (target.scheme, target.host, target.port)
    # HTTPX reports a default port as None, so this only matches port 80 to port 443.
    https_upgrade = (origin.scheme, origin.port, target.scheme, target.port) == ("http", None, "https", None)
    if not (same_origin or (https_upgrade and origin.host == target.host)) or target.userinfo:
        return None
    if hops >= client.max_redirects:
        raise TooManyRedirects("Exceeded maximum allowed redirects.", request=request)
    return request


async def follow_redirects(client: AsyncClient, response: Response, *, stream: bool = False) -> Response:
    hops = 0
    try:
        while request := _redirect(client, response, hops):
            await response.aclose()
            response = await client.send(request, follow_redirects=False, stream=stream)
            hops += 1
        return response
    except BaseException:
        await response.aclose()
        raise


class _DeadlineStream(SyncByteStream):
    """Stop a timed-out worker from continuing to download a trickling response."""

    def __init__(self, stream: SyncByteStream, deadline: float):
        self.stream = stream
        self.deadline = deadline

    def __iter__(self) -> Iterator[bytes]:
        for chunk in self.stream:
            if monotonic() >= self.deadline:
                raise ReadTimeout("Polling deadline reached")
            yield chunk

    def close(self) -> None:
        self.stream.close()


def request_sync(
    client: Client,
    method: str,
    url: str,
    timeout: float,
    *,
    deadline: Optional[float] = None,
    redirect: bool = True,
    **kwargs: Any,
) -> Response:
    if deadline is not None:
        timeout = min(timeout, deadline - monotonic())
        if timeout <= 0:
            raise ReadTimeout("Polling deadline reached")
    request = client.build_request(method, url, timeout=timeout, **kwargs)
    hops = 0
    while True:
        with closing(client.send(request, stream=True, follow_redirects=False)) as response:
            next_request = _redirect(client, response, hops) if redirect else None
            if next_request is None:
                if deadline is not None and isinstance(response.stream, SyncByteStream):
                    response.stream = _DeadlineStream(response.stream, deadline)
                response.read()
                return response
            request = next_request
            hops += 1
