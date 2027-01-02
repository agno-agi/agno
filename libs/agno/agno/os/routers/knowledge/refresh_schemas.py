"""Public wire types. The source and storage configuration never cross the submission boundary."""

from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from agno.knowledge.page import PageRefreshPreview, PageSyncProgress
from agno.run.base import RunStatus


class RefreshRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    reason: Optional[str] = Field(None, max_length=512)
    force: bool = Field(False, description="Allow discovery to drop below half the published page count.")
    reindex: bool = Field(False, description="Regenerate embeddings for every page. May incur additional cost.")


class RefreshReceipt(BaseModel):
    run_id: str
    knowledge_id: str
    status: RunStatus


class RefreshReport(BaseModel):
    status: Literal["unchanged", "completed", "partial"]
    discovered: int
    new: int
    changed: int
    updated: int
    removed: int
    skipped: int
    failed: int
    uncertain: int
    elapsed_seconds: float
    errors: List[str]
    failed_paths: List[str]


class RefreshRun(RefreshReceipt):
    created_at: int
    updated_at: Optional[int] = None
    progress: Optional[PageSyncProgress] = None
    report: Optional[RefreshReport] = None
    error: Optional[str] = None


class RefreshHistory(BaseModel):
    active: List[RefreshRun] = Field(default_factory=list)
    last_attempt: Optional[RefreshRun] = None
    last_success: Optional[RefreshRun] = None


class CollectionRefresh(RefreshHistory):
    source: str
    page_count: int
    actions: List[str]


class CollectionStatus(RefreshHistory):
    source: str
    page_count: Optional[int]
    actions: List[str]
    history_available: bool
    error: Optional[str] = None
    knowledge_id: str
    name: str


class RefreshPreview(PageRefreshPreview):
    model_config = ConfigDict(extra="ignore")
    knowledge_id: str
    name: str
    source: str
