"""Manage sandbox infrastructure from the project root."""

from typing import Any, Dict, Optional

import typer
from rich.table import Table
from rich.text import Text

from agnoctl.commands._common import handle_cli_error
from agnoctl.console import (
    console,
    emit_json,
    print_heading,
    print_info,
    print_success,
    print_warning,
    sanitize_terminal_text,
)
from agnoctl.errors import CLIError
from agnoctl.sandbox.aws import SandboxConfig, SandboxDeployment

sandbox_app = typer.Typer(help="Provision and inspect sandboxes.", no_args_is_help=True)
aws_app = typer.Typer(help="Manage an AWS AgentCore sandbox.", no_args_is_help=True)
sandbox_app.add_typer(aws_app, name="aws")

ProfileOption = typer.Option(None, "--profile", help="AWS profile (AWS_PROFILE).")
RegionOption = typer.Option(None, "--region", help="AWS region (AWS_REGION or AWS_DEFAULT_REGION).")
NameOption = typer.Option(None, "--name", help="Deployment name (DEPLOYMENT_NAME, default: <project>-sandbox).")
BucketOption = typer.Option(None, "--bucket", help="Checkpoint bucket (BUCKET_NAME).")
PrefixOption = typer.Option(
    None, "--checkpoint-prefix", help="S3 key prefix (CHECKPOINT_PREFIX, default: agentos/checkpoints/)."
)
JsonOption = typer.Option(False, "--json", help="Emit a single JSON document for machine consumption.")


@aws_app.command()
def plan(
    profile: Optional[str] = ProfileOption,
    region: Optional[str] = RegionOption,
    name: Optional[str] = NameOption,
    bucket: Optional[str] = BucketOption,
    checkpoint_prefix: Optional[str] = PrefixOption,
    json_output: bool = JsonOption,
) -> None:
    """Preview sandbox resources without making changes."""
    _run("plan", profile, region, name, bucket, checkpoint_prefix, json_output)


@aws_app.command()
def apply(
    profile: Optional[str] = ProfileOption,
    region: Optional[str] = RegionOption,
    name: Optional[str] = NameOption,
    bucket: Optional[str] = BucketOption,
    checkpoint_prefix: Optional[str] = PrefixOption,
    json_output: bool = JsonOption,
) -> None:
    """Create or update billable AWS resources and publish the sandbox image."""
    _run("apply", profile, region, name, bucket, checkpoint_prefix, json_output)


@aws_app.command()
def status(
    profile: Optional[str] = ProfileOption,
    region: Optional[str] = RegionOption,
    name: Optional[str] = NameOption,
    bucket: Optional[str] = BucketOption,
    checkpoint_prefix: Optional[str] = PrefixOption,
    json_output: bool = JsonOption,
) -> None:
    """Inspect stacks and show the deployed configuration, even if local storage settings differ."""
    _run("status", profile, region, name, bucket, checkpoint_prefix, json_output)


def _run(
    command: str,
    profile: Optional[str],
    region: Optional[str],
    name: Optional[str],
    bucket: Optional[str],
    prefix: Optional[str],
    json_mode: bool,
) -> None:
    try:
        import boto3
        from botocore.exceptions import BotoCoreError, ClientError
    except ImportError:
        raise handle_cli_error(
            CLIError("AWS support is not installed.", hint="Run pip install 'agnoctl[aws]'."), json_mode
        ) from None

    try:
        config = SandboxConfig.resolve(profile, region, name, bucket, prefix)
        if command != "status":
            config.check_project()
        session = boto3.Session(profile_name=config.profile, region_name=config.region)
        deployment = SandboxDeployment(config, session, (lambda _: None) if json_mode else print_info)
        if command == "apply":
            if not json_mode:
                print_heading(f"Applying {config.name} in AWS account {deployment.account} ({deployment.region})")
            result = deployment.apply()
        elif command == "plan":
            result = deployment.plan()
        else:
            result = deployment.status()
    except CLIError as error:
        raise handle_cli_error(error, json_mode) from None
    except ClientError as error:
        code = error.response["Error"]["Code"]
        raise handle_cli_error(
            CLIError(
                f"AWS {error.operation_name} failed ({code}).", hint="Check the AWS account, region and permissions."
            ),
            json_mode,
        ) from None
    except BotoCoreError as error:
        raise handle_cli_error(
            CLIError(
                f"AWS request failed ({type(error).__name__}).",
                hint="Check your AWS profile, credentials and connection.",
            ),
            json_mode,
        ) from None
    except (OSError, UnicodeError):
        raise handle_cli_error(CLIError("Cannot read the sandbox project files."), json_mode) from None

    if json_mode:
        emit_json(result)
    else:
        _show(result)


def _show(result: Dict[str, Any]) -> None:
    print_heading("AWS AgentCore sandbox")
    table = Table.grid(padding=(0, 3))
    table.add_column(style="bold")
    table.add_column(overflow="fold")
    for key, value in result.items():
        if isinstance(value, dict) or key == "ready" or value is None:
            continue
        table.add_row(key.replace("_", " ").capitalize(), Text(sanitize_terminal_text(str(value or "-"))))
    for kind, state in result["stacks"].items():
        table.add_row(kind.capitalize() + " stack", state)
    console.print(table)
    if "actions" in result:
        actions = Table("Resource", "Planned action", box=None)
        for key, action in result["actions"].items():
            actions.add_row(key.replace("_", " ").replace("ecr", "ECR").replace("agentcore", "AgentCore"), action)
        console.print(actions)
        print_info("No changes made. Apply creates billable AWS resources.")
        return
    if all(state == "NOT_CREATED" for state in result["stacks"].values()):
        print_warning(
            f"No deployment named {result['deployment']} exists in account {result['account']} ({result['region']}). "
            "Run from the project root or pass --name."
        )
        return
    if result["ready"]:
        print_success("Runtime and DEFAULT endpoint are ready.")
    elif result["runtime"] == result["endpoint"] == "READY":
        print_warning("The runtime and DEFAULT endpoint have not confirmed the deployed version yet.")
    if result["environment"]:
        print_heading("Application environment")
        for key, value in result["environment"].items():
            console.print(Text(sanitize_terminal_text(f"{key}={value}")), soft_wrap=True)
        print_info("Configure AWS credentials separately for the API with the application user's permissions.")
    else:
        print_warning("Setup is incomplete. Run agno sandbox aws plan or inspect CloudFormation events.")
