import copy
import json
import logging
import math
from pathlib import PurePath
from typing import Any, Dict, List, Optional, Union
from urllib.parse import urlparse

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Path, Query, Request, UploadFile

from agno.db.base import AsyncBaseDb
from agno.exceptions import AgnoError
from agno.knowledge.chunking.strategy import ChunkingStrategyType
from agno.knowledge.content import Content, FileData
from agno.knowledge.embedder.base import Embedder
from agno.knowledge.knowledge import Knowledge
from agno.knowledge.reader import ReaderFactory
from agno.knowledge.reader.base import Reader
from agno.knowledge.reader.utils.urls import is_sitemap_url
from agno.knowledge.remote_content.s3 import S3Config
from agno.knowledge.utils import (
    _is_managed_page,
    get_agno_metadata,
    get_all_chunkers_info,
    get_content_types_to_readers_mapping,
    get_read_time_availability,
    get_readers_availability,
    get_unavailable_chunkers_info,
    strip_agno_metadata,
)
from agno.os.auth import get_auth_token_from_request, get_authentication_dependency
from agno.os.middleware.user_scope import get_scoped_user_id
from agno.os.routers.knowledge.schemas import (
    ChunkerSchema,
    ConfigResponseSchema,
    ContentResponseSchema,
    ContentStatus,
    ContentStatusResponse,
    ContentUpdateSchema,
    ReaderSchema,
    RemoteContentSourceSchema,
    SourceFileSchema,
    SourceFilesResponseSchema,
    SourceFolderSchema,
    UnavailableChunkerSchema,
    UnavailableReaderSchema,
    VectorDbSchema,
    VectorSearchRequestSchema,
    VectorSearchResult,
)
from agno.os.schema import (
    BadRequestResponse,
    InternalServerErrorResponse,
    NotFoundResponse,
    PaginatedResponse,
    PaginationInfo,
    SortOrder,
    UnauthenticatedResponse,
    ValidationErrorResponse,
)
from agno.os.settings import AgnoAPISettings
from agno.os.utils import AgnoHTTPException, get_knowledge_instance
from agno.remote.base import RemoteKnowledge
from agno.utils.log import log_debug, log_error, log_info
from agno.utils.string import generate_id

logger = logging.getLogger(__name__)


def get_knowledge_router(
    knowledge_instances: List[Union[Knowledge, RemoteKnowledge]],
    settings: AgnoAPISettings = AgnoAPISettings(),
    *,
    agent_os: Any = None,
) -> APIRouter:
    """Create knowledge router with comprehensive OpenAPI documentation for content management endpoints."""
    router = APIRouter(
        dependencies=[Depends(get_authentication_dependency(settings))],
        tags=["Knowledge"],
        responses={
            400: {"description": "Bad Request", "model": BadRequestResponse},
            401: {"description": "Unauthorized", "model": UnauthenticatedResponse},
            404: {"description": "Not Found", "model": NotFoundResponse},
            422: {"description": "Validation Error", "model": ValidationErrorResponse},
            500: {"description": "Internal Server Error", "model": InternalServerErrorResponse},
            503: {"description": "No knowledge base is configured on this AgentOS"},
        },
    )
    attach_routes(router=router, knowledge_instances=knowledge_instances, agent_os=agent_os)
    if agent_os is not None:
        from agno.os.routers.knowledge.refresh import _attach_refresh

        _attach_refresh(router, agent_os)
    return router


def _require_mutable_content(knowledge: Union[Knowledge, RemoteKnowledge], content: Optional[Content] = None) -> None:
    # Upload jobs call loaders directly, bypassing Knowledge.insert's page guard.
    if (isinstance(knowledge, Knowledge) and knowledge.page_store is not None) or (
        content is not None and _is_managed_page(content.file_type, content.metadata)
    ):
        raise HTTPException(status_code=400, detail="Managed pages can only be changed through page synchronization.")


def attach_routes(
    router: APIRouter, knowledge_instances: List[Union[Knowledge, RemoteKnowledge]], agent_os: Any = None
) -> APIRouter:
    # Register the literal sources suffix before content/{content_id} and
    # refresh/{run_id}. Both "content" and "refresh" are valid collection IDs.
    @router.get(
        "/knowledge/{knowledge_id}/sources",
        response_model=List[RemoteContentSourceSchema],
        status_code=200,
        operation_id="list_content_sources",
        summary="List Content Sources",
        description="List all registered content sources (S3, GCS, SharePoint, GitHub) for the knowledge base.",
        responses={
            200: {
                "description": "Content sources retrieved successfully",
                "content": {
                    "application/json": {
                        "example": [
                            {
                                "id": "company-s3",
                                "name": "Company Documents",
                                "type": "s3",
                                "prefix": "documents/",
                            }
                        ]
                    }
                },
            },
            404: {"description": "Knowledge base not found", "model": NotFoundResponse},
        },
    )
    async def list_sources(
        request: Request,
        knowledge_id: str = Path(..., description="ID of the knowledge base"),
        db_id: Optional[str] = Query(default=None, description="The ID of the database to use"),
    ) -> List[RemoteContentSourceSchema]:
        knowledge = get_knowledge_instance(knowledge_instances, db_id, knowledge_id)

        if isinstance(knowledge, RemoteKnowledge):
            raise HTTPException(status_code=501, detail="Source listing not yet supported for RemoteKnowledge")

        if not hasattr(knowledge, "_get_remote_configs") or not callable(knowledge._get_remote_configs):
            return []

        remote_configs = knowledge._get_remote_configs()
        if not remote_configs:
            return []

        return [
            RemoteContentSourceSchema(
                id=config.id,
                name=config.name,
                type=config.__class__.__name__.replace("Config", "").lower(),
                metadata=config.metadata,
                prefix=getattr(config, "prefix", None),
            )
            for config in remote_configs
        ]

    @router.post(
        "/knowledge/content",
        response_model=ContentResponseSchema,
        status_code=202,
        operation_id="upload_content",
        summary="Upload Content",
        description=(
            "Upload content to the knowledge base. Supports file uploads, text content, or URLs. "
            "Content is processed asynchronously in the background. Supports custom readers and chunking strategies."
        ),
        responses={
            202: {
                "description": "Content upload accepted for processing",
                "content": {
                    "application/json": {
                        "example": {
                            "id": "content-123",
                            "name": "example-document.pdf",
                            "description": "Sample document for processing",
                            "metadata": {"category": "documentation", "priority": "high"},
                            "status": "processing",
                        }
                    }
                },
            },
            400: {
                "description": "Invalid request - malformed metadata or missing content",
                "model": BadRequestResponse,
            },
            422: {"description": "Validation error in form data", "model": ValidationErrorResponse},
        },
    )
    async def upload_content(
        request: Request,
        background_tasks: BackgroundTasks,
        name: Optional[str] = Form(None, description="Content name (auto-generated from file/URL if not provided)"),
        description: Optional[str] = Form(None, description="Content description for context"),
        url: Optional[str] = Form(
            None, description="Single URL string, optionally JSON encoded. Submit multiple URLs in separate requests."
        ),
        metadata: Optional[str] = Form(None, description="JSON metadata object for additional content properties"),
        file: Optional[UploadFile] = File(None, description="File to upload for processing"),
        text_content: Optional[str] = Form(None, description="Raw text content to process"),
        reader_id: Optional[str] = Form(None, description="ID of the reader to use for content processing"),
        chunker: Optional[str] = Form(None, description="Chunking strategy to apply during processing"),
        chunk_size: Optional[int] = Form(None, description="Chunk size to use for processing"),
        chunk_overlap: Optional[int] = Form(None, description="Chunk overlap to use for processing"),
        db_id: Optional[str] = Query(default=None, description="Database ID to use for content storage"),
        knowledge_id: Optional[str] = Query(default=None, description="Knowledge base ID to upload to"),
    ):
        knowledge = get_knowledge_instance(knowledge_instances, db_id, knowledge_id)
        _require_mutable_content(knowledge)

        parsed_metadata = None
        if metadata:
            try:
                parsed_metadata = json.loads(metadata)
            except json.JSONDecodeError:
                # If it's not valid JSON, treat as a simple key-value pair
                parsed_metadata = {"value": metadata} if metadata != "string" else None

        if isinstance(knowledge, RemoteKnowledge):
            auth_token = get_auth_token_from_request(request)
            headers = {"Authorization": f"Bearer {auth_token}"} if auth_token else None
            return await knowledge.upload_content(
                name=name,
                description=description,
                url=url,
                metadata=parsed_metadata,
                file=file,
                text_content=text_content,
                reader_id=reader_id,
                chunker=chunker,
                chunk_size=chunk_size,
                chunk_overlap=chunk_overlap,
                headers=headers,
            )

        if file:
            content_bytes = await file.read()
        elif text_content:
            content_bytes = text_content.encode("utf-8")
        else:
            content_bytes = None

        parsed_urls = None
        if url and url.strip():
            try:
                parsed_urls = json.loads(url)
                log_debug(f"Parsed URLs: {parsed_urls}")
            except json.JSONDecodeError:
                # If it's not valid JSON, treat as a single URL string
                parsed_urls = url

            if not isinstance(parsed_urls, str) or not parsed_urls.strip():
                raise HTTPException(
                    status_code=400,
                    detail="URL must be a single non-empty string; submit each URL separately.",
                )

        # # Parse metadata with proper error handling
        parsed_metadata = None
        if metadata:
            try:
                parsed_metadata = json.loads(metadata)
            except json.JSONDecodeError:
                # If it's not valid JSON, treat as a simple key-value pair
                parsed_metadata = {"value": metadata}

        if text_content:
            file_data = FileData(
                content=content_bytes,
                type="manual",
            )
        elif file:
            file_data = FileData(
                content=content_bytes,
                type=file.content_type if file.content_type else None,
                filename=file.filename,
                size=file.size,
            )
        else:
            file_data = None

        if not file and not text_content and not parsed_urls:
            raise HTTPException(status_code=400, detail="Provide a file, text_content, or URL to upload.")

        if not name:
            if file and file.filename:
                name = file.filename
            elif url:
                name = parsed_urls

        # Pin the owner now: the background task runs after the response, with no ``request`` to read.
        scoped_user_id = get_scoped_user_id(request)

        content = Content(
            name=name,
            description=description,
            url=parsed_urls,
            metadata=parsed_metadata,
            file_data=file_data,
            size=file.size if file else None if text_content else None,
            user_id=scoped_user_id,
        )
        content_hash = await knowledge._ainsert_hash(content)
        content.content_hash = content_hash
        content.id = generate_id(content_hash)

        background_tasks.add_task(process_content, knowledge, content, reader_id, chunker, chunk_size, chunk_overlap)

        response = ContentResponseSchema(
            id=content.id,
            name=name,
            description=description,
            metadata=parsed_metadata,
            status=ContentStatus.PROCESSING,
        )
        return response

    @router.post(
        "/knowledge/remote-content",
        response_model=ContentResponseSchema,
        status_code=202,
        operation_id="upload_remote_content",
        summary="Upload Remote Content",
        description=(
            "Upload content from a remote source (S3, GCS, SharePoint, GitHub) to the knowledge base. "
            "Content is processed asynchronously in the background. "
        ),
        responses={
            202: {
                "description": "Remote content upload accepted for processing",
                "content": {
                    "application/json": {
                        "example": {
                            "id": "content-456",
                            "name": "reports/q1-2024.pdf",
                            "description": "Q1 Report from S3",
                            "metadata": {"source": "s3-docs"},
                            "status": "processing",
                        }
                    }
                },
            },
            400: {
                "description": "Invalid request - unknown config or missing path",
                "model": BadRequestResponse,
            },
            422: {"description": "Validation error in request body", "model": ValidationErrorResponse},
        },
    )
    async def upload_remote_content(
        request: Request,
        background_tasks: BackgroundTasks,
        config_id: str = Form(..., description="ID of the configured remote content source (from /knowledge/config)"),
        path: str = Form(..., description="Path to file or folder in the remote source"),
        source_params: Optional[str] = Form(
            None,
            description=(
                "JSON object of per-request parameters forwarded to the source's factory. "
                "Used for provider-specific routing that shouldn't be baked into the config. "
                "Currently supported keys: GitHub accepts 'repo' ('owner/repo'), letting one "
                "configured GitHub source serve multiple repositories the credentials can access."
            ),
        ),
        name: Optional[str] = Form(None, description="Content name (auto-generated if not provided)"),
        description: Optional[str] = Form(None, description="Content description"),
        metadata: Optional[str] = Form(None, description="JSON metadata object"),
        reader_id: Optional[str] = Form(None, description="ID of the reader to use for processing"),
        chunker: Optional[str] = Form(None, description="Chunking strategy to apply"),
        chunk_size: Optional[int] = Form(None, description="Chunk size for processing"),
        chunk_overlap: Optional[int] = Form(None, description="Chunk overlap for processing"),
        db_id: Optional[str] = Query(default=None, description="Database ID to use for content storage"),
        knowledge_id: Optional[str] = Query(default=None, description="Knowledge base ID to upload to"),
    ):
        knowledge = get_knowledge_instance(knowledge_instances, db_id, knowledge_id)
        _require_mutable_content(knowledge)

        if isinstance(knowledge, RemoteKnowledge):
            # TODO: Forward to remote knowledge instance
            raise HTTPException(status_code=501, detail="Remote content upload not yet supported for RemoteKnowledge")

        # Validate that the config_id exists in configured sources
        config = knowledge._get_remote_config_by_id(config_id)
        if config is None:
            raise HTTPException(
                status_code=400,
                detail=f"Unknown content source: {config_id}. Check /knowledge/config for available sources.",
            )

        # Parse metadata if provided
        parsed_metadata = None
        if metadata:
            try:
                parsed_metadata = json.loads(metadata)
            except json.JSONDecodeError:
                parsed_metadata = {"value": metadata}

        # Parse and validate source_params. Keys are allowlisted per provider
        # so we never spread raw user input into a config's factory method.
        from agno.knowledge.remote_content.github import GitHubConfig

        allowed_source_params: Dict[type, set] = {
            GitHubConfig: {"repo"},
        }

        parsed_source_params: Dict[str, Any] = {}
        if source_params:
            try:
                decoded = json.loads(source_params)
            except json.JSONDecodeError:
                raise HTTPException(status_code=400, detail="source_params must be a valid JSON object")
            if not isinstance(decoded, dict):
                raise HTTPException(status_code=400, detail="source_params must be a JSON object")
            parsed_source_params = decoded

        allowed = allowed_source_params.get(type(config), set())
        if parsed_source_params:
            if not allowed:
                raise HTTPException(
                    status_code=400,
                    detail=f"Source type '{type(config).__name__}' does not accept source_params.",
                )
            unknown = set(parsed_source_params) - allowed
            if unknown:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Unknown source_params for {type(config).__name__}: {sorted(unknown)}. "
                        f"Allowed: {sorted(allowed)}."
                    ),
                )

        # GitHub requires an effective repo: either on the config or in source_params.
        if isinstance(config, GitHubConfig) and config.repo is None and "repo" not in parsed_source_params:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"GitHub config '{config_id}' has no 'repo' set. "
                    'Provide source_params={"repo": "owner/repo"} with the request, '
                    "or configure a default on the source."
                ),
            )

        # Use the config's factory methods to create the remote content object
        # If path ends with '/', treat as folder, otherwise treat as file
        is_folder = path.endswith("/")
        if is_folder:
            if hasattr(config, "folder"):
                remote_content = config.folder(path.rstrip("/"), **parsed_source_params)
            else:
                raise HTTPException(status_code=400, detail=f"Config {config_id} does not support folder uploads")
        else:
            if hasattr(config, "file"):
                remote_content = config.file(path, **parsed_source_params)
            else:
                raise HTTPException(status_code=400, detail=f"Config {config_id} does not support file uploads")

        # Set name from path if not provided
        content_name = name or path

        # Pin the owner before queuing, same as the upload route: the background task has no ``request``.
        scoped_user_id = get_scoped_user_id(request)

        content = Content(
            name=content_name,
            description=description,
            metadata=parsed_metadata,
            remote_content=remote_content,
            user_id=scoped_user_id,
        )
        content_hash = knowledge._build_content_hash(content)
        content.content_hash = content_hash
        content.id = generate_id(content_hash)

        background_tasks.add_task(process_content, knowledge, content, reader_id, chunker, chunk_size, chunk_overlap)

        response = ContentResponseSchema(
            id=content.id,
            name=content_name,
            description=description,
            metadata=parsed_metadata,
            status=ContentStatus.PROCESSING,
        )
        return response

    @router.patch(
        "/knowledge/content/{content_id}",
        response_model=ContentResponseSchema,
        status_code=200,
        operation_id="update_content",
        summary="Update Content",
        description=(
            "Update content properties such as name, description, metadata, or processing configuration. "
            "Allows modification of existing content without re-uploading."
        ),
        responses={
            200: {
                "description": "Content updated successfully",
                "content": {
                    "application/json": {
                        "example": {
                            "id": "3c2fc685-d451-4d47-b0c0-b9a544c672b7",
                            "name": "example.pdf",
                            "description": "",
                            "type": "application/pdf",
                            "size": "251261",
                            "linked_to": None,
                            "metadata": {},
                            "access_count": 1,
                            "status": "completed",
                            "status_message": "",
                            "created_at": "2025-09-08T15:22:53Z",
                            "updated_at": "2025-09-08T15:22:54Z",
                        }
                    }
                },
            },
            400: {
                "description": "Invalid request - malformed metadata or invalid reader_id",
                "model": BadRequestResponse,
            },
            404: {"description": "Content not found", "model": NotFoundResponse},
        },
    )
    async def update_content(
        request: Request,
        content_id: str = Path(..., description="Content ID"),
        name: Optional[str] = Form(None, description="Content name"),
        description: Optional[str] = Form(None, description="Content description"),
        metadata: Optional[str] = Form(None, description="Content metadata as JSON string"),
        reader_id: Optional[str] = Form(None, description="ID of the reader to use for processing"),
        db_id: Optional[str] = Query(default=None, description="Database ID to use"),
        knowledge_id: Optional[str] = Query(default=None, description="Knowledge base ID to use"),
    ) -> Optional[ContentResponseSchema]:
        knowledge = get_knowledge_instance(knowledge_instances, db_id, knowledge_id)
        _require_mutable_content(knowledge)

        # Parse metadata JSON string if provided
        parsed_metadata = None
        if metadata and metadata.strip():
            try:
                parsed_metadata = json.loads(metadata)
            except json.JSONDecodeError:
                raise HTTPException(status_code=400, detail="Invalid JSON format for metadata")

        if isinstance(knowledge, RemoteKnowledge):
            auth_token = get_auth_token_from_request(request)
            headers = {"Authorization": f"Bearer {auth_token}"} if auth_token else None
            return await knowledge.update_content(
                content_id=content_id,
                name=name,
                description=description,
                metadata=parsed_metadata,
                reader_id=reader_id,
                headers=headers,
            )

        # Create ContentUpdateSchema object from form data
        update_data = ContentUpdateSchema(
            name=name if name and name.strip() else None,
            description=description if description and description.strip() else None,
            metadata=parsed_metadata,
            reader_id=reader_id if reader_id and reader_id.strip() else None,
        )

        # Pre-check ownership: the scoped patch below would otherwise silently no-op.
        scoped_user_id = get_scoped_user_id(request)
        existing = await knowledge.aget_content_by_id(content_id=content_id, user_id=scoped_user_id)
        if existing is None:
            raise HTTPException(status_code=404, detail=f"Content not found: {content_id}")
        _require_mutable_content(knowledge, existing)
        # Non-admins can read shared (unowned) content but not modify it.
        if scoped_user_id is not None and existing.user_id is None:
            raise HTTPException(status_code=403, detail="Cannot modify shared content")

        content = Content(
            id=content_id,
            name=update_data.name,
            description=update_data.description,
            metadata=update_data.metadata,
            user_id=existing.user_id,
        )

        if update_data.reader_id:
            if knowledge.readers and update_data.reader_id in knowledge.readers:
                content.reader = knowledge.readers[update_data.reader_id]
            else:
                raise HTTPException(status_code=400, detail=f"Invalid reader_id: {update_data.reader_id}")

        # Use async patch method if contents_db is an AsyncBaseDb, otherwise use sync patch method
        updated_content_dict = None
        try:
            if knowledge.contents_db is not None and isinstance(knowledge.contents_db, AsyncBaseDb):
                updated_content_dict = await knowledge.apatch_content(content, user_id=scoped_user_id)
            else:
                updated_content_dict = knowledge.patch_content(content, user_id=scoped_user_id)
        except AgnoError as e:
            raise AgnoHTTPException(e)
        except Exception as e:
            log_error(f"Error updating content: {str(e)}")
            raise HTTPException(status_code=500, detail=f"Error updating content: {str(e)}")

        if not updated_content_dict:
            raise HTTPException(status_code=404, detail=f"Content not found: {content_id}")

        return ContentResponseSchema.from_dict(updated_content_dict)

    @router.get(
        "/knowledge/content",
        response_model=PaginatedResponse[ContentResponseSchema],
        status_code=200,
        operation_id="get_content",
        summary="List Content",
        description=(
            "Retrieve paginated list of all content in the knowledge base with filtering and sorting options. "
            "Filter by status, content type, or metadata properties."
        ),
        responses={
            200: {
                "description": "Content list retrieved successfully",
                "content": {
                    "application/json": {
                        "example": {
                            "data": [
                                {
                                    "id": "3c2fc685-d451-4d47-b0c0-b9a544c672b7",
                                    "name": "example.pdf",
                                    "description": "",
                                    "type": "application/pdf",
                                    "size": "251261",
                                    "linked_to": None,
                                    "metadata": {},
                                    "access_count": 1,
                                    "status": "completed",
                                    "status_message": "",
                                    "created_at": "2025-09-08T15:22:53Z",
                                    "updated_at": "2025-09-08T15:22:54Z",
                                },
                            ],
                            "meta": {"page": 1, "limit": 20, "total_pages": 1, "total_count": 2},
                        }
                    }
                },
            }
        },
    )
    async def get_content(
        request: Request,
        limit: Optional[int] = Query(default=20, description="Number of content entries to return", ge=1),
        page: Optional[int] = Query(default=1, description="Page number", ge=1),
        sort_by: Optional[str] = Query(default="created_at", description="Field to sort by"),
        sort_order: Optional[SortOrder] = Query(default=SortOrder.DESC, description="Sort order (asc or desc)"),
        db_id: Optional[str] = Query(default=None, description="Database ID to use"),
        knowledge_id: Optional[str] = Query(default=None, description="Knowledge base ID to use"),
        parent_id: Optional[str] = Query(default=None, description="Only page rows of this site row (exact id match)"),
    ) -> PaginatedResponse[ContentResponseSchema]:
        knowledge = get_knowledge_instance(knowledge_instances, db_id, knowledge_id)

        if isinstance(knowledge, RemoteKnowledge):
            if parent_id is not None:
                # Silently returning the unfiltered base would look like a filtered result
                raise HTTPException(status_code=501, detail="parent_id filtering is not supported for remote knowledge")
            auth_token = get_auth_token_from_request(request)
            headers = {"Authorization": f"Bearer {auth_token}"} if auth_token else None
            return await knowledge.get_content(
                limit=limit,
                page=page,
                sort_by=sort_by,
                sort_order=sort_order.value if sort_order else None,
                headers=headers,
            )

        # Non-admin callers see their own rows plus shared (NULL) ones.
        scoped_user_id = get_scoped_user_id(request)
        if parent_id is not None:
            # The contents db cannot filter on metadata, so fetch every row for this base
            # and page in the route. Site sizes are bounded by the reader's page cap.
            all_contents, _ = await knowledge.aget_content(
                sort_by=sort_by, sort_order=sort_order, user_id=scoped_user_id
            )
            matched = [
                content for content in all_contents if get_agno_metadata(content.metadata, "parent_id") == parent_id
            ]
            count = len(matched)
            page_number = page or 1
            page_size = limit or 20
            contents = matched[(page_number - 1) * page_size : page_number * page_size]
        else:
            contents, count = await knowledge.aget_content(
                limit=limit, page=page, sort_by=sort_by, sort_order=sort_order, user_id=scoped_user_id
            )

        return PaginatedResponse(
            data=[
                ContentResponseSchema.from_dict(
                    {
                        "id": content.id,
                        "name": content.name,
                        "description": content.description,
                        "file_type": content.file_type,
                        "size": content.size,
                        "metadata": content.metadata,
                        "status": content.status,
                        "status_message": content.status_message,
                        "created_at": content.created_at,
                        "updated_at": content.updated_at,
                    }
                )
                for content in contents
            ],
            meta=PaginationInfo(
                page=page,
                limit=limit,
                total_count=count,
                total_pages=math.ceil(count / limit) if limit is not None and limit > 0 else 0,
            ),
        )

    @router.get(
        "/knowledge/content/{content_id}",
        response_model=ContentResponseSchema,
        status_code=200,
        operation_id="get_content_by_id",
        summary="Get Content by ID",
        description="Retrieve detailed information about a specific content item including processing status and metadata.",
        responses={
            200: {
                "description": "Content details retrieved successfully",
                "content": {
                    "application/json": {
                        "example": {
                            "id": "3c2fc685-d451-4d47-b0c0-b9a544c672b7",
                            "name": "example.pdf",
                            "description": "",
                            "type": "application/pdf",
                            "size": "251261",
                            "linked_to": None,
                            "metadata": {},
                            "access_count": 1,
                            "status": "completed",
                            "status_message": "",
                            "created_at": "2025-09-08T15:22:53Z",
                            "updated_at": "2025-09-08T15:22:54Z",
                        }
                    }
                },
            },
            404: {"description": "Content not found", "model": NotFoundResponse},
        },
    )
    async def get_content_by_id(
        request: Request,
        content_id: str,
        db_id: Optional[str] = Query(default=None, description="Database ID to use"),
        knowledge_id: Optional[str] = Query(default=None, description="Knowledge base ID to use"),
    ) -> ContentResponseSchema:
        knowledge = get_knowledge_instance(knowledge_instances, db_id, knowledge_id)
        if isinstance(knowledge, RemoteKnowledge):
            auth_token = get_auth_token_from_request(request)
            headers = {"Authorization": f"Bearer {auth_token}"} if auth_token else None
            return await knowledge.get_content_by_id(content_id=content_id, headers=headers)

        # 404 (not 403) when the row exists but isn't the caller's, to mask its existence.
        scoped_user_id = get_scoped_user_id(request)
        content = await knowledge.aget_content_by_id(content_id=content_id, user_id=scoped_user_id)
        if not content:
            raise HTTPException(status_code=404, detail=f"Content not found: {content_id}")
        response = ContentResponseSchema.from_dict(
            {
                "id": content_id,
                "name": content.name,
                "description": content.description,
                "file_type": content.file_type,
                "size": len(content.file_data.content) if content.file_data and content.file_data.content else 0,
                "metadata": content.metadata,
                "status": content.status,
                "status_message": content.status_message,
                "created_at": content.created_at,
                "updated_at": content.updated_at,
            }
        )

        return response

    @router.delete(
        "/knowledge/content/{content_id}",
        response_model=ContentResponseSchema,
        status_code=200,
        response_model_exclude_none=True,
        operation_id="delete_content_by_id",
        summary="Delete Content by ID",
        description="Permanently remove a specific content item from the knowledge base. This action cannot be undone.",
        responses={
            200: {},
            404: {"description": "Content not found", "model": NotFoundResponse},
            500: {"description": "Failed to delete content", "model": InternalServerErrorResponse},
        },
    )
    async def delete_content_by_id(
        request: Request,
        content_id: str,
        db_id: Optional[str] = Query(default=None, description="Database ID to use"),
        knowledge_id: Optional[str] = Query(default=None, description="Knowledge base ID to use"),
    ) -> ContentResponseSchema:
        knowledge = get_knowledge_instance(knowledge_instances, db_id, knowledge_id)
        _require_mutable_content(knowledge)
        scoped_user_id = get_scoped_user_id(request)
        if isinstance(knowledge, RemoteKnowledge):
            auth_token = get_auth_token_from_request(request)
            headers = {"Authorization": f"Bearer {auth_token}"} if auth_token else None
            await knowledge.delete_content_by_id(content_id=content_id, headers=headers)
        else:
            # Pre-check existence under the caller's scope: the scoped delete below would silently succeed.
            existing = await knowledge.aget_content_by_id(content_id=content_id, user_id=scoped_user_id)
            if existing is None:
                raise HTTPException(status_code=404, detail=f"Content not found: {content_id}")
            _require_mutable_content(knowledge, existing)
            # Non-admins can read shared (unowned) content but not delete it.
            if scoped_user_id is not None and existing.user_id is None:
                raise HTTPException(status_code=403, detail="Cannot delete shared content")
            removed = await knowledge.aremove_content_by_id(content_id=content_id, user_id=scoped_user_id)
            if removed is False:
                # The vector store refused the delete; the row is kept so a retry can
                # still reach the vectors.
                raise HTTPException(status_code=500, detail="Content was not fully removed; vector deletion failed")

        return ContentResponseSchema(
            id=content_id,
        )

    @router.delete(
        "/knowledge/content",
        status_code=200,
        operation_id="delete_all_content",
        summary="Delete All Content",
        description=(
            "Permanently remove all content from the knowledge base. This is a destructive operation that "
            "cannot be undone. Use with extreme caution."
        ),
        responses={
            200: {},
            500: {"description": "Failed to delete all content", "model": InternalServerErrorResponse},
        },
    )
    async def delete_all_content(
        request: Request,
        db_id: Optional[str] = Query(default=None, description="Database ID to use"),
        knowledge_id: Optional[str] = Query(default=None, description="Knowledge base ID to use"),
    ):
        knowledge = get_knowledge_instance(knowledge_instances, db_id, knowledge_id)
        _require_mutable_content(knowledge)
        if isinstance(knowledge, RemoteKnowledge):
            auth_token = get_auth_token_from_request(request)
            headers = {"Authorization": f"Bearer {auth_token}"} if auth_token else None
            return await knowledge.delete_all_content(headers=headers)

        # Admins clear everything; a non-admin clears only their own rows, never shared ones.
        scoped_user_id = get_scoped_user_id(request)
        all_removed = await knowledge.aremove_all_content(user_id=scoped_user_id)
        if all_removed is False:
            raise HTTPException(status_code=500, detail="Some content was not fully removed; vector deletion failed")
        return "success"

    @router.post(
        "/knowledge/content/{content_id}/refresh",
        response_model=ContentResponseSchema,
        status_code=202,
        operation_id="refresh_content",
        summary="Refresh Content",
        description=(
            "Re-ingest a URL-sourced content row from its source. For a site row this refreshes "
            "changed pages, retries failed ones, and removes pages that left the site."
        ),
        responses={
            202: {"description": "Refresh started"},
            400: {"description": "Content has no source URL", "model": BadRequestResponse},
            404: {"description": "Content not found", "model": NotFoundResponse},
        },
    )
    async def refresh_content(
        request: Request,
        background_tasks: BackgroundTasks,
        content_id: str = Path(..., description="Content ID to refresh"),
        db_id: Optional[str] = Query(default=None, description="Database ID to use"),
        knowledge_id: Optional[str] = Query(default=None, description="Knowledge base ID to use"),
    ) -> ContentResponseSchema:
        knowledge = get_knowledge_instance(knowledge_instances, db_id, knowledge_id)
        _require_mutable_content(knowledge)
        if isinstance(knowledge, RemoteKnowledge):
            raise HTTPException(status_code=501, detail="Refresh is not supported for remote knowledge")

        scoped_user_id = get_scoped_user_id(request)
        existing = await knowledge.aget_content_by_id(content_id, user_id=scoped_user_id)
        if existing is None:
            raise HTTPException(status_code=404, detail=f"Content not found: {content_id}")
        _require_mutable_content(knowledge, existing)
        if scoped_user_id is not None and existing.user_id is None:
            raise HTTPException(status_code=403, detail="Cannot refresh shared content")

        source_url = get_agno_metadata(existing.metadata, "source_url")
        source_path = get_agno_metadata(existing.metadata, "source_path")
        if (not isinstance(source_url, str) or not source_url) and isinstance(source_path, str) and source_path:
            # A folder (or folder-file) row: re-ingest from its recorded path. The row id
            # is reproducible from the same Content shape the original insert hashed.
            for candidate_name in (None, existing.name):
                candidate = Content(
                    name=candidate_name,
                    description=existing.description or None,
                    path=source_path,
                    metadata=dict(strip_agno_metadata(existing.metadata) or {}) or None,
                    user_id=existing.user_id,
                )
                candidate.content_hash = await knowledge._ainsert_hash(
                    candidate, parent_id=get_agno_metadata(existing.metadata, "parent_id")
                )
                candidate.id = generate_id(candidate.content_hash)
                if candidate.id == content_id:
                    background_tasks.add_task(process_content, knowledge, candidate, None, None, None, None)
                    return ContentResponseSchema(id=content_id, name=existing.name, status=ContentStatus.PROCESSING)
            raise HTTPException(
                status_code=400, detail="Content row cannot be matched back to its source; re-ingest the path instead"
            )
        if not isinstance(source_url, str) or not source_url:
            raise HTTPException(status_code=400, detail="Content has no source URL to refresh from")

        if get_agno_metadata(existing.metadata, "source_type") == "website_ingest":
            from agno.knowledge._ingest_storage import page_id, refresh_url
            from agno.knowledge.reader._website_ingest import _validate

            if page_id(knowledge, source_url, existing.user_id) != content_id:
                raise HTTPException(status_code=404, detail="Page not found in this knowledge base")
            try:
                fetch_url = refresh_url(existing)
                # Reject a stale source before acknowledging background work.
                _validate(fetch_url, knowledge.allowed_hosts)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            background_tasks.add_task(
                knowledge.aingest,
                url=fetch_url,
                max_pages=1,
                user_id=existing.user_id,
                allowed_hosts=[urlparse(source_url).hostname or ""],
            )
            return ContentResponseSchema(id=content_id, name=existing.name, status=ContentStatus.PROCESSING)

        # Rebuild the exact Content the original insert built, so the refresh lands on the
        # same row. The name is part of the row hash, so try the stored name and the
        # auto-derived (None) form and keep whichever reproduces this id.
        user_metadata = strip_agno_metadata(existing.metadata)
        content: Optional[Content] = None
        for candidate_name in (None, existing.name):
            candidate = Content(
                name=candidate_name,
                description=existing.description or None,
                url=source_url,
                metadata=dict(user_metadata) if user_metadata else None,
                user_id=existing.user_id,
            )
            candidate.content_hash = knowledge._build_content_hash(candidate)
            candidate.id = generate_id(candidate.content_hash)
            # The selected collection already owns this row. Older URL uploads
            # omitted the collection from the hash.
            if candidate.id != content_id:
                candidate.content_hash = knowledge._build_content_hash(candidate, scoped=False)
                candidate.id = generate_id(candidate.content_hash)
            if candidate.id == content_id:
                content = candidate
                break
        if content is None:
            raise HTTPException(
                status_code=400, detail="Content row cannot be matched back to its source; re-ingest the URL instead"
            )

        # A refresh must re-run the reader that built this row — refreshing an
        # llms.txt site with the sitemap (or text) reader would rewrite and prune
        # its pages. Rows record their reader at finalize; without a record, only
        # the unambiguous sitemap kinds may be inferred.
        reader_id = get_agno_metadata(existing.metadata, "reader_id")
        if not isinstance(reader_id, str) or not reader_id:
            source_type = get_agno_metadata(existing.metadata, "source_type")
            if source_type in ("sitemap", "page"):
                reader_id = "sitemap"
            else:
                raise HTTPException(
                    status_code=400,
                    detail="Content row does not record which reader built it; re-ingest the URL instead",
                )
        background_tasks.add_task(process_content, knowledge, content, reader_id, None, None, None)
        return ContentResponseSchema(id=content_id, name=existing.name, status=ContentStatus.PROCESSING)

    @router.get(
        "/knowledge/content/{content_id}/status",
        status_code=200,
        response_model=ContentStatusResponse,
        operation_id="get_content_status",
        summary="Get Content Status",
        description=(
            "Retrieve the current processing status of a content item. Useful for monitoring "
            "asynchronous content processing progress and identifying any processing errors."
        ),
        responses={
            200: {
                "description": "Content status retrieved successfully",
                "content": {
                    "application/json": {
                        "examples": {
                            "completed": {
                                "summary": "Example completed content status",
                                "value": {
                                    "status": "completed",
                                    "status_message": "",
                                },
                            },
                            "partial": {
                                "summary": "Example partially ingested content status",
                                "value": {
                                    "status": "partial",
                                    "status_message": (
                                        "7 of 10 chunks were embedded; 3 failed and are not retrievable. "
                                        "Re-ingest this content to retry the missing chunks."
                                    ),
                                },
                            },
                            "failed": {
                                "summary": "Example failed content status",
                                "value": {
                                    "status": "failed",
                                    "status_message": (
                                        'Embedding failed for "handbook.pdf" (0 of 12 chunks embedded). '
                                        "Embedder: OpenAI text-embedding-3-small. "
                                        "Reason: rate_limit (HTTP 429). "
                                        "Provider said: Rate limit reached for text-embedding-3-small. "
                                        "Retrying did not succeed after 4 attempts. "
                                        "The embedding provider rate-limited this request; wait for the "
                                        "limit to reset, or lower the embedder batch size. "
                                        "Re-ingest /docs/handbook.pdf once the cause is resolved."
                                    ),
                                },
                            },
                        }
                    }
                },
            },
            404: {"description": "Content not found", "model": NotFoundResponse},
        },
    )
    async def get_content_status(
        request: Request,
        content_id: str,
        db_id: Optional[str] = Query(default=None, description="Database ID to use"),
        knowledge_id: Optional[str] = Query(default=None, description="Knowledge base ID to use"),
    ) -> ContentStatusResponse:
        knowledge = get_knowledge_instance(knowledge_instances, db_id, knowledge_id)
        if isinstance(knowledge, RemoteKnowledge):
            auth_token = get_auth_token_from_request(request)
            headers = {"Authorization": f"Bearer {auth_token}"} if auth_token else None
            return await knowledge.get_content_status(content_id=content_id, headers=headers)

        scoped_user_id = get_scoped_user_id(request)
        knowledge_status, status_message = await knowledge.aget_content_status(
            content_id=content_id, user_id=scoped_user_id
        )

        # Missing or non-owned content is a 404, as this route documents and as the
        # sibling single-content route returns; a 200 saying "failed" is indistinguishable
        # from content that was found and genuinely failed to ingest.
        if knowledge_status is None:
            raise HTTPException(status_code=404, detail=f"Content not found: {content_id}")

        # Convert knowledge ContentStatus to schema ContentStatus (they have same values)
        if hasattr(knowledge_status, "value"):
            status_value = knowledge_status.value
        else:
            status_value = str(knowledge_status)

        # Convert string status to ContentStatus enum if needed (for backward compatibility and mocks)
        if isinstance(status_value, str):
            try:
                status = ContentStatus(status_value.lower())
            except ValueError:
                # Handle legacy or unknown statuses gracefully. "partial" is checked
                # before "failed"/"completed" so a compound legacy value such as
                # "partially_failed" is not reported as a total failure.
                lowered = status_value.lower()
                if "partial" in lowered:
                    status = ContentStatus.PARTIAL
                elif "failed" in lowered:
                    status = ContentStatus.FAILED
                elif "completed" in lowered:
                    status = ContentStatus.COMPLETED
                else:
                    status = ContentStatus.PROCESSING
        else:
            status = ContentStatus.PROCESSING

        return ContentStatusResponse(id=content_id, status=status, status_message=status_message or "")

    @router.post(
        "/knowledge/search",
        status_code=200,
        operation_id="search_knowledge",
        summary="Search Knowledge",
        description="Search the knowledge base for relevant documents using query, filters and search type.",
        response_model=PaginatedResponse[VectorSearchResult],
        responses={
            200: {
                "description": "Search results retrieved successfully",
                "content": {
                    "application/json": {
                        "example": {
                            "data": [
                                {
                                    "id": "doc_123",
                                    "content": "Jordan Mitchell - Software Engineer with skills in JavaScript, React, Python",
                                    "name": "cv_1",
                                    "meta_data": {"page": 1, "chunk": 1},
                                    "usage": {"total_tokens": 14},
                                    "reranking_score": 0.95,
                                    "content_id": "content_456",
                                }
                            ],
                            "meta": {"page": 1, "limit": 20, "total_pages": 2, "total_count": 35},
                        }
                    }
                },
            },
            400: {"description": "Invalid search parameters"},
            404: {"description": "No documents found"},
        },
    )
    async def search_knowledge(
        http_request: Request, request: VectorSearchRequestSchema
    ) -> PaginatedResponse[VectorSearchResult]:
        import time

        start_time = time.time()

        knowledge = get_knowledge_instance(knowledge_instances, request.db_id, request.knowledge_id)

        if isinstance(knowledge, RemoteKnowledge):
            auth_token = get_auth_token_from_request(http_request)
            headers = {"Authorization": f"Bearer {auth_token}"} if auth_token else None
            return await knowledge.search_knowledge(
                query=request.query,
                max_results=request.max_results,
                filters=request.filters,
                search_type=request.search_type,
                headers=headers,
            )

        # For now, validate the vector db ids exist in the knowledge base
        # We will add more logic around this once we have multi vectordb support
        # If vector db ids are provided, check if any of them match the knowledge's vector db
        if request.vector_db_ids:
            if knowledge.vector_db and knowledge.vector_db.id:
                if knowledge.vector_db.id not in request.vector_db_ids:
                    raise HTTPException(
                        status_code=400,
                        detail=f"None of the provided Vector DB IDs {request.vector_db_ids} match the knowledge base Vector DB ID {knowledge.vector_db.id}",
                    )
            else:
                raise HTTPException(status_code=400, detail="Knowledge base has no vector database configured")

        # Calculate pagination parameters
        meta = request.meta
        limit = meta.limit if meta and meta.limit is not None else 20
        page = meta.page if meta and meta.page is not None else 1

        # Use max_results if specified, otherwise use a higher limit for search then paginate
        search_limit = request.max_results

        # Scope vector retrieval to the caller's chunks plus the shared bucket.
        scoped_user_id = get_scoped_user_id(http_request)
        results = await knowledge.asearch(
            query=request.query,
            max_results=search_limit,
            filters=request.filters,
            search_type=request.search_type,
            user_id=scoped_user_id,
        )

        # Calculate pagination
        total_results = len(results)
        start_idx = (page - 1) * limit

        # Ensure start_idx doesn't exceed the total results
        if start_idx >= total_results and total_results > 0:
            # If page is beyond available results, return empty results
            paginated_results = []
        else:
            end_idx = min(start_idx + limit, total_results)
            paginated_results = results[start_idx:end_idx]

        search_time_ms = (time.time() - start_time) * 1000

        # Convert Document objects to serializable format
        document_results = [VectorSearchResult.from_document(doc) for doc in paginated_results]

        # Calculate pagination info
        total_pages = (total_results + limit - 1) // limit  # Ceiling division

        return PaginatedResponse(
            data=document_results,
            meta=PaginationInfo(
                page=page,
                limit=limit,
                total_pages=total_pages,
                total_count=total_results,
                search_time_ms=search_time_ms,
            ),
        )

    @router.get(
        "/knowledge/config",
        status_code=200,
        operation_id="get_knowledge_config",
        summary="Get Config",
        description=(
            "Retrieve available readers, chunkers, and configuration options for content processing. "
            "This endpoint provides metadata about supported file types, processing strategies, and filters."
        ),
        responses={
            200: {
                "description": "Knowledge configuration retrieved successfully",
                "content": {
                    "application/json": {
                        "example": {
                            "readers": {
                                "website": {
                                    "id": "website",
                                    "name": "WebsiteReader",
                                    "description": "Reads website files",
                                    "chunkers": [
                                        "AgenticChunker",
                                        "DocumentChunker",
                                        "RecursiveChunker",
                                        "SemanticChunker",
                                        "FixedSizeChunker",
                                    ],
                                },
                                "firecrawl": {
                                    "id": "firecrawl",
                                    "name": "FirecrawlReader",
                                    "description": "Reads firecrawl files",
                                    "chunkers": [
                                        "SemanticChunker",
                                        "FixedSizeChunker",
                                        "AgenticChunker",
                                        "DocumentChunker",
                                        "RecursiveChunker",
                                    ],
                                },
                                "youtube": {
                                    "id": "youtube",
                                    "name": "YoutubeReader",
                                    "description": "Reads youtube files",
                                    "chunkers": [
                                        "RecursiveChunker",
                                        "AgenticChunker",
                                        "DocumentChunker",
                                        "SemanticChunker",
                                        "FixedSizeChunker",
                                    ],
                                },
                                "web_search": {
                                    "id": "web_search",
                                    "name": "WebSearchReader",
                                    "description": "Reads web_search files",
                                    "chunkers": [
                                        "AgenticChunker",
                                        "DocumentChunker",
                                        "RecursiveChunker",
                                        "SemanticChunker",
                                        "FixedSizeChunker",
                                    ],
                                },
                                "arxiv": {
                                    "id": "arxiv",
                                    "name": "ArxivReader",
                                    "description": "Reads arxiv files",
                                    "chunkers": [
                                        "FixedSizeChunker",
                                        "AgenticChunker",
                                        "DocumentChunker",
                                        "RecursiveChunker",
                                        "SemanticChunker",
                                    ],
                                },
                                "csv": {
                                    "id": "csv",
                                    "name": "CsvReader",
                                    "description": "Reads csv files",
                                    "chunkers": [
                                        "RowChunker",
                                        "FixedSizeChunker",
                                        "AgenticChunker",
                                        "DocumentChunker",
                                        "RecursiveChunker",
                                    ],
                                },
                                "docling": {
                                    "id": "docling",
                                    "name": "DoclingReader",
                                    "description": "Converts multiple document formats like PDF, DOCX, PPTX, images, HTML, etc. using IBM's Docling library",
                                    "chunkers": [
                                        "AgenticChunker",
                                        "CodeChunker",
                                        "DocumentChunker",
                                        "FixedSizeChunker",
                                        "RecursiveChunker",
                                        "SemanticChunker",
                                    ],
                                },
                                "docx": {
                                    "id": "docx",
                                    "name": "DocxReader",
                                    "description": "Reads docx files",
                                    "chunkers": [
                                        "DocumentChunker",
                                        "FixedSizeChunker",
                                        "SemanticChunker",
                                        "AgenticChunker",
                                        "RecursiveChunker",
                                    ],
                                },
                                "gcs": {
                                    "id": "gcs",
                                    "name": "GcsReader",
                                    "description": "Reads gcs files",
                                    "chunkers": [
                                        "FixedSizeChunker",
                                        "AgenticChunker",
                                        "DocumentChunker",
                                        "RecursiveChunker",
                                        "SemanticChunker",
                                    ],
                                },
                                "json": {
                                    "id": "json",
                                    "name": "JsonReader",
                                    "description": "Reads json files",
                                    "chunkers": [
                                        "FixedSizeChunker",
                                        "AgenticChunker",
                                        "DocumentChunker",
                                        "RecursiveChunker",
                                        "SemanticChunker",
                                    ],
                                },
                                "markdown": {
                                    "id": "markdown",
                                    "name": "MarkdownReader",
                                    "description": "Reads markdown files",
                                    "chunkers": [
                                        "MarkdownChunker",
                                        "DocumentChunker",
                                        "AgenticChunker",
                                        "RecursiveChunker",
                                        "SemanticChunker",
                                        "FixedSizeChunker",
                                    ],
                                },
                                "pdf": {
                                    "id": "pdf",
                                    "name": "PdfReader",
                                    "description": "Reads pdf files",
                                    "chunkers": [
                                        "DocumentChunker",
                                        "FixedSizeChunker",
                                        "AgenticChunker",
                                        "SemanticChunker",
                                        "RecursiveChunker",
                                    ],
                                },
                                "text": {
                                    "id": "text",
                                    "name": "TextReader",
                                    "description": "Reads text files",
                                    "chunkers": [
                                        "CodeChunker",
                                        "FixedSizeChunker",
                                        "AgenticChunker",
                                        "DocumentChunker",
                                        "RecursiveChunker",
                                        "SemanticChunker",
                                    ],
                                },
                            },
                            "readersForType": {
                                "url": [
                                    "url",
                                    "website",
                                    "firecrawl",
                                    "youtube",
                                    "web_search",
                                    "gcs",
                                ],
                                "youtube": ["youtube"],
                                "text": ["web_search"],
                                "topic": ["arxiv"],
                                "file": ["csv", "gcs"],
                                ".csv": ["csv", "field_labeled_csv", "docling"],
                                ".xlsx": ["excel", "docling"],
                                ".xls": ["excel"],
                                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ["excel"],
                                "application/vnd.ms-excel": ["excel"],
                                ".docx": ["docx", "docling"],
                                ".dotx": ["docling"],
                                ".docm": ["docling"],
                                ".dotm": ["docling"],
                                ".pptx": ["docling", "pptx"],
                                ".potx": ["docling"],
                                ".ppsx": ["docling"],
                                ".pptm": ["docling"],
                                ".ppsm": ["docling"],
                                ".potm": ["docling"],
                                ".json": ["json"],
                                ".md": ["markdown", "docling"],
                                ".pdf": ["pdf", "docling"],
                                ".txt": ["text"],
                                ".html": ["docling"],
                                ".htm": ["docling"],
                                ".xhtml": ["docling"],
                                ".xml": ["docling"],
                                ".nxml": ["docling"],
                                ".xbrl": ["docling"],
                                ".adoc": ["docling"],
                                ".asciidoc": ["docling"],
                                ".asc": ["docling"],
                                ".xlsm": ["docling"],
                                ".tex": ["docling"],
                                ".latex": ["docling"],
                                ".tar.gz": ["docling"],
                                ".vtt": ["docling"],
                                ".png": ["docling"],
                                ".jpeg": ["docling"],
                                ".jpg": ["docling"],
                                ".tiff": ["docling"],
                                ".tif": ["docling"],
                                ".bmp": ["docling"],
                                ".webp": ["docling"],
                                ".wav": ["docling"],
                                ".mp3": ["docling"],
                                ".m4a": ["docling"],
                                ".aac": ["docling"],
                                ".ogg": ["docling"],
                                ".flac": ["docling"],
                                ".mp4": ["docling"],
                                ".avi": ["docling"],
                                ".mov": ["docling"],
                            },
                            "chunkers": {
                                "AgenticChunker": {
                                    "key": "AgenticChunker",
                                    "name": "AgenticChunker",
                                    "description": "Chunking strategy that uses an LLM to determine natural breakpoints in the text",
                                    "metadata": {"chunk_size": 5000},
                                },
                                "CodeChunker": {
                                    "key": "CodeChunker",
                                    "name": "CodeChunker",
                                    "description": "The CodeChunker splits code into chunks based on its structure, leveraging Abstract Syntax Trees (ASTs) to create contextually relevant segments",
                                    "metadata": {"chunk_size": 2048},
                                },
                                "DocumentChunker": {
                                    "key": "DocumentChunker",
                                    "name": "DocumentChunker",
                                    "description": "A chunking strategy that splits text based on document structure like paragraphs and sections",
                                    "metadata": {
                                        "chunk_size": 5000,
                                        "chunk_overlap": 0,
                                    },
                                },
                                "FixedSizeChunker": {
                                    "key": "FixedSizeChunker",
                                    "name": "FixedSizeChunker",
                                    "description": "Chunking strategy that splits text into fixed-size chunks with optional overlap",
                                    "metadata": {
                                        "chunk_size": 5000,
                                        "chunk_overlap": 0,
                                    },
                                },
                                "MarkdownChunker": {
                                    "key": "MarkdownChunker",
                                    "name": "MarkdownChunker",
                                    "description": "A chunking strategy that splits markdown based on structure like headers, paragraphs and sections",
                                    "metadata": {
                                        "chunk_size": 5000,
                                        "chunk_overlap": 0,
                                    },
                                },
                                "RecursiveChunker": {
                                    "key": "RecursiveChunker",
                                    "name": "RecursiveChunker",
                                    "description": "Chunking strategy that recursively splits text into chunks by finding natural break points",
                                    "metadata": {
                                        "chunk_size": 5000,
                                        "chunk_overlap": 0,
                                    },
                                },
                                "RowChunker": {
                                    "key": "RowChunker",
                                    "name": "RowChunker",
                                    "description": "RowChunking chunking strategy",
                                    "metadata": {},
                                },
                                "SemanticChunker": {
                                    "key": "SemanticChunker",
                                    "name": "SemanticChunker",
                                    "description": "Chunking strategy that splits text into semantic chunks using chonkie",
                                    "metadata": {"chunk_size": 5000},
                                },
                            },
                            "vector_dbs": [
                                {
                                    "id": "vector_db_1",
                                    "name": "Vector DB 1",
                                    "description": "Vector DB 1 description",
                                    "search_types": ["vector", "keyword", "hybrid"],
                                }
                            ],
                            "filters": ["filter_tag_1", "filter_tag2"],
                        }
                    }
                },
            }
        },
    )
    async def get_config(
        request: Request,
        db_id: Optional[str] = Query(default=None, description="Database ID to use"),
        knowledge_id: Optional[str] = Query(default=None, description="Knowledge base ID to use"),
    ) -> ConfigResponseSchema:
        knowledge = get_knowledge_instance(knowledge_instances, db_id, knowledge_id)

        if isinstance(knowledge, RemoteKnowledge):
            auth_token = get_auth_token_from_request(request)
            headers = {"Authorization": f"Bearer {auth_token}"} if auth_token else None
            return await knowledge.get_config(headers=headers)

        chunkers_list = get_all_chunkers_info()

        # Convert chunkers list to dictionary format expected by schema
        chunkers_dict = {}
        for chunker_info in chunkers_list:
            chunker_key = chunker_info.get("key")
            if chunker_key:
                chunkers_dict[chunker_key] = ChunkerSchema(
                    key=chunker_key,
                    name=chunker_info.get("name"),
                    description=chunker_info.get("description"),
                    metadata=chunker_info.get("metadata", {}),
                )

        # One sweep: it imports every reader module, and the readers, the content-type mapping
        # and the unavailable list are all read off it.
        readers_info, unavailable_readers_info = get_readers_availability(knowledge)
        reader_schemas = {}
        # Add factory readers
        for reader_info in readers_info:
            reader_schemas[reader_info["id"]] = ReaderSchema(
                id=reader_info["id"],
                name=reader_info["name"],
                description=reader_info.get("description"),
                # A reader advertises only the chunkers this install can actually build.
                chunkers=[c for c in reader_info.get("chunking_strategies", []) if c in chunkers_dict],
                content_types=reader_info.get("content_types", []),
                unavailable_content_types=reader_info.get("unavailable_content_types") or None,
            )

        # Add custom readers from knowledge.readers
        readers_result: Any = knowledge.get_readers() or {}
        # Ensure readers_dict is a dictionary (defensive check)
        if not isinstance(readers_result, dict):
            readers_dict: Dict[str, Reader] = {}
        else:
            readers_dict = readers_result
        if readers_dict:
            for reader_id, reader in readers_dict.items():
                # Check if this reader ID already exists in factory readers
                if reader_id in reader_schemas:
                    continue

                available_types, unavailable_types = get_read_time_availability(reader.__class__)
                if unavailable_types and not available_types:
                    # Every format this reader handles needs a package that is not installed.
                    # The sweep above already recorded it in unavailable_readers.
                    continue

                # Get chunking strategies from the reader
                chunking_strategies = []
                try:
                    strategies = reader.get_supported_chunking_strategies()
                    chunking_strategies = [strategy.value for strategy in strategies]
                except Exception:
                    chunking_strategies = []

                reader_schemas[reader_id] = ReaderSchema(
                    id=reader_id,
                    name=getattr(reader, "name", None) or reader.__class__.__name__,
                    description=getattr(reader, "description", None) or f"Custom {reader.__class__.__name__}",
                    chunkers=[c for c in chunking_strategies if c in chunkers_dict],
                    # A reader whose content types are not the enum still has to render.
                    content_types=[getattr(ct, "value", str(ct)) for ct in available_types],
                    unavailable_content_types=unavailable_types or None,
                )

        # Get content types to readers mapping (including custom readers from this knowledge instance)
        types_of_readers = get_content_types_to_readers_mapping(knowledge, readers_info=readers_info)

        unavailable_readers = {r["id"]: UnavailableReaderSchema(**r) for r in unavailable_readers_info}
        # A reader the sweep could not introspect is still published by the loop above, so it
        # is dropped from here: the response never calls the same reader usable and missing.
        for reader_id in reader_schemas:
            unavailable_readers.pop(reader_id, None)
        unavailable_chunkers = {c["id"]: UnavailableChunkerSchema(**c) for c in get_unavailable_chunkers_info()}

        vector_dbs = []
        if knowledge.vector_db:
            search_types = knowledge.vector_db.get_supported_search_types()
            name = knowledge.vector_db.name
            db_id = knowledge.vector_db.id
            vector_dbs.append(
                VectorDbSchema(
                    id=db_id,
                    name=name,
                    description=knowledge.vector_db.description,
                    search_types=search_types,
                )
            )
        # Filter keys come from content rows, so scope them too
        filters = await knowledge.aget_valid_filters(user_id=get_scoped_user_id(request))

        # Get remote content sources if available
        remote_content_sources = None
        if hasattr(knowledge, "_get_remote_configs") and callable(knowledge._get_remote_configs):
            remote_configs = knowledge._get_remote_configs()
            if remote_configs:
                from agno.os.routers.knowledge.schemas import RemoteContentSourceSchema

                remote_content_sources = [
                    RemoteContentSourceSchema(
                        id=config.id,
                        name=config.name,
                        type=config.__class__.__name__.replace("Config", "").lower(),
                        metadata=config.metadata,
                    )
                    for config in remote_configs
                ]
        from agno.os.routers.knowledge.refresh import _collection_refresh

        return ConfigResponseSchema(
            refresh=await _collection_refresh(agent_os, knowledge) if agent_os is not None else None,
            readers=reader_schemas,
            vector_dbs=vector_dbs,
            readersForType=types_of_readers,
            chunkers=chunkers_dict,
            filters=filters,
            remote_content_sources=remote_content_sources,
            unavailable_readers=unavailable_readers or None,
            unavailable_chunkers=unavailable_chunkers or None,
        )

    @router.get(
        "/knowledge/{knowledge_id}/sources/{source_id}/files",
        response_model=SourceFilesResponseSchema,
        status_code=200,
        operation_id="list_source_files",
        summary="List Files in Source",
        description=(
            "List available files and folders in a specific content source. Supports pagination and folder navigation."
        ),
        responses={
            200: {
                "description": "Files listed successfully",
                "content": {
                    "application/json": {
                        "example": {
                            "source_id": "company-s3",
                            "source_name": "Company Documents",
                            "prefix": "reports/",
                            "folders": [{"prefix": "reports/2024/", "name": "2024", "is_empty": False}],
                            "files": [
                                {
                                    "key": "reports/annual-summary.pdf",
                                    "name": "annual-summary.pdf",
                                    "size": 102400,
                                    "last_modified": "2024-01-15T10:30:00Z",
                                    "content_type": "application/pdf",
                                }
                            ],
                            "meta": {"page": 1, "limit": 100, "total_pages": 1, "total_count": 1},
                        }
                    }
                },
            },
            404: {"description": "Knowledge base or content source not found", "model": NotFoundResponse},
            400: {"description": "Unsupported source type", "model": BadRequestResponse},
        },
    )
    async def list_source_files(
        request: Request,
        knowledge_id: str = Path(..., description="ID of the knowledge base"),
        source_id: str = Path(..., description="ID of the content source"),
        prefix: Optional[str] = Query(default=None, description="Path prefix to filter files"),
        limit: int = Query(default=100, ge=1, le=1000, description="Number of files per page"),
        page: int = Query(default=1, ge=1, description="Page number (1-indexed)"),
        delimiter: str = Query(default="/", description="Folder delimiter (enables folder grouping)"),
        db_id: Optional[str] = Query(default=None, description="The ID of the database to use"),
    ) -> SourceFilesResponseSchema:
        knowledge = get_knowledge_instance(knowledge_instances, db_id, knowledge_id)

        if isinstance(knowledge, RemoteKnowledge):
            raise HTTPException(status_code=501, detail="Source file listing not yet supported for RemoteKnowledge")

        # Get the config for this source
        config = knowledge._get_remote_config_by_id(source_id)
        if config is None:
            raise HTTPException(status_code=404, detail=f"Content source not found: {source_id}")

        # Only S3 sources support file listing
        if not isinstance(config, S3Config):
            raise HTTPException(
                status_code=400,
                detail=f"Source type '{type(config).__name__}' does not support file listing.",
            )

        try:
            result = await config.alist_files(
                prefix=prefix,
                delimiter=delimiter,
                limit=limit,
                page=page,
            )
        except ImportError as e:
            raise HTTPException(status_code=500, detail=str(e))
        except Exception as e:
            error_str = str(e)
            if "NoSuchBucket" in error_str:
                raise HTTPException(
                    status_code=404,
                    detail=f"Bucket '{config.bucket_name}' does not exist",
                )
            if "NoCredentials" in error_str or "InvalidAccessKeyId" in error_str:
                raise HTTPException(
                    status_code=401,
                    detail="Invalid or missing AWS credentials for this source",
                )
            log_error(f"Error listing files from {type(config).__name__}: {str(e)}")
            raise HTTPException(status_code=500, detail=f"Failed to list files: {error_str}")

        return SourceFilesResponseSchema(
            source_id=source_id,
            source_name=config.name,
            prefix=prefix or "",
            folders=[
                SourceFolderSchema(
                    prefix=folder["prefix"],
                    name=folder["name"],
                    is_empty=folder["is_empty"],
                )
                for folder in result.folders
            ],
            files=[
                SourceFileSchema(
                    key=file["key"],
                    name=file["name"],
                    size=file["size"],
                    last_modified=file["last_modified"],
                    content_type=file["content_type"],
                )
                for file in result.files
            ],
            meta=PaginationInfo(
                page=result.page,
                limit=result.limit,
                total_count=result.total_count,
                total_pages=result.total_pages,
            ),
        )

    return router


def _default_file_reader(knowledge: Knowledge, content: Content) -> Optional[Reader]:
    """Pick the reader Knowledge would use for the upload's file data."""
    if isinstance(content.file_data, FileData) and content.file_data.type:
        reader_hint = content.file_data.type
        if content.file_data.filename:
            ext = PurePath(content.file_data.filename).suffix.lower()
            if ext:
                reader_hint = ext
        return knowledge._select_reader(reader_hint)
    if isinstance(content.file_data, str):
        return knowledge.text_reader
    return None


def _default_url_reader(knowledge: Knowledge, content: Content) -> Optional[Reader]:
    """Pick the reader Knowledge would use for the upload's URL."""
    if not (isinstance(content.url, str) and content.url):
        return None
    parsed_url = urlparse(content.url)
    if not (parsed_url.scheme and parsed_url.netloc):
        return None
    file_extension = PurePath(parsed_url.path).suffix.lower()
    if is_sitemap_url(content.url):
        return knowledge.sitemap_reader
    if file_extension:
        reader, _ = knowledge._select_reader_by_extension(file_extension)
        return reader
    return knowledge.website_reader


def _reader_with_chunker(
    knowledge: Knowledge,
    reader: Reader,
    chunker: str,
    chunk_size: Optional[int],
    chunk_overlap: Optional[int],
) -> Reader:
    """Copy the reader and set this upload's chunker on the copy, so shared readers stay untouched."""
    reader = copy.copy(reader)
    chunker_kwargs: Dict[str, Any] = {}
    if chunker.strip() == ChunkingStrategyType.SEMANTIC_CHUNKER.value:
        kb_embedder = getattr(knowledge.vector_db, "embedder", None) if knowledge.vector_db is not None else None
        if isinstance(kb_embedder, (Embedder, str)):
            chunker_kwargs["embedder"] = kb_embedder
    reader.set_chunking_strategy_from_string(chunker, chunk_size=chunk_size, overlap=chunk_overlap, **chunker_kwargs)
    return reader


async def process_content(
    knowledge: Knowledge,
    content: Content,
    reader_id: Optional[str] = None,
    chunker: Optional[str] = None,
    chunk_size: Optional[int] = None,
    chunk_overlap: Optional[int] = None,
):
    """Background task to process the content"""

    try:
        if reader_id:
            reader = None
            # Use get_readers() to ensure we get a dict (handles list conversion)
            custom_readers = knowledge.get_readers()
            if custom_readers and reader_id in custom_readers:
                reader = custom_readers[reader_id]
                log_debug(f"Found custom reader: {reader.__class__.__name__}")
            else:
                # Try to resolve from factory readers
                key = reader_id.lower().strip().replace("-", "_").replace(" ", "_")
                candidates = [key] + ([key[:-6]] if key.endswith("reader") else [])
                for cand in candidates:
                    try:
                        reader = ReaderFactory.create_reader(cand)
                        log_debug(f"Resolved reader from factory: {reader.__class__.__name__}")
                        break
                    except Exception:
                        continue
            if reader:
                content.reader = reader
            else:
                log_debug(f"Could not resolve reader with id: {reader_id}")
        file_reader: Optional[Reader] = None
        url_reader: Optional[Reader] = None
        if chunker and content.reader is None:
            file_reader = _default_file_reader(knowledge, content)
            url_reader = _default_url_reader(knowledge, content)
            if file_reader is None or url_reader is None:
                content.reader = file_reader or url_reader
                file_reader = url_reader = None
        if chunker and content.reader:
            content.reader = _reader_with_chunker(knowledge, content.reader, chunker, chunk_size, chunk_overlap)
            log_debug(f"Set chunking strategy: {chunker}")

        if file_reader is not None and url_reader is not None and chunker:
            # A URL and a file in one upload each load with their own default reader
            content.reader = _reader_with_chunker(knowledge, url_reader, chunker, chunk_size, chunk_overlap)
            log_debug(f"Using reader for URL: {content.reader.__class__.__name__}")
            await knowledge._aload_from_url(content, upsert=False, skip_if_exists=True)
            content.reader = _reader_with_chunker(knowledge, file_reader, chunker, chunk_size, chunk_overlap)
            log_debug(f"Using reader for file: {content.reader.__class__.__name__}")
            await knowledge._aload_from_content(content, upsert=False, skip_if_exists=True)
        else:
            log_debug(f"Using reader: {content.reader.__class__.__name__}")
            await knowledge._aload_content(content, upsert=False, skip_if_exists=True)
        log_info(f"Content {content.id} processed successfully")
    except Exception as e:
        log_info(f"Error processing content: {e}")
        # Mark content as failed in the contents DB
        try:
            from agno.knowledge.content import ContentStatus as KnowledgeContentStatus

            content.status = KnowledgeContentStatus.FAILED
            content.status_message = str(e)
            # Use async patch method if contents_db is an AsyncBaseDb, otherwise use sync patch method
            if knowledge.contents_db is not None and isinstance(knowledge.contents_db, AsyncBaseDb):
                await knowledge.apatch_content(content)
            else:
                knowledge.patch_content(content)

        except Exception:
            # Swallow any secondary errors to avoid crashing the background task
            pass
