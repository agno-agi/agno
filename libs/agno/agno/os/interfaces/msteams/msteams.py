from typing import List, Optional, Union

from fastapi.routing import APIRouter

from agno.agent import Agent, RemoteAgent
from agno.os.interfaces.base import BaseInterface
from agno.os.interfaces.msteams.helpers import MSTeamsConfig
from agno.os.interfaces.msteams.router import attach_routes
from agno.os.interfaces.msteams.state import MSTeamsState
from agno.team import RemoteTeam, Team
from agno.workflow import RemoteWorkflow, Workflow


class MSTeams(BaseInterface):
    type = "msteams"

    # Verifies the Bot Framework JWT in its router, so it is excluded from the
    # central auth layer.
    authenticates_own_requests = True

    agent: Optional[Union[Agent, RemoteAgent]]
    router: APIRouter

    def __init__(
        self,
        agent: Optional[Union[Agent, RemoteAgent]] = None,
        team: Optional[Union[Team, RemoteTeam]] = None,
        workflow: Optional[Union[Workflow, RemoteWorkflow]] = None,
        prefix: str = "/msteams",
        tags: Optional[List[str]] = None,
        show_reasoning: bool = False,
        streaming: bool = True,
        app_id: Optional[str] = None,
        app_password: Optional[str] = None,
        tenant_id: Optional[str] = None,
        request_timeout: int = 30,
        max_file_size: int = 1_073_741_824,  # 1GB
        authorize_senders: bool = True,
        resolve_user_identity: bool = False,
        hitl_cards: bool = True,
    ):
        """
        Initialize the Microsoft Teams interface.

        Args:
            agent: The agent to expose via Microsoft Teams
            team: The team to expose via Microsoft Teams
            workflow: The workflow to expose via Microsoft Teams
            prefix: Custom prefix for the router (e.g., "/msteams/v1", defaults to "/msteams")
            tags: Custom tags for the router (defaults to ["Microsoft Teams"])
            show_reasoning: Send the run's reasoning before the final reply
            streaming: Stream the reply as it is generated
            app_id: The bot's app ID (defaults to MICROSOFT_APP_ID)
            app_password: The bot's client secret (defaults to MICROSOFT_APP_PASSWORD)
            tenant_id: The bot's Entra tenant ID (defaults to MICROSOFT_APP_TENANT_ID)
            request_timeout: Seconds to wait for each request to Teams
            max_file_size: Largest attached file downloaded, in bytes
            authorize_senders: Run each message as its sender's own user, checked against the user directory and roles
            resolve_user_identity: Use the sender's Microsoft sign-in name (UPN) as the run's user_id
            hitl_cards: Show paused runs as a card the requester answers in Teams
        """
        self.agent = agent
        self.team = team
        self.workflow = workflow
        self.prefix = prefix
        self.tags = tags or ["Microsoft Teams"]
        self.show_reasoning = show_reasoning
        self.streaming = streaming
        self.app_id = app_id
        self.app_password = app_password
        self.tenant_id = tenant_id
        self.request_timeout = request_timeout
        self.max_file_size = max_file_size
        self.authorize_senders = authorize_senders
        self.resolve_user_identity = resolve_user_identity
        self.hitl_cards = hitl_cards
        # Built once and shared with the router: the cached bot access token
        # lives on it, so a per-call config would re-authenticate every time.
        self._config: Optional[MSTeamsConfig] = None
        # Kept here, so routes built again (an AgentOS resync) keep the chats' turns and the messages seen
        self._state = MSTeamsState()

        if not (self.agent or self.team or self.workflow):
            raise ValueError("MSTeams requires an agent, team, or workflow")

    def _get_config(self) -> MSTeamsConfig:
        if self._config is None:
            self._config = MSTeamsConfig.init(
                app_id=self.app_id,
                app_password=self.app_password,
                tenant_id=self.tenant_id,
                request_timeout=self.request_timeout,
            )
        return self._config

    def get_router(self) -> APIRouter:
        self.router = APIRouter(prefix=self.prefix, tags=self.tags)  # type: ignore

        self.router = attach_routes(
            router=self.router,
            agent=self.agent,
            team=self.team,
            workflow=self.workflow,
            show_reasoning=self.show_reasoning,
            streaming=self.streaming,
            config=self._get_config(),
            max_file_size=self.max_file_size,
            authorize_senders=self.authorize_senders,
            resolve_user_identity=self.resolve_user_identity,
            state=self._state,
            hitl_cards=self.hitl_cards,
        )

        return self.router
