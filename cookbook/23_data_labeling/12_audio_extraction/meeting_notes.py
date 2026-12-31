"""Meeting-shape extraction: attendees, topics, action items. The standard
shape used by note-taking integrations.
"""

from typing import List, Optional

import requests
from agno.agent import Agent
from agno.media import Audio
from pydantic import BaseModel, Field


class ActionItem(BaseModel):
    owner: str = Field(..., description="Person responsible, as named in the meeting")
    description: str = Field(..., description="What they committed to do")
    due_date: Optional[str] = Field(None, description="ISO yyyy-mm-dd if mentioned")


class MeetingNotes(BaseModel):
    attendees: List[str] = Field(
        default_factory=list, description="Speakers identifiable in the audio"
    )
    topics: List[str] = Field(
        default_factory=list, description="Main topics discussed, in order"
    )
    action_items: List[ActionItem] = Field(default_factory=list)


instructions = """\
Listen to the meeting audio and produce structured notes. Only include
action items that are explicitly assigned to a named person - skip vague
group asks. Only include attendees you can actually identify from the
audio (named by another speaker or self-introduced).
"""


if __name__ == "__main__":
    agent = Agent(
        model="google:gemini-3.5-flash",
        instructions=instructions,
        output_schema=MeetingNotes,
    )
    url = "https://agno-public.s3.amazonaws.com/demo_data/sample_conversation.wav"
    response = requests.get(url, timeout=30)
    response.raise_for_status()
    audio_bytes = response.content
    run = agent.run(
        "Produce meeting notes for this recording.",
        audio=[Audio(content=audio_bytes, format="wav", mime_type="audio/wav")],
    )
    run.raise_for_status()
    if not isinstance(run.content, MeetingNotes):
        raise ValueError("Expected a MeetingNotes result.")
    print(run.content.model_dump_json(indent=2))
