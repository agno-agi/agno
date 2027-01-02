from subprocess import CompletedProcess
from unittest.mock import Mock, patch

import pytest

from agno.tools.blood_browser import BloodBrowserTools


def test_toolkit_registration_defaults():
    toolkit = BloodBrowserTools()
    assert toolkit.name == "blood_browser_tools"
    assert set(toolkit.functions.keys()) == {"get_markdown", "get_html", "get_links"}

    full = BloodBrowserTools(all=True)
    assert set(full.functions.keys()) == {"get_markdown", "get_html", "get_links", "get_text", "eval_js"}


def test_invalid_url_rejected():
    toolkit = BloodBrowserTools(blood_path="/usr/bin/blood-browser")
    with pytest.raises(ValueError, match="http:// or https://"):
        toolkit.get_markdown("file:///etc/passwd")
    with pytest.raises(ValueError, match="non-empty"):
        toolkit.get_html("")


def test_missing_executable_raises(monkeypatch):
    monkeypatch.delenv("BLOOD_BROWSER_PATH", raising=False)
    monkeypatch.setattr("agno.tools.blood_browser.shutil.which", lambda _name: None)
    toolkit = BloodBrowserTools()
    with pytest.raises(RuntimeError, match="Blood Browser executable not found"):
        toolkit.get_markdown("https://example.com")


def test_server_url_mode_posts_to_endpoints():
    mock_resp = Mock()
    mock_resp.text = "# Example"
    mock_resp.raise_for_status = Mock()

    with patch("agno.tools.blood_browser.httpx.post", return_value=mock_resp) as mock_post:
        toolkit = BloodBrowserTools(server_url="http://127.0.0.1:9222/", all=True)
        md = toolkit.get_markdown("https://example.com")
        js = toolkit.eval_js("https://example.com", "document.title")

    assert md == "# Example"
    assert js == "# Example"
    assert mock_post.call_count == 2
    assert mock_post.call_args_list[0].args[0] == "http://127.0.0.1:9222/v1/markdown"
    assert mock_post.call_args_list[1].args[0] == "http://127.0.0.1:9222/v1/eval"
    assert mock_post.call_args_list[1].kwargs["json"] == {"url": "https://example.com", "script": "document.title"}


def test_cli_mode_runs_subprocess():
    completed = CompletedProcess(
        args=["/usr/bin/blood-browser", "links", "https://example.com"],
        returncode=0,
        stdout="https://example.com/about\n",
        stderr="",
    )
    with patch("agno.tools.blood_browser.subprocess.run", return_value=completed) as mock_run:
        toolkit = BloodBrowserTools(blood_path="/usr/bin/blood-browser")
        out = toolkit.get_links("https://example.com")

    assert out == "https://example.com/about\n"
    mock_run.assert_called_once_with(
        ["/usr/bin/blood-browser", "links", "https://example.com"],
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
