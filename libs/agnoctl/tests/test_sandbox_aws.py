"""Exercise both reference deployments through Typer with AWS and Docker mocked."""

import base64
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from agnoctl.main import app
from agnoctl.sandbox import aws

ACCOUNT = "123456789012"
REGION = "us-east-1"
SECRET = "secret-must-never-appear"
REPOSITORY = f"{ACCOUNT}.dkr.ecr.{REGION}.amazonaws.com"
ARN = f"arn:aws:bedrock-agentcore:{REGION}:{ACCOUNT}:runtime/test-abcdefghij"
LEGACY = [
    ("docs-agent", "docs-agent-sandbox", "docs-agent-sandbox"),
    ("AgentOS", "agentos-sandbox", "agno-template-sandbox"),
]


class ClientError(Exception):
    def __init__(self, code, message=SECRET):
        self.response = {"Error": {"Code": code, "Message": message}}
        self.operation_name = "DescribeStacks"
        super().__init__(message)


class WaiterError(Exception):
    last_response = {}


def invoke(command, *args, fails=False):
    result = CliRunner().invoke(app, ["sandbox", "aws", command, *args, "--json"])
    assert SECRET not in result.output
    assert result.exit_code == int(fails), (result.output, result.exception)
    payload = json.loads(result.output)
    assert ("error" in payload) == fails
    return payload


def stack(name, kind, owner):
    bucket = f"{name}-{ACCOUNT}-{REGION}"
    params = {"BucketName": bucket, "RuntimeName": name.replace("-", "_")}
    if kind == "foundation":
        params["RepositoryName"] = name
        outputs = {"RepositoryUri": f"{REPOSITORY}/{name}", "ExecutionRoleArn": "role", "BucketName": bucket}
    else:
        params.update(CheckpointPrefix="agentos/checkpoints/", ImageUri="previous", ExecutionRoleArn="role")
        outputs = {
            "RuntimeArn": ARN,
            "RuntimeId": "test-abcdefghij",
            "ApplicationUser": "caller",
            "CheckpointBucket": bucket,
            "CheckpointPrefix": "agentos/checkpoints/",
            "AwsRegion": REGION,
        }
    return {
        "StackName": f"{name}-{kind}",
        "StackId": f"id-{name}-{kind}",
        "StackStatus": "CREATE_COMPLETE",
        "Tags": [{"Key": "ManagedBy", "Value": owner}, {"Key": "Team", "Value": "platform"}],
        "Parameters": [{"ParameterKey": k, "ParameterValue": v} for k, v in params.items()],
        "Outputs": [{"OutputKey": k, "OutputValue": v} for k, v in outputs.items()],
    }


@pytest.fixture
def cloud(monkeypatch, tmp_path):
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
    Path("pyproject.toml").write_text('[project]\nname="AgentOS"')
    Path("Dockerfile").write_text("FROM base AS sandbox")
    stacks = {}
    cf, ecr, sts, control = Mock(), Mock(), Mock(), Mock()
    session = Mock(profile_name="test", region_name=None)
    clients = {"cloudformation": cf, "ecr": ecr, "sts": sts, "bedrock-agentcore-control": control}
    session.client.side_effect = lambda service, region_name: clients[service]
    sdk = Mock()
    sdk.Session.return_value = session
    monkeypatch.setitem(sys.modules, "boto3", sdk)
    monkeypatch.setitem(
        sys.modules,
        "botocore.exceptions",
        SimpleNamespace(ClientError=ClientError, WaiterError=WaiterError, BotoCoreError=RuntimeError),
    )
    sts.get_caller_identity.return_value = {"Account": ACCOUNT}
    token = base64.b64encode(f"AWS:{SECRET}".encode()).decode()
    ecr.get_authorization_token.return_value = {"authorizationData": [{"authorizationToken": token}]}
    control.get_agent_runtime.return_value = {"status": "READY", "agentRuntimeVersion": "2"}
    control.get_agent_runtime_endpoint.return_value = {"status": "READY", "liveVersion": "2"}
    docker = Mock(return_value=SimpleNamespace(returncode=0, stdout=SECRET, stderr=SECRET))
    monkeypatch.setattr(aws, "subprocess", SimpleNamespace(run=docker, DEVNULL=subprocess.DEVNULL))
    monkeypatch.setattr(aws, "time", SimpleNamespace(monotonic=Mock(side_effect=range(0, 1210, 10)), sleep=Mock()))

    def describe(StackName):
        if StackName not in stacks:
            raise ClientError("ValidationError", "Stack does not exist")
        return {"Stacks": [stacks[StackName]]}

    def deploy(**request):
        stack_name = request["StackName"].removeprefix("id-")
        name, kind = stack_name.rsplit("-", 1)
        if kind == "foundation" and stack_name in stacks:
            raise ClientError("ValidationError", "No updates are to be performed.")
        deployed = stacks.get(stack_name) or stack(name, kind, request["Tags"][0]["Value"])
        deployed["Parameters"] = request["Parameters"]
        if kind == "runtime":
            deployed["Outputs"].append({"OutputKey": "RuntimeVersion", "OutputValue": "2"})
        stacks[stack_name] = deployed

    cf.describe_stacks.side_effect = describe
    cf.create_stack.side_effect = cf.update_stack.side_effect = deploy
    cf.get_template.side_effect = lambda StackName, TemplateStage: {
        "TemplateBody": aws._template(StackName.rsplit("-", 1)[1])
    }
    return SimpleNamespace(stacks=stacks, cf=cf, ecr=ecr, control=control, docker=docker, sdk=sdk, session=session)


def seed(cloud, name="agentos-sandbox", owner="agno-template-sandbox"):
    for kind in ("foundation", "runtime"):
        cloud.stacks[f"{name}-{kind}"] = stack(name, kind, owner)


def assert_read_only(cloud):
    assert all(call[0] in {"get_template", "describe_stacks", "describe_type"} for call in cloud.cf.method_calls)
    assert all(call[0] in {"get_agent_runtime", "get_agent_runtime_endpoint"} for call in cloud.control.method_calls)
    assert not cloud.ecr.method_calls
    cloud.docker.assert_not_called()


def test_new_plan_and_status(cloud):
    plan = invoke("plan")
    assert plan["bucket"] == "agentos-sandbox-123456789012-us-east-1"
    assert plan["runtime_name"] == "agentos_sandbox"
    assert plan["actions"]["foundation_stack"] == plan["actions"]["runtime_stack"] == "create"
    status = invoke("status")
    assert status["environment"] == {}
    assert status["runtime_version"] is status["endpoint_version"] is None
    cloud.cf.describe_type.assert_called_once_with(Type="RESOURCE", TypeName="AWS::BedrockAgentCore::Runtime")
    assert_read_only(cloud)


def test_overrides(cloud):
    cloud.session.region_name = "eu-west-1"
    plan = invoke(
        "plan",
        "--profile",
        "ops",
        "--region",
        "eu-west-1",
        "--name",
        "custom",
        "--bucket",
        "test-bucket",
        "--checkpoint-prefix",
        "my/dir/",
    )
    cloud.sdk.Session.assert_called_once_with(profile_name="ops", region_name="eu-west-1")
    assert (plan["deployment"], plan["bucket"], plan["checkpoint_prefix"]) == ("custom", "test-bucket", "my/dir/")


@pytest.mark.parametrize("project,name,owner", LEGACY)
def test_legacy_plan_status_and_apply(cloud, project, name, owner):
    Path("pyproject.toml").write_text(f'[project]\nname="{project}"')
    seed(cloud, name, owner)
    # The original runtime template had no RuntimeVersion output.
    cloud.cf.get_template.side_effect = lambda StackName, TemplateStage: {
        "TemplateBody": aws._template("foundation") if StackName.endswith("-foundation") else "legacy runtime"
    }
    plan = invoke("plan")
    assert plan["deployment"] == name
    assert plan["actions"]["foundation_stack"] == "reuse"
    assert plan["actions"]["runtime_stack"] == "update"
    assert plan["actions"]["application_user"] == "reuse"
    cloud.cf.describe_type.assert_not_called()
    status = invoke("status")
    assert status["ready"] is True
    assert status["application_user"] == "caller"
    assert status["environment"] == {
        "SANDBOX_PROVIDER": "agentcore",
        "AWS_REGION": REGION,
        "AGENTCORE_RUNTIME_ARN": ARN,
        "AGENTCORE_CHECKPOINT_BUCKET": f"{name}-{ACCOUNT}-{REGION}",
        "AGENTCORE_CHECKPOINT_PREFIX": "agentos/checkpoints/",
    }
    assert_read_only(cloud)
    previous = [s.copy() for s in cloud.stacks.values()]
    assert invoke("apply")["environment"] == status["environment"]
    cloud.cf.create_stack.assert_not_called()
    cloud.cf.get_waiter.assert_called_once_with("stack_update_complete")
    assert cloud.cf.update_stack.call_count == 2
    for call, existing in zip(cloud.cf.update_stack.call_args_list, previous):
        assert "RetainExceptOnCreate" not in call.kwargs
        assert call.kwargs["StackName"] == existing["StackId"]
        assert call.kwargs["Tags"] == existing["Tags"]
        assert all(p in call.kwargs["Parameters"] for p in existing["Parameters"] if p["ParameterKey"] != "ImageUri")


def test_new_apply(cloud):
    result = invoke("apply")
    assert result["runtime"] == result["endpoint"] == "READY"
    foundation, runtime = [c.kwargs for c in cloud.cf.create_stack.call_args_list]
    assert foundation["StackName"] == "agentos-sandbox-foundation"
    assert foundation["RetainExceptOnCreate"] is True
    assert runtime["StackName"] == "agentos-sandbox-runtime"
    for request in (foundation, runtime):
        assert request["Tags"] == [{"Key": "ManagedBy", "Value": "agnoctl-sandbox"}]
        assert request["Capabilities"] == ["CAPABILITY_IAM"]
        assert "AWS::IAM::AccessKey" not in request["TemplateBody"]
    assert foundation["TemplateBody"].count("DeletionPolicy: Retain") == 2
    assert "MaxLifetime: 14400" in runtime["TemplateBody"]
    assert "IdleRuntimeSessionTimeout: 900" in runtime["TemplateBody"]
    assert "Value: !GetAtt Runtime.AgentRuntimeVersion" in runtime["TemplateBody"]
    assert "bedrock-agentcore:InvokeAgentRuntimeCommand" in runtime["TemplateBody"]
    calls = cloud.docker.call_args_list
    assert [c.args[0][1] for c in calls] == ["info", "build", "image", "login", "push"]
    image = calls[-1].args[0][-1]
    assert image.startswith(f"{REPOSITORY}/agentos-sandbox:build-")
    assert calls[1].args[0][2:] == [
        "--platform",
        "linux/arm64",
        "--load",
        "--target",
        "sandbox",
        "--tag",
        image,
        str(Path.cwd()),
    ]
    assert "--password-stdin" in calls[3].args[0] and calls[3].kwargs["input"] == SECRET
    assert all(
        SECRET not in str(c.args) and c.kwargs["stdout"] == c.kwargs["stderr"] == subprocess.DEVNULL for c in calls
    )
    assert {"ParameterKey": "ImageUri", "ParameterValue": image} in runtime["Parameters"]
    cloud.control.get_agent_runtime_endpoint.assert_called_once_with(
        agentRuntimeId="test-abcdefghij", endpointName="DEFAULT"
    )


def test_partial_deployment_inherits_owner(cloud):
    seed(cloud)
    del cloud.stacks["agentos-sandbox-runtime"]
    assert invoke("status")["stacks"]["runtime"] == "NOT_CREATED"
    cloud.cf.get_template.side_effect = None
    cloud.cf.get_template.return_value = {"TemplateBody": "old"}
    assert invoke("plan")["actions"]["foundation_stack"] == "update"
    assert_read_only(cloud)
    invoke("apply")
    assert cloud.cf.create_stack.call_args.kwargs["Tags"][0]["Value"] == "agno-template-sandbox"


@pytest.mark.parametrize("name", ["x", "legacy-"])
def test_legacy_names(cloud, name):
    invoke("plan", "--name", name, fails=True)
    seed(cloud, name)
    assert invoke("apply", "--name", name)["deployment"] == name


@pytest.mark.parametrize("command", ["plan", "apply"])
def test_consecutive_hyphens_rejected_before_aws(cloud, command):
    assert "consecutive hyphens" in invoke(command, "--name", "team--prod", fails=True)["hint"]
    cloud.sdk.Session.assert_not_called()
    assert_read_only(cloud)


@pytest.mark.parametrize("key", ["BucketName", "CheckpointPrefix", "RuntimeName", "RepositoryName"])
def test_migration_blocks_both_stacks(cloud, key):
    seed(cloud)
    kind = "foundation" if key == "RepositoryName" else "runtime"
    params = cloud.stacks["agentos-sandbox-" + kind]["Parameters"]
    next(p for p in params if p["ParameterKey"] == key)["ParameterValue"] = "other"
    for command in ("plan", "apply"):
        assert key in invoke(command, fails=True)["error"]
    assert_read_only(cloud)


@pytest.mark.parametrize(
    "tags", [[], [{"Key": "ManagedBy", "Value": "other"}], [{"Key": "ManagedBy", "Value": "docs-agent-sandbox"}]]
)
def test_wrong_or_inconsistent_owner(cloud, tags):
    seed(cloud)
    cloud.stacks["agentos-sandbox-runtime"]["Tags"] = tags
    for command in ("plan", "apply", "status"):
        invoke(command, fails=True)
    assert_read_only(cloud)


def test_status_uses_actual_outputs_even_if_failed(cloud):
    seed(cloud)
    cloud.stacks["agentos-sandbox-runtime"]["StackStatus"] = "UPDATE_FAILED"
    assert "UPDATE_FAILED" in invoke("apply", fails=True)["error"]
    Path("Dockerfile").unlink()
    result = invoke("status", "--bucket", "changed", "--checkpoint-prefix", "different/")
    assert result["stacks"]["runtime"] == "UPDATE_FAILED"
    assert result["environment"]["AGENTCORE_CHECKPOINT_PREFIX"] == "agentos/checkpoints/"
    assert result["environment"]["AGENTCORE_CHECKPOINT_BUCKET"] != "changed"
    assert_read_only(cloud)


@pytest.mark.parametrize("operation", ["info", "build", "image", "login", "push"])
def test_docker_failures_stop_before_runtime(cloud, operation):
    cloud.docker.side_effect = lambda cmd, **kw: SimpleNamespace(returncode=int(cmd[1] == operation), stderr=SECRET)
    assert operation in invoke("apply", fails=True)["error"]
    assert cloud.cf.create_stack.call_count == (0 if operation == "info" else 1)
    assert not cloud.control.method_calls


def test_wait_for_default_endpoint(cloud):
    cloud.control.get_agent_runtime_endpoint.side_effect = [
        ClientError("ResourceNotFoundException"),
        {"status": "CREATING"},
        {"status": "READY", "liveVersion": "2"},
    ]
    assert invoke("apply")["endpoint"] == "READY"
    assert aws.time.sleep.call_count == 2


@pytest.mark.parametrize(
    "runtime,endpoint", [("UPDATE_FAILED", "READY"), ("READY", "CREATE_FAILED"), ("DELETING", "READY")]
)
def test_terminal_failure(cloud, runtime, endpoint):
    cloud.control.get_agent_runtime.return_value = {"status": runtime}
    cloud.control.get_agent_runtime_endpoint.return_value = {"status": endpoint}
    failure = invoke("apply", fails=True)["error"]
    assert runtime in failure and endpoint in failure
    aws.time.sleep.assert_not_called()


def test_timeout(cloud):
    aws.time.monotonic.side_effect = [0, 1, 1200]
    cloud.control.get_agent_runtime.return_value = {"status": "UPDATING"}
    assert "Timed out" in invoke("apply", fails=True)["error"]


def test_cloudformation_failures(cloud):
    cloud.cf.get_waiter.return_value.wait.side_effect = WaiterError(SECRET)
    assert "foundation" in invoke("apply", fails=True)["error"]
    cloud.cf.describe_stacks.side_effect = ClientError("AccessDenied")
    assert "AccessDenied" in invoke("plan", fails=True)["error"]


def test_human_output(cloud):
    seed(cloud)
    result = CliRunner().invoke(app, ["sandbox", "aws", "apply"], env={"COLUMNS": "50"})
    assert result.exit_code == 0
    assert SECRET not in result.output
    assert f"AGENTCORE_RUNTIME_ARN={ARN}" in result.output


def test_changed_runtime_during_build(cloud):
    seed(cloud)

    def docker(cmd, **kwargs):
        if cmd[1] == "build":
            cloud.stacks["agentos-sandbox-runtime"]["Tags"] = []
        return SimpleNamespace(returncode=0)

    cloud.docker.side_effect = docker
    assert "unrelated" in invoke("apply", fails=True)["error"]
    assert cloud.cf.update_stack.call_count == 1


def test_wait_for_new_version(cloud):
    cloud.control.get_agent_runtime.return_value = {"status": "READY", "agentRuntimeVersion": "2"}
    cloud.control.get_agent_runtime_endpoint.side_effect = [
        {"status": "READY", "liveVersion": "1"},
        {"status": "READY"},
        {"status": "READY", "liveVersion": "2"},
    ]
    assert invoke("apply")["endpoint"] == "READY"
    assert aws.time.sleep.call_count == 2


def test_apply_rejects_stale_stack_image(cloud):
    seed(cloud)
    cloud.cf.update_stack.side_effect = None
    assert "image just published" in invoke("apply", fails=True)["error"]
    assert not cloud.control.method_calls


def test_apply_requires_version_output(cloud):
    seed(cloud)

    def update(**request):
        if request["StackName"].endswith("-runtime"):
            cloud.stacks["agentos-sandbox-runtime"]["Parameters"] = request["Parameters"]

    cloud.cf.update_stack.side_effect = update
    assert "Missing runtime stack outputs" in invoke("apply", fails=True)["error"]
    assert not cloud.control.method_calls


def test_do_not_send_token_to_unexpected_registry(cloud):
    seed(cloud)
    cloud.stacks["agentos-sandbox-foundation"]["Outputs"][0]["OutputValue"] = "example.org/repository"
    assert "Unexpected ECR" in invoke("apply", fails=True)["error"]
    cloud.ecr.get_authorization_token.assert_not_called()


def test_invalid_auth_is_not_printed(cloud):
    cloud.ecr.get_authorization_token.return_value = {"authorizationData": [{"authorizationToken": SECRET}]}
    assert "ECR" in invoke("apply", fails=True)["error"]
    assert "login" not in [c.args[0][1] for c in cloud.docker.call_args_list]


def test_unreadable_env_cannot_select_default_account(cloud):
    Path(".env").write_bytes(b"AWS_PROFILE=staging\nDEPLOYMENT_NAME=my-stage\n# \xff")
    assert ".env" in invoke("apply", fails=True)["error"]
    cloud.sdk.Session.assert_not_called()
    assert_read_only(cloud)


@pytest.mark.parametrize("flag", ["--profile", "--name", "--region", "--bucket", "--checkpoint-prefix"])
def test_empty_flag_cannot_fall_back_to_other_deployment(cloud, flag):
    invoke("apply", flag, "", fails=True)
    cloud.sdk.Session.assert_not_called()


def test_checkpoint_prefix_matches_store(cloud):
    assert "CHECKPOINT_PREFIX" in invoke("plan", "--checkpoint-prefix", "workspace//", fails=True)["error"]
    assert_read_only(cloud)


@pytest.mark.parametrize("project,name,owner", LEGACY)
@pytest.mark.parametrize("digest", [False, True])
def test_legacy_update_waits_for_pushed_image(cloud, project, name, owner, digest):
    Path("pyproject.toml").write_text(f'[project]\nname="{project}"')
    seed(cloud, name, owner)
    images = []

    def runtime(**kwargs):
        image = "previous" if not images else cloud.docker.call_args.args[0][-1]
        if digest:
            image = f"{REPOSITORY}/{name}@sha256:" + ("a" if not images else "b") * 64
        images.append(image)
        return {
            "status": "READY",
            "agentRuntimeVersion": str(len(images)),
            "agentRuntimeArtifact": {"containerConfiguration": {"containerUri": image}},
        }

    cloud.control.get_agent_runtime.side_effect = runtime
    cloud.control.get_agent_runtime_endpoint.side_effect = [
        {"status": "READY", "liveVersion": "1"},
        {"status": "READY", "liveVersion": "2"},
    ]
    result = invoke("apply")
    assert result["runtime_version"] == result["endpoint_version"] == "2"
    aws.time.sleep.assert_called_once_with(10)


def test_failed_build_explains_how_to_debug_without_leaking_logs(cloud):
    cloud.docker.side_effect = lambda cmd, **kw: SimpleNamespace(returncode=int(cmd[1] == "build"), stderr=SECRET)
    assert "docker build" in invoke("apply", fails=True)["hint"]


def test_status_preserves_aws_state_during_rollout(cloud):
    seed(cloud)
    cloud.control.get_agent_runtime.return_value = {"status": "READY", "agentRuntimeVersion": "2"}
    cloud.control.get_agent_runtime_endpoint.return_value = {"status": "READY", "liveVersion": "1"}
    status = invoke("status")
    assert status["endpoint"] == "READY"
    assert status["runtime_version"] == "2"
    assert status["endpoint_version"] == "1"
    assert status["ready"] is False
    assert_read_only(cloud)


def test_status_checks_the_deployed_version_when_available(cloud):
    seed(cloud)
    cloud.stacks["agentos-sandbox-runtime"]["Outputs"].append({"OutputKey": "RuntimeVersion", "OutputValue": "3"})
    status = invoke("status")
    assert status["runtime_version"] == status["endpoint_version"] == "2"
    assert status["ready"] is False
    assert_read_only(cloud)


@pytest.mark.parametrize("project,name,owner", LEGACY)
def test_legacy_custom_storage_and_name(cloud, project, name, owner):
    Path("pyproject.toml").write_text(f'[project]\nname="{project}"')
    custom = f"{name}-prod"
    Path(".env").write_text(f"DEPLOYMENT_NAME={custom}\nBUCKET_NAME=existing-bucket\nCHECKPOINT_PREFIX=org/team/\n")
    seed(cloud, custom, owner)
    storage = {"BucketName": "existing-bucket", "CheckpointPrefix": "org/team/"}
    for existing in cloud.stacks.values():
        for param in existing["Parameters"]:
            if param["ParameterKey"] in storage:
                param["ParameterValue"] = storage[param["ParameterKey"]]
        for output in existing["Outputs"]:
            key = output["OutputKey"].replace("CheckpointBucket", "BucketName")
            if key in storage:
                output["OutputValue"] = storage[key]
    assert invoke("plan")["actions"]["foundation_stack"] == "reuse"
    assert invoke("status")["environment"]["AGENTCORE_CHECKPOINT_PREFIX"] == "org/team/"
    assert_read_only(cloud)
    assert invoke("apply")["environment"]["AGENTCORE_CHECKPOINT_BUCKET"] == "existing-bucket"
    cloud.cf.create_stack.assert_not_called()
    for call in cloud.cf.update_stack.call_args_list:
        assert call.kwargs["Tags"][0]["Value"] == owner
        assert {"ParameterKey": "BucketName", "ParameterValue": "existing-bucket"} in call.kwargs["Parameters"]


@pytest.mark.parametrize("command", ["plan", "apply", "status"])
def test_exported_credentials_take_precedence_over_project_profile(cloud, monkeypatch, command):
    Path(".env").write_text("AWS_PROFILE=personal\n")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "work")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", SECRET)
    monkeypatch.setenv("AWS_SESSION_TOKEN", SECRET)
    result = invoke(command)
    cloud.sdk.Session.assert_called_once_with(profile_name=None, region_name=None)
    assert result["profile"] == "default credential chain"
    assert invoke("plan", "--profile", "personal")["profile"] == "personal"
    cloud.sdk.Session.assert_called_with(profile_name="personal", region_name=None)


def test_web_identity_uses_sdk_chain(cloud, monkeypatch):
    Path(".env").write_text("AWS_PROFILE=personal\n")
    monkeypatch.setenv("AWS_WEB_IDENTITY_TOKEN_FILE", "/tmp/token")
    monkeypatch.setenv("AWS_ROLE_ARN", "role")
    invoke("plan")
    cloud.sdk.Session.assert_called_once_with(profile_name=None, region_name=None)


@pytest.mark.parametrize("command", ["plan", "apply"])
def test_region_missing_runtime_type_stops_before_writes(cloud, command):
    cloud.session.region_name = "eu-central-2"
    cloud.cf.describe_type.side_effect = ClientError("TypeNotFound")
    failure = invoke(command, "--region", "eu-central-2", fails=True)
    assert "eu-central-2" in failure["error"] and "AgentCore" in failure["error"]
    assert_read_only(cloud)


def test_region_permission_error_is_not_misreported_as_unsupported(cloud):
    cloud.cf.describe_type.side_effect = ClientError("AccessDenied")
    assert "AccessDenied" in invoke("apply", fails=True)["error"]
    assert_read_only(cloud)


@pytest.mark.parametrize("kind", ["foundation", "runtime"])
def test_rolled_back_creation_explains_manual_recovery(cloud, kind):
    seed(cloud)
    name = "agentos-sandbox-" + kind
    cloud.stacks[name]["StackStatus"] = "ROLLBACK_COMPLETE"
    for command in ("plan", "apply"):
        result = invoke(command, fails=True)
        assert name in result["error"] and "Delete" in result["hint"] and "apply" in result["hint"]
    assert_read_only(cloud)


def test_first_apply_explains_rollback_immediately(cloud):
    failure = WaiterError(SECRET)
    failure.last_response = {"Stacks": [{"StackStatus": "ROLLBACK_COMPLETE"}]}
    cloud.cf.get_waiter.return_value.wait.side_effect = failure
    result = invoke("apply", fails=True)
    assert "ROLLBACK_COMPLETE" in result["error"] and "Delete" in result["hint"]
    cloud.cf.delete_stack.assert_not_called()


def test_status_outside_project_identifies_missing_deployment(cloud, monkeypatch):
    Path("scripts").mkdir()
    monkeypatch.chdir("scripts")
    cloud.session.profile_name = "default"
    result = CliRunner().invoke(app, ["sandbox", "aws", "status"], env={"COLUMNS": "160"})
    assert result.exit_code == 0
    assert "No deployment" in result.output and "scripts-sandbox" in result.output
    assert ACCOUNT in result.output and REGION in result.output
    assert "default credential chain" in result.output
    cloud.cf.describe_type.assert_not_called()
    assert_read_only(cloud)
