"""Run the image search app on http://127.0.0.1:7777/ui."""

from pathlib import Path

from agno.os import AgentOS
from fastapi import FastAPI
from fastapi.responses import FileResponse


def create_app() -> FastAPI:
    """Connect the gallery and ingest workflow to the same knowledge base."""
    from ._db import get_knowledge
    from ._settings import PUBLIC_DIR
    from .workflows._ingest import create_ingest_workflow

    base_app = FastAPI(title="Image Search")

    @base_app.get("/ui", include_in_schema=False)
    def serve_ui() -> FileResponse:
        return FileResponse(PUBLIC_DIR / "index.html")

    agent_os = AgentOS(
        id="image_search",
        name="Image Search",
        knowledge=[get_knowledge()],
        workflows=[create_ingest_workflow()],
        base_app=base_app,
    )
    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "28_image_search.run:create_app",
        factory=True,
        app_dir=str(Path(__file__).resolve().parents[1]),
        host="127.0.0.1",
        port=7777,
    )
