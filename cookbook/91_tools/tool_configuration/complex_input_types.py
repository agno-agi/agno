"""Preview a task with a typed priority, due date and nested assignee."""

from datetime import date
from enum import Enum

from agno.agent import Agent
from agno.tools import tool
from pydantic import BaseModel, Field


class Priority(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class Assignee(BaseModel):
    name: str
    skills: list[str] = Field(description="Skills needed for this assignment.")


class Task(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    priority: Priority
    due: date
    assigned_to: Assignee


@tool(stop_after_tool_call=True)
def preview_task(task: Task) -> str:
    """Show the assignment without saving it."""
    person = task.assigned_to
    skills = ", ".join(person.skills)
    return f"{task.title} ({task.priority.value})\nDue {task.due.isoformat()}\nAssigned to {person.name} for {skills}"


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra", tools=[preview_task], tool_choice="required"
    )
    agent.print_response(
        "Preview a high priority task titled 'Review the sales report' due January 15, 2027. "
        "Assign it to Maya for her SQL and Python skills."
    )
