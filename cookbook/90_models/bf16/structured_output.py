"""
BF16 Structured Output
======================

Return a typed Pydantic object using bf16.ai's native JSON schema support.
"""

from agno.agent import Agent
from agno.models.bf16 import BF16
from pydantic import BaseModel, Field


class SecurityFinding(BaseModel):
    severity: str = Field(..., description="One of low, medium, high, critical.")
    summary: str = Field(..., description="Short summary of the finding.")
    remediation_steps: list[str] = Field(..., description="Concrete fix steps.")


agent = Agent(
    model=BF16(id="deepseek/deepseek-v4.1-flash-uncensored", reasoning_effort="none"),
    output_schema=SecurityFinding,
)

if __name__ == "__main__":
    agent.print_response(
        "Audit this snippet for authorization issues: app.post('/admin/delete', (req, res) => db.delete(req.body.id));"
    )
