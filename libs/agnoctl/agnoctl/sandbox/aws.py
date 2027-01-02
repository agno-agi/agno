"""Provision a project's AgentCore sandbox with two CloudFormation stacks."""

import base64
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path
from typing import Any, Callable, Dict, Optional
from uuid import uuid4

from agnoctl.discovery import _parse_env_value
from agnoctl.errors import CLIError

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

OWNER = "agnoctl-sandbox"
LEGACY_OWNERS = {"docs-agent-sandbox", "agno-template-sandbox"}
DEFAULT_PREFIX = "agentos/checkpoints/"
Stack = Dict[str, Any]


def _project_name(root: Path) -> str:
    path = root / "pyproject.toml"
    name = root.name
    if path.is_file():
        try:
            project = tomllib.loads(path.read_text(encoding="utf-8")).get("project", {})
        except ValueError:
            raise CLIError("Cannot parse pyproject.toml.", hint="Fix the file or pass --name.") from None
        if isinstance(project, dict) and isinstance(project.get("name"), str) and project["name"]:
            name = project["name"]
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") + "-sandbox"


def _validate_bucket(name: str) -> None:
    if (
        not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", name)
        or name.startswith(("xn--", "sthree-", "amzn-s3-demo-"))
        or name.endswith(("--x-s3", "--ol-s3", "--table-s3"))
    ):
        raise CLIError("Invalid S3 bucket name.", hint="Set BUCKET_NAME or pass --bucket.")


def _check_dockerfile(root: Path) -> None:
    path = root / "Dockerfile"
    if not path.is_file():
        raise CLIError("Dockerfile not found.", hint="Run from the project root.")
    source = path.read_text(encoding="utf-8").replace("\\\n", " ")
    if not re.search(r"^\s*FROM\s+(?:--platform=\S+\s+)?\S+\s+AS\s+sandbox\s*$", source, re.I | re.M):
        raise CLIError("Dockerfile must include a sandbox build target.", hint="Add a FROM ... AS sandbox stage.")


@dataclass(frozen=True)
class SandboxConfig:
    root: Path
    profile: Optional[str]
    region: Optional[str]
    name: str
    bucket: Optional[str]
    prefix: str

    @classmethod
    def resolve(
        cls,
        profile: Optional[str] = None,
        region: Optional[str] = None,
        name: Optional[str] = None,
        bucket: Optional[str] = None,
        checkpoint_prefix: Optional[str] = None,
    ) -> "SandboxConfig":
        root = Path.cwd()

        try:
            env = (root / ".env").read_text(encoding="utf-8-sig")
        except FileNotFoundError:
            env = ""
        except (OSError, UnicodeError):
            raise CLIError("Cannot read .env.", hint="Check permissions and save it as UTF-8.") from None

        def setting(override: Optional[str], *keys: str) -> Optional[str]:
            if override is not None:
                if not override.strip():
                    raise CLIError(f"Empty override for {keys[0]}.", hint="Supply a value or omit the option.")
                return override
            for key in keys:
                if os.getenv(key):
                    return os.environ[key]
            for key in keys:
                value = _parse_env_value(env, key)
                if value:
                    return value
            return None

        # Passing profile_name explicitly disables boto3's environment credential provider.
        if profile is not None or not (os.getenv("AWS_ACCESS_KEY_ID") or os.getenv("AWS_WEB_IDENTITY_TOKEN_FILE")):
            profile = setting(profile, "AWS_PROFILE", "AWS_DEFAULT_PROFILE")
        region = setting(region, "AWS_REGION", "AWS_DEFAULT_REGION")
        name = setting(name, "DEPLOYMENT_NAME") or _project_name(root)
        bucket = setting(bucket, "BUCKET_NAME")
        prefix = setting(checkpoint_prefix, "CHECKPOINT_PREFIX") or DEFAULT_PREFIX
        if region and not re.fullmatch(r"[a-z]{2}(?:-[a-z]+)+-[0-9]+", region):
            raise CLIError("Invalid AWS region.", hint="Set AWS_REGION or pass --region.")
        # Existing deployments may have a single-letter name or a trailing hyphen.
        if not re.fullmatch(r"[a-z][a-z0-9-]{0,31}", name):
            raise CLIError(
                "Invalid deployment name.",
                hint="Pass --name with 2–32 lowercase letters, digits or hyphens, starting with a letter.",
            )
        return cls(root, profile, region, name, bucket, prefix)

    def check_project(self) -> None:
        if "--" in self.name:
            raise CLIError(
                "Invalid deployment name.", hint="AgentCore does not allow consecutive hyphens in image names."
            )
        _check_dockerfile(self.root)
        if self.bucket:
            _validate_bucket(self.bucket)
        # The checkpoint store strips trailing slashes and adds one back. IAM must grant the same path.
        if self.prefix.endswith("//") or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_/-]*/", self.prefix):
            raise CLIError(
                "Invalid CHECKPOINT_PREFIX.", hint="End the path with a single '/', e.g. agentos/checkpoints/."
            )


def _template(kind: str) -> str:
    return files("agnoctl.sandbox").joinpath(kind + ".yaml").read_text(encoding="utf-8")


def _outputs(stack: Stack) -> Dict[str, str]:
    return {o["OutputKey"]: o["OutputValue"] for o in stack.get("Outputs", [])}


def _parameters(stack: Stack) -> Dict[str, str]:
    return {p["ParameterKey"]: p["ParameterValue"] for p in stack.get("Parameters", [])}


def _owner(stack: Stack) -> Optional[str]:
    return next((tag["Value"] for tag in stack.get("Tags", []) if tag["Key"] == "ManagedBy"), None)


def _rollback_error(name: str) -> CLIError:
    return CLIError(
        f"{name} is ROLLBACK_COMPLETE.",
        hint="Check the failed creation in CloudFormation events. Delete the failed stack, fix the cause, then run apply again.",
    )


def _docker(*args: str, password: Optional[str] = None) -> None:
    # Never relay subprocess output. Login diagnostics and build logs can contain secrets.
    try:
        result = subprocess.run(
            ["docker", *args],
            input=password,
            text=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except OSError:
        raise CLIError("Could not run Docker.", hint="Install Docker and make sure it is running.") from None
    if result.returncode:
        hint = {
            "info": "Make sure the Docker daemon is running.",
            "build": "To see build logs locally, run docker build --platform linux/arm64 --load --target sandbox .",
            "image": "Use a Docker builder that can load the image into the local image store.",
            "login": "Check Docker credential storage and ECR access.",
            "push": "Check network access and permission to push to ECR.",
        }[args[0]]
        raise CLIError(f"Docker {args[0]} failed (exit {result.returncode}).", hint=hint)


class SandboxDeployment:
    def __init__(self, config: SandboxConfig, session: Any, progress: Callable[[str], None]):
        self.config = config
        self.progress = progress
        self.region = session.region_name or "us-east-1"
        self.profile = config.profile or "default credential chain"
        self.account = session.client("sts", region_name=self.region).get_caller_identity()["Account"]
        self.bucket = config.bucket or f"{config.name}-{self.account}-{self.region}"
        self.runtime_name = config.name.replace("-", "_")
        self.session = session
        self.cf = session.client("cloudformation", region_name=self.region)
        self.control = session.client("bedrock-agentcore-control", region_name=self.region)
        self.parameters = {
            "foundation": {"BucketName": self.bucket, "RepositoryName": config.name, "RuntimeName": self.runtime_name},
            "runtime": {"BucketName": self.bucket, "CheckpointPrefix": config.prefix, "RuntimeName": self.runtime_name},
        }

    def _stack(self, kind: str) -> Stack:
        from botocore.exceptions import ClientError

        name = f"{self.config.name}-{kind}"
        try:
            stack = self.cf.describe_stacks(StackName=name)["Stacks"][0]
        except ClientError as error:
            details = error.response["Error"]
            if details["Code"] == "ValidationError" and "does not exist" in details["Message"]:
                return {}
            raise
        if _owner(stack) not in LEGACY_OWNERS | {OWNER}:
            raise CLIError(f"Refusing to use unrelated stack {name}.", hint="Check ManagedBy or choose another --name.")
        return stack

    def _inspect(self) -> Dict[str, Stack]:
        stacks = {kind: self._stack(kind) for kind in self.parameters}
        if len({_owner(s) for s in stacks.values() if s}) > 1:
            raise CLIError("The foundation and runtime stacks have different owners.")
        return stacks

    def _preflight(self) -> Dict[str, Stack]:
        from botocore.exceptions import ClientError

        stacks = self._check_stacks()
        if not stacks["runtime"]:
            # Check the regional registry before creating storage or pushing an image.
            try:
                self.cf.describe_type(Type="RESOURCE", TypeName="AWS::BedrockAgentCore::Runtime")
            except ClientError as error:
                if error.response["Error"]["Code"] not in {"TypeNotFound", "TypeNotFoundException"}:
                    raise
                raise CLIError(
                    f"CloudFormation cannot provision AgentCore runtimes in {self.region}.",
                    hint="Choose a supported AWS region with --region.",
                ) from None
        return stacks

    def _check_stacks(self) -> Dict[str, Stack]:
        if not self.config.bucket:
            _validate_bucket(self.bucket)
        stacks = self._inspect()
        if not any(stacks.values()) and (len(self.config.name) < 2 or self.config.name.endswith("-")):
            raise CLIError(
                "Invalid deployment name.", hint="Use at least two characters and end with a letter or digit."
            )
        for kind, stack in stacks.items():
            if not stack:
                continue
            state = stack["StackStatus"]
            if state == "ROLLBACK_COMPLETE":
                raise _rollback_error(stack["StackName"])
            if state not in {"CREATE_COMPLETE", "UPDATE_COMPLETE", "UPDATE_ROLLBACK_COMPLETE"}:
                raise CLIError(
                    f"{stack['StackName']} is {state}.", hint="Inspect CloudFormation events before retrying."
                )
            existing = _parameters(stack)
            for key, value in self.parameters[kind].items():
                if existing.get(key) != value:
                    raise CLIError(
                        f"Changing {key} requires a migration.", hint="Keep the deployed value or use a new --name."
                    )
        return stacks

    def _summary(self, stacks: Dict[str, Stack]) -> Dict[str, Any]:
        return {
            "profile": self.profile,
            "account": self.account,
            "region": self.region,
            "deployment": self.config.name,
            "stacks": {kind: stack.get("StackStatus", "NOT_CREATED") for kind, stack in stacks.items()},
        }

    def plan(self) -> Dict[str, Any]:
        stacks = self._preflight()
        storage = "create"
        if stacks["foundation"]:
            deployed = self.cf.get_template(StackName=stacks["foundation"]["StackId"], TemplateStage="Original")[
                "TemplateBody"
            ]
            storage = (
                "reuse"
                if isinstance(deployed, str) and deployed.strip() == _template("foundation").strip()
                else "update"
            )
        # Each apply publishes a fresh image, even when the runtime template matches.
        runtime = "update" if stacks["runtime"] else "create"
        return {
            **self._summary(stacks),
            "bucket": self.bucket,
            "checkpoint_prefix": self.config.prefix,
            "repository": self.config.name,
            "runtime_name": self.runtime_name,
            "actions": {
                "foundation_stack": storage,
                "ecr_repository": storage,
                "checkpoint_bucket": storage,
                "execution_role": storage,
                "sandbox_image": "build and push linux/arm64",
                "runtime_stack": runtime,
                "agentcore_runtime": runtime,
                "application_user": "reuse" if stacks["runtime"] else "create",
            },
        }

    def _deploy(self, kind: str, existing: Stack, owner: str, **extra: str) -> Stack:
        from botocore.exceptions import ClientError, WaiterError

        name = f"{self.config.name}-{kind}"
        request = {
            "StackName": existing["StackId"] if existing else name,
            "TemplateBody": _template(kind),
            "Parameters": [
                {"ParameterKey": k, "ParameterValue": v} for k, v in {**self.parameters[kind], **extra}.items()
            ],
            "Capabilities": ["CAPABILITY_IAM"],
            "Tags": existing["Tags"] if existing else [{"Key": "ManagedBy", "Value": owner}],
        }
        if existing:
            try:
                self.cf.update_stack(**request)
            except ClientError as error:
                details = error.response["Error"]
                if details["Code"] == "ValidationError" and "No updates are to be performed" in details["Message"]:
                    return existing
                raise
            waiter = self.cf.get_waiter("stack_update_complete")
        else:
            # A failed initial create should release the bucket and repository names.
            self.cf.create_stack(**request, RetainExceptOnCreate=True)
            waiter = self.cf.get_waiter("stack_create_complete")
        try:
            waiter.wait(StackName=request["StackName"], WaiterConfig={"Delay": 5, "MaxAttempts": 240})
        except WaiterError as error:
            failed = error.last_response.get("Stacks", [])
            if failed and failed[0]["StackStatus"] == "ROLLBACK_COMPLETE":
                raise _rollback_error(name) from None
            raise CLIError(
                f"{name} did not complete.", hint="Inspect its CloudFormation events before retrying."
            ) from None
        return self._stack(kind)

    def _publish(self, repository: str) -> str:
        domain = "amazonaws.com.cn" if self.region.startswith("cn-") else "amazonaws.com"
        registry = f"{self.account}.dkr.ecr.{self.region}.{domain}"
        if repository != f"{registry}/{self.config.name}":
            raise CLIError("Unexpected ECR repository URI in foundation outputs.")
        image = f"{repository}:build-{uuid4().hex[:12]}"
        _docker(
            "build", "--platform", "linux/arm64", "--load", "--target", "sandbox", "--tag", image, str(self.config.root)
        )
        _docker("image", "inspect", image)
        ecr = self.session.client("ecr", region_name=self.region)
        try:
            token = ecr.get_authorization_token()["authorizationData"][0]["authorizationToken"]
            username, password = base64.b64decode(token, validate=True).decode().split(":", 1)
            if username != "AWS" or not password:
                raise ValueError
        except (KeyError, IndexError, ValueError):
            raise CLIError("Invalid ECR authorization response.") from None
        _docker("login", "--username", username, "--password-stdin", registry, password=password)
        _docker("push", image)
        return image

    def _states(self, runtime_id: str, target_version: Optional[str]) -> Dict[str, Any]:
        from botocore.exceptions import ClientError

        runtime: Dict[str, Any] = {}
        endpoint: Dict[str, Any] = {}
        try:
            runtime = self.control.get_agent_runtime(agentRuntimeId=runtime_id)
            endpoint = self.control.get_agent_runtime_endpoint(agentRuntimeId=runtime_id, endpointName="DEFAULT")
        except ClientError as error:
            if error.response["Error"]["Code"] != "ResourceNotFoundException":
                raise

        # Both reads can still describe the previous READY version after an update.
        # Legacy stacks have no version output until the first agnoctl apply.
        version = runtime.get("agentRuntimeVersion")
        live = endpoint.get("liveVersion")
        return {
            "runtime": runtime.get("status", "NOT_CREATED"),
            "endpoint": endpoint.get("status", "NOT_CREATED"),
            "runtime_version": version,
            "endpoint_version": live,
            "ready": runtime.get("status") == endpoint.get("status") == "READY"
            and version is not None
            and live == version
            and (target_version is None or version == target_version),
        }

    def _wait(self, runtime_id: str, target_version: str) -> Dict[str, Any]:
        deadline = time.monotonic() + 1200
        while time.monotonic() < deadline:
            states = self._states(runtime_id, target_version)
            if states["ready"]:
                return states
            if any("FAILED" in state or state.startswith("DELET") for state in (states["runtime"], states["endpoint"])):
                raise CLIError(
                    f"AgentCore runtime is {states['runtime']}, endpoint is {states['endpoint']}.",
                    hint="Inspect the runtime in AWS.",
                )
            time.sleep(10)
        raise CLIError(
            "Timed out waiting for AgentCore.", hint="Run agno sandbox aws status to inspect the deployment."
        )

    def apply(self) -> Dict[str, Any]:
        stacks = self._preflight()
        owner = _owner(stacks["foundation"] or stacks["runtime"]) or OWNER
        _docker("info")
        self.progress("1. Create or update image and checkpoint storage")
        stacks["foundation"] = self._deploy("foundation", stacks["foundation"], owner)
        foundation = _outputs(stacks["foundation"])
        if not foundation.get("RepositoryUri") or not foundation.get("ExecutionRoleArn"):
            raise CLIError("Missing foundation stack outputs. Inspect the stack in CloudFormation.")
        self.progress("2. Build and publish the sandbox image")
        image = self._publish(foundation["RepositoryUri"])
        self.progress("3. Create or update the AgentCore runtime")
        # A build can take minutes. Recheck ownership and parameters before updating the runtime.
        latest = self._check_stacks()
        if any(latest[k].get("StackId") != stacks[k].get("StackId") for k in stacks):
            raise CLIError("Stacks changed during the build.", hint="Run agno sandbox aws plan again.")
        stacks["runtime"] = self._deploy(
            "runtime", latest["runtime"], owner, ImageUri=image, ExecutionRoleArn=foundation["ExecutionRoleArn"]
        )
        if _parameters(stacks["runtime"]).get("ImageUri") != image:
            raise CLIError("The runtime stack does not reference the image just published. Check CloudFormation.")
        self.progress("4. Wait for the AgentCore runtime and DEFAULT endpoint")
        return self._connection(stacks, wait=True)

    def status(self) -> Dict[str, Any]:
        return self._connection(self._inspect())

    def _connection(self, stacks: Dict[str, Stack], wait: bool = False) -> Dict[str, Any]:
        outputs = _outputs(stacks["runtime"])
        runtime_id = outputs.get("RuntimeId")
        target_version = outputs.get("RuntimeVersion")
        env = {}
        if all(outputs.get(k) for k in ("RuntimeArn", "CheckpointBucket", "CheckpointPrefix")):
            env = {
                "SANDBOX_PROVIDER": "agentcore",
                "AWS_REGION": self.region,
                "AGENTCORE_RUNTIME_ARN": outputs["RuntimeArn"],
                "AGENTCORE_CHECKPOINT_BUCKET": outputs["CheckpointBucket"],
                "AGENTCORE_CHECKPOINT_PREFIX": outputs["CheckpointPrefix"],
            }
        if wait:
            if not (env and runtime_id and target_version and outputs.get("ApplicationUser")):
                raise CLIError("Missing runtime stack outputs. Inspect the stack in CloudFormation.")
            states = self._wait(runtime_id, target_version)
        elif runtime_id:
            states = self._states(runtime_id, target_version)
        else:
            states = {
                "runtime": "NOT_CREATED",
                "endpoint": "NOT_CREATED",
                "runtime_version": None,
                "endpoint_version": None,
                "ready": False,
            }
        return {
            **self._summary(stacks),
            **states,
            "application_user": outputs.get("ApplicationUser"),
            "environment": env,
        }
