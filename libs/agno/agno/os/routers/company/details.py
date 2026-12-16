"""Human-owned Company details, scoped to the configured Company database."""

from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator

from agno.company.details import _initialize_company
from agno.company.execution import _call
from agno.db.schemas.company import validate_company_details
from agno.os.auth import get_authentication_dependency
from agno.os.middleware.user_scope import get_scoped_user_id
from agno.os.routers.company.schema import MIGRATION_REQUIRED_RESPONSE
from agno.registry._reserved import MINI_AGENT_DESCRIPTION, MINI_AGENT_ID, MINI_AGENT_NAME


class MiniAgentDetails(BaseModel):
    """The built-in executor. Agent listings leave it out, so it is described here."""

    id: str = MINI_AGENT_ID
    name: str = MINI_AGENT_NAME
    description: str = MINI_AGENT_DESCRIPTION


class CompanyDetails(BaseModel):
    id: str
    name: str
    description: Optional[str] = None
    created_at: int
    updated_at: int
    mini_agent: MiniAgentDetails = Field(default_factory=MiniAgentDetails)


class CompanyDetailsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Stored as a signed 64-bit integer.
    expected_updated_at: int = Field(ge=0, le=2**63 - 1)
    name: Optional[str] = None
    description: Optional[str] = None

    @model_validator(mode="after")
    def valid_details(self) -> "CompanyDetailsUpdate":
        validate_company_details(self.model_dump(exclude_unset=True, exclude={"expected_updated_at"}))
        return self


def get_company_details_router(agent_os: Any) -> APIRouter:
    router = APIRouter(
        prefix="/company",
        responses=MIGRATION_REQUIRED_RESPONSE,
        tags=["Company"],
        dependencies=[Depends(get_scoped_user_id)],
    )
    authentication = get_authentication_dependency(agent_os.settings)

    async def read() -> Dict[str, Any]:
        if agent_os._company_db is None:
            raise HTTPException(503, "Company requires a database")
        try:
            # Reads stay read-only once the row exists. Applications without lifespan startup seed it here.
            return await _call(agent_os._company_db, "get_company") or await _initialize_company(
                agent_os._company_db, agent_os.company.name, agent_os.company.description
            )
        except NotImplementedError:
            raise HTTPException(503, "Company details not supported by the configured database")

    @router.get("/details/access")
    async def details_access(request: Request, _: bool = Depends(authentication)) -> Dict[str, bool]:
        from agno.os.authz.run_context import request_authorization

        authority = request_authorization(request)
        try:
            if authority is not None:
                await authority.arequire("company", "write")
            return {"can_edit": True}
        except PermissionError:
            return {"can_edit": False}

    @router.get("/details", response_model=CompanyDetails)
    async def get_details(_: bool = Depends(authentication)) -> Dict[str, Any]:
        return await read()

    @router.patch("/details", response_model=CompanyDetails)
    async def update_details(body: CompanyDetailsUpdate, _: bool = Depends(authentication)) -> Dict[str, Any]:
        await read()
        result = await _call(
            agent_os._company_db,
            "update_company",
            body.expected_updated_at,
            **body.model_dump(exclude_unset=True, exclude={"expected_updated_at"}),
        )
        if result is None:
            raise HTTPException(409, "Company details changed. Reload before saving your edits.")
        return result

    return router
