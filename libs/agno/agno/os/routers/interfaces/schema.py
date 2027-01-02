"""Request and response models of the /interfaces API. No response has a field for a token or a secret."""

from typing import Any, Dict, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from agno.os.interfaces.managed import InterfaceConfig, InterfaceStatus, SlackInterfacePreferences

_NAME = "Display name. The Slack setup also gives it to the app and its bot, cut to 35 characters"


class InterfaceCreate(InterfaceConfig):
    name: str = Field(..., min_length=1, max_length=100, description=_NAME)


class InterfaceUpdate(BaseModel):
    """A field left out keeps its value. Naming an agent, team or workflow replaces the current target."""

    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = Field(None, min_length=1, max_length=100, description=_NAME)
    agent_id: Optional[str] = None
    team_id: Optional[str] = None
    workflow_id: Optional[str] = None
    enabled: Optional[bool] = Field(None, description="A disabled interface keeps its credentials and answers nobody")
    preferences: Optional[SlackInterfacePreferences] = Field(None, description="Only the preferences to change")


class SlackSetupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    configuration_token: Optional[SecretStr] = Field(
        None,
        description="A Slack app configuration token, from https://api.slack.com/apps. It is used for this request "
        "and never stored. Leave it out to get a new install link for an app that already exists.",
    )


class SlackSetupResponse(BaseModel):
    app_id: str
    authorize_url: str = Field(..., description="Open it in a browser to install the app. It works for 15 minutes")


class SlackManifestResponse(BaseModel):
    manifest: Dict[str, Any]
    create_app_url: str = Field(..., description="Opens Slack's app creation page with the manifest filled in")


class SlackCredentials(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    bot_token: SecretStr = Field(..., min_length=1, description="Bot User OAuth Token, from OAuth & Permissions")
    signing_secret: SecretStr = Field(..., min_length=1, description="Signing Secret, from Basic Information")


class SlackWorkspace(BaseModel):
    app_id: Optional[str] = None
    workspace_id: Optional[str] = None
    workspace_name: Optional[str] = None
    bot_user_id: Optional[str] = None


class ManagedInterfaceResponse(BaseModel):
    id: str
    name: Optional[str] = None
    platform: Literal["slack"] = "slack"
    agent_id: Optional[str] = None
    team_id: Optional[str] = None
    workflow_id: Optional[str] = None
    enabled: bool = True
    preferences: Optional[SlackInterfacePreferences] = None
    status: InterfaceStatus
    status_detail: Optional[str] = Field(None, description="What is wrong when the status is error")
    workspace: Optional[SlackWorkspace] = Field(
        None, description="The Slack app, and once that is installed its workspace"
    )
    created_at: int
    updated_at: Optional[int] = None
