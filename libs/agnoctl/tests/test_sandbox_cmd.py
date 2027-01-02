"""Sandbox CLI routing and local project configuration without AWS installed."""

import json
import os
import sys

import pytest
from rich.text import Text
from typer.testing import CliRunner

from agnoctl.errors import CLIError
from agnoctl.main import app
from agnoctl.sandbox.aws import SandboxConfig

runner = CliRunner()


@pytest.fixture(autouse=True)
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for key in (
        "AWS_PROFILE",
        "AWS_DEFAULT_PROFILE",
        "AWS_ACCESS_KEY_ID",
        "AWS_WEB_IDENTITY_TOKEN_FILE",
        "AWS_REGION",
        "AWS_DEFAULT_REGION",
        "DEPLOYMENT_NAME",
        "BUCKET_NAME",
        "CHECKPOINT_PREFIX",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setitem(sys.modules, "boto3", None)
    monkeypatch.setitem(sys.modules, "botocore", None)


@pytest.mark.parametrize("command", ["plan", "apply", "status"])
def test_help_and_missing_extra(command):
    args = ["sandbox", "aws", command]
    help_result = runner.invoke(app, [*args, "--help"])
    assert help_result.exit_code == 0
    assert "--checkpoint-prefix" in Text.from_ansi(help_result.output).plain
    result = runner.invoke(app, [*args, "--json"])
    assert result.exit_code == 1
    assert "agnoctl[aws]" in json.loads(result.output)["hint"]


def test_cli_without_aws(tmp_path):
    assert "agno sandbox aws" in runner.invoke(app, []).output
    for command in ("plan", "apply", "status"):
        assert command in runner.invoke(app, ["sandbox", "aws", "--help"]).output
    (tmp_path / "compose.yaml").touch()
    result = runner.invoke(app, ["up", "--dry-run", "--json"])
    assert json.loads(result.output)["dry_run"] is True


def test_config_precedence(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text(
        "export AWS_PROFILE='file'\nAWS_REGION=us-east-2\nAWS_DEFAULT_REGION=us-west-1\n"
        'DEPLOYMENT_NAME="my-sandbox"\nBUCKET_NAME=my-bucket # optional\nCHECKPOINT_PREFIX=work/\n'
        "AWS_SECRET_ACCESS_KEY=ignore\n"
    )
    monkeypatch.delenv("AWS_SECRET_ACCESS_KEY", raising=False)
    assert SandboxConfig.resolve() == SandboxConfig(tmp_path, "file", "us-east-2", "my-sandbox", "my-bucket", "work/")
    assert "AWS_SECRET_ACCESS_KEY" not in os.environ
    monkeypatch.setenv("AWS_DEFAULT_REGION", "eu-west-1")
    monkeypatch.setenv("AWS_PROFILE", "shell")
    monkeypatch.setenv("DEPLOYMENT_NAME", "shell-project")
    assert SandboxConfig.resolve() == SandboxConfig(
        tmp_path, "shell", "eu-west-1", "shell-project", "my-bucket", "work/"
    )
    monkeypatch.setenv("AWS_REGION", "eu-west-2")
    assert SandboxConfig.resolve().region == "eu-west-2"
    args = ("cli", "us-west-2", "cli-name", "cli-bucket", "cli/")
    assert SandboxConfig.resolve(*args) == SandboxConfig(tmp_path, *args)


def test_default_names(tmp_path, monkeypatch):
    root = tmp_path / "Research_Assistant"
    root.mkdir()
    monkeypatch.chdir(root)
    assert SandboxConfig.resolve().name == "research-assistant-sandbox"
    (root / "pyproject.toml").write_text('[project]\nname="My.Other_App"')
    assert SandboxConfig.resolve().name == "my-other-app-sandbox"
    (root / "pyproject.toml").write_text("[invalid")
    with pytest.raises(CLIError, match="pyproject"):
        SandboxConfig.resolve()
    assert SandboxConfig.resolve(name="explicit").name == "explicit"


@pytest.mark.parametrize(
    "option, value",
    [
        ("name", "Bad"),
        ("name", "1name"),
        ("name", "a" * 33),
        ("region", "west"),
        ("bucket", "ab"),
        ("bucket", "xn--abc"),
        ("bucket", "reserved--x-s3"),
        ("checkpoint_prefix", "../other/"),
        ("checkpoint_prefix", "no-slash"),
        ("checkpoint_prefix", "all/*/"),
    ],
)
def test_invalid_settings(tmp_path, option, value):
    (tmp_path / "Dockerfile").write_text("FROM base AS sandbox")
    with pytest.raises(CLIError):
        SandboxConfig.resolve(**{option: value}).check_project()


def test_dockerfile_target(tmp_path):
    config = SandboxConfig.resolve()
    with pytest.raises(CLIError, match="Dockerfile"):
        config.check_project()
    path = tmp_path / "Dockerfile"
    path.write_text("# FROM base AS sandbox\nFROM base AS sandbox-dev")
    with pytest.raises(CLIError, match="target"):
        config.check_project()
    path.write_text("from --platform=$TARGETPLATFORM base as sandbox\nFROM base AS api")
    config.check_project()
