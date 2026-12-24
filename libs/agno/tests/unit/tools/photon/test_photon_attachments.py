"""Attachments: what send_message uploads, where files may come from, and how downloads are saved."""

import json
import stat
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

pytest.importorskip("photon_api", reason="photonhq-api not installed")


from agno.tools.photon import PhotonTools
from tests.unit.tools.photon.http_mock import MockRouter, Route
from tests.unit.tools.photon.support import (
    LINE,
    MAX_ATTACHMENT_BYTES,
    SPACE,
    ClientFactory,
    api_url,
    attachment_json,
    message_json,
    problem,
)

ToolsFactory = Callable[..., PhotonTools]
ATTACHMENT = {"type": "attachment", "attachmentId": "pho_att_1"}
SENT_TEXT = {"type": "text", "text": "hi", "format": "plain"}


@pytest.fixture
def make_tools(make_client: ClientFactory, tmp_path: Path) -> ToolsFactory:
    def make(**options: Any) -> PhotonTools:
        options.setdefault("attachment_dir", tmp_path / "downloads")
        return PhotonTools(make_client(agent_user_id=LINE), include_tools=PhotonTools.ALL_TOOLS, **options)

    return make


@pytest.fixture
def uploads(photon: MockRouter) -> Route:
    """Each upload gets the next attachment id; sends are accepted."""
    photon.post(api_url("/messages")).respond(202, json=message_json())
    return photon.post(api_url("/attachments")).mock(
        side_effect=[httpx.Response(201, json=attachment_json(f"pho_att_{n}")) for n in range(1, 4)]
    )


async def send(tools: PhotonTools, driver: str, **arguments: Any) -> dict[str, Any]:
    if driver == "sync":
        return dict(json.loads(tools.send_message(SPACE, **arguments)))
    return dict(json.loads(await tools.asend_message(SPACE, **arguments)))


@pytest.mark.parametrize(
    "text,files,content",
    [
        (None, ["a.txt"], ATTACHMENT),
        ("hi", ["a.txt"], {"type": "group", "parts": [SENT_TEXT, ATTACHMENT]}),
        (
            None,
            ["a.txt", "b.txt"],
            {"type": "group", "parts": [ATTACHMENT, {**ATTACHMENT, "attachmentId": "pho_att_2"}]},
        ),
    ],
)
def test_files_are_uploaded_then_sent_in_one_message(
    make_tools: ToolsFactory,
    photon: MockRouter,
    uploads: Route,
    text: str | None,
    files: list[str],
    content: dict[str, Any],
) -> None:
    tools = make_tools()
    for name in files:
        (tools.attachment_dir / name).write_bytes(name.encode())

    result = tools.send_message(SPACE, text=text, attachments=[str(tools.attachment_dir / name) for name in files])

    assert "error" not in json.loads(result)
    [message] = [call.request for call in photon.calls if call.request.url.path.endswith("/messages")]
    assert json.loads(message.content)["content"] == content
    key = message.headers["idempotency-key"]
    assert [call.request.headers["idempotency-key"] for call in uploads.calls] == [
        f"{key}.file{index}" for index in range(len(files))
    ]


def test_upload_is_a_description_then_the_exact_bytes(make_tools: ToolsFactory, uploads: Route) -> None:
    tools = make_tools()
    (tools.attachment_dir / "note.txt").write_bytes(b"hell\xff")

    assert "error" not in json.loads(tools.send_message(SPACE, attachments=[str(tools.attachment_dir / "note.txt")]))

    request = uploads.calls.last.request
    content_type, boundary = request.headers["content-type"].split("; boundary=")
    assert content_type == "multipart/related"
    assert request.headers["content-length"] == str(len(request.content))
    description, data = (part.split(b"\r\n\r\n", 1) for part in request.content.split(f"--{boundary}".encode())[1:3])
    assert json.loads(description[1]) == {"contentType": "text/plain", "sizeBytes": 5, "filename": "note.txt"}
    assert data == [b"\r\nContent-Type: text/plain", b"hell\xff\r\n"]


@pytest.mark.parametrize(
    "declared,content_type",
    [
        ("image/png; charset=binary", "image/png"),
        ("image/png\r\nX-Evil: 1", "image/jpeg"),
        ("application/octet-stream", "image/jpeg"),
        (None, "image/jpeg"),
    ],
)
def test_url_file_takes_a_safe_type_and_its_decoded_name(
    make_tools: ToolsFactory, photon: MockRouter, uploads: Route, declared: str | None, content_type: str
) -> None:
    headers = {"content-type": declared} if declared else {}
    photon.get("https://files.test/my%20photo.jpg").respond(content=b"jpeg", headers=headers)
    tools = make_tools(attachment_origins=["https://files.test"])

    assert "error" not in json.loads(tools.send_message(SPACE, attachments=["https://files.test/my%20photo.jpg"]))

    body = uploads.calls.last.request.content
    description = json.loads(body.split(b"\r\n\r\n")[1].split(b"\r\n")[0])
    assert description == {"contentType": content_type, "sizeBytes": 4, "filename": "my photo.jpg"}
    assert b"X-Evil" not in body


@pytest.mark.parametrize("driver", ["sync", "async"])
@pytest.mark.parametrize(
    "location,allowed",
    [("/final.jpg", True), ("https://files.test:8444/final.jpg", False), ("http://files.test:8443/final.jpg", False)],
    ids=["same-origin", "other-port", "plain-http"],
)
async def test_every_redirect_hop_must_stay_on_a_permitted_origin(
    make_tools: ToolsFactory,
    photon: MockRouter,
    uploads: Route,
    driver: str,
    location: str,
    allowed: bool,
) -> None:
    fetched: list[str] = []

    def serve(request: httpx.Request) -> httpx.Response:
        fetched.append(request.url.path)
        assert request.headers["accept-encoding"] == "identity"
        if request.url.path == "/start.jpg":
            return httpx.Response(302, headers={"location": location})
        return httpx.Response(200, content=b"jpeg")

    photon.route(host="files.test").mock(side_effect=serve)
    tools = make_tools(attachment_origins=["https://files.test:8443"])

    result = await send(tools, driver, attachments=["https://files.test:8443/start.jpg"])

    if allowed:
        assert "error" not in result and fetched == ["/start.jpg", "/final.jpg"]
    else:
        assert result["error"]["code"] == "ATTACHMENT_SOURCE_REFUSED"
        assert "attachment_origins" in result["error"]["hint"]
        assert fetched == ["/start.jpg"] and not uploads.called


@pytest.mark.parametrize(
    "driver,response",
    [
        ("sync", httpx.Response(404)),
        ("async", httpx.Response(404)),
        ("sync", httpx.Response(200, content=b"x", headers={"content-encoding": "gzip"})),
        ("async", httpx.Response(200, content=b"x", headers={"content-encoding": "gzip"})),
        ("sync", httpx.Response(302, headers={"location": "/file.jpg"})),
    ],
    ids=["sync-404", "async-404", "sync-encoded", "async-encoded", "redirect-loop"],
)
async def test_unusable_url_responses_are_fetch_failures(
    make_tools: ToolsFactory, photon: MockRouter, uploads: Route, driver: str, response: httpx.Response
) -> None:
    photon.get("https://files.test/file.jpg").mock(return_value=response)
    tools = make_tools(attachment_origins=["https://files.test"])

    result = await send(tools, driver, attachments=["https://files.test/file.jpg"])

    assert result["error"]["code"] == "ATTACHMENT_FETCH_FAILED"
    assert not uploads.called


@pytest.mark.parametrize("driver", ["sync", "async"])
@pytest.mark.parametrize("source", ["file", "url"])
async def test_files_over_the_limit_are_refused_by_their_actual_size(
    make_tools: ToolsFactory, photon: MockRouter, uploads: Route, driver: str, source: str
) -> None:
    tools = make_tools(attachment_origins=["https://files.test"])
    big = tools.attachment_dir / "big.bin"
    with big.open("wb") as file:
        file.truncate(MAX_ATTACHMENT_BYTES + 1)
    photon.get("https://files.test/big.bin").respond(
        content=bytes(MAX_ATTACHMENT_BYTES + 1), headers={"content-length": "1"}
    )

    attachment = str(big) if source == "file" else "https://files.test/big.bin"
    result = await send(tools, driver, attachments=[attachment])

    assert result["error"]["code"] == "ATTACHMENT_TOO_LARGE"
    assert not uploads.called


@pytest.mark.parametrize(
    "arguments,code,configuration",
    [
        ({}, "INVALID_INPUT", None),
        ({"attachments": ["missing.png"]}, "FILE_NOT_FOUND", None),
        ({"attachments": ["http://files.test/photo.png"]}, "ATTACHMENT_SOURCE_REFUSED", "attachment_origins"),
        ({"attachments": ["https://elsewhere.test/photo.png"]}, "ATTACHMENT_SOURCE_REFUSED", "attachment_origins"),
    ],
)
def test_unsendable_arguments_fail_before_any_request(
    make_tools: ToolsFactory,
    photon: MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    arguments: dict[str, Any],
    code: str,
    configuration: str | None,
) -> None:
    tools = make_tools(attachment_origins=["https://files.test"])
    monkeypatch.chdir(tools.attachment_dir)

    error = json.loads(tools.send_message(SPACE, **arguments))["error"]

    assert error["code"] == code and "status" not in error
    if configuration is not None:
        assert configuration in error["hint"]
    assert not photon.calls


def test_downloads_go_to_a_private_directory_that_is_the_default_file_source(
    make_client: ClientFactory, photon: MockRouter, uploads: Route, tmp_path: Path
) -> None:
    photon.get(api_url("/attachments/pho_att_9")).respond(json=attachment_json("pho_att_9", filename="photo.png"))
    photon.get(api_url("/attachments/pho_att_9/content")).respond(content=b"png")
    client = make_client(agent_user_id=LINE)
    tools = PhotonTools(client, include_tools=PhotonTools.ALL_TOOLS)
    assert PhotonTools(client).attachment_dir != tools.attachment_dir
    assert stat.S_IMODE(tools.attachment_dir.stat().st_mode) == 0o700

    saved = json.loads(tools.download_attachment("pho_att_9"))["path"]
    assert "error" not in json.loads(tools.send_message(SPACE, attachments=[saved]))

    outside = tmp_path / "outside.txt"
    outside.write_bytes(b"not downloaded")
    alias = tools.attachment_dir / "alias.txt"
    alias.symlink_to(outside)
    for source in (outside, alias):
        error = json.loads(tools.send_message(SPACE, attachments=[str(source)]))["error"]
        assert error["code"] == "ATTACHMENT_SOURCE_REFUSED" and "attachment_roots" in error["hint"]
    permitted = PhotonTools(client, attachment_dir=tools.attachment_dir, attachment_roots=[tmp_path])
    assert "error" not in json.loads(permitted.send_message(SPACE, attachments=[str(alias)]))
    assert uploads.call_count == 2


@pytest.mark.parametrize(
    "filename,saved_as",
    [
        ("photo.JPG", "pho_att_1.JPG"),
        ("../../etc/passwd", "pho_att_1"),
        ("run.sh;rm -rf", "pho_att_1"),
        (None, "pho_att_1"),
    ],
)
def test_download_is_named_by_attachment_id_with_the_servers_suffix(
    make_tools: ToolsFactory, photon: MockRouter, filename: str | None, saved_as: str
) -> None:
    meta = attachment_json(filename=filename, content_type="text/plain", size=4)
    photon.get(api_url("/attachments/pho_att_1")).respond(json=meta)
    photon.get(api_url("/attachments/pho_att_1/content")).respond(content=b"data")
    tools = make_tools()

    result = json.loads(tools.download_attachment("pho_att_1"))

    target = tools.attachment_dir / saved_as
    assert result == {
        "path": str(target),
        **({"filename": filename} if filename else {}),
        "contentType": "text/plain",
        "sizeBytes": 4,
    }
    assert target.read_bytes() == b"data"


@pytest.mark.parametrize(
    "attachment_id,size,code",
    [("../pho_att_1", 1, "INVALID_INPUT"), ("pho_att_1", MAX_ATTACHMENT_BYTES + 1, "ATTACHMENT_TOO_LARGE")],
)
def test_download_refuses_bad_ids_and_oversized_files_before_reading_content(
    make_tools: ToolsFactory, photon: MockRouter, attachment_id: str, size: int, code: str
) -> None:
    photon.get(api_url("/attachments/pho_att_1")).respond(json=attachment_json(size=size))
    content = photon.get(api_url("/attachments/pho_att_1/content")).respond(content=b"data")
    tools = make_tools()

    assert json.loads(tools.download_attachment(attachment_id))["error"]["code"] == code
    assert not content.called
    assert not any(tools.attachment_dir.iterdir())


def test_a_rejected_group_suggests_separate_messages(make_tools: ToolsFactory, photon: MockRouter) -> None:
    photon.post(api_url("/attachments")).respond(201, json=attachment_json())
    photon.post(api_url("/messages")).mock(return_value=problem(422, code="UNSUPPORTED_CONTENT", title="Unsupported"))
    tools = make_tools()
    (tools.attachment_dir / "a.png").write_bytes(b"png")

    error = json.loads(tools.send_message(SPACE, text="hi", attachments=[str(tools.attachment_dir / "a.png")]))["error"]

    assert error["code"] == "UNSUPPORTED_CONTENT"
    assert (
        error["hint"] == "This line cannot combine parts in one message. Send the text and each attachment separately."
    )
