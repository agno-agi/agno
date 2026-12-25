"""Serve the package extractor at http://127.0.0.1:8001/docs."""

import uvicorn
from agno.os import AgentOS
from extract import extractor

agent_os = AgentOS(agents=[extractor])
app = agent_os.get_app()

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8001)
