"""Compare box office totals by genre using a tiny fictional CSV."""

from agno.agent import Agent
from agno.media import File
from agno.models.google import Gemini

if __name__ == "__main__":
    data = b"""title,genre,ticket_sales
Blue Kite,Drama,120
Skylight,Comedy,170
Far Field,Drama,90
"""
    agent = Agent(name="Data Analyst", model=Gemini(id="gemini-3.7-flash"))
    agent.print_response(
        "Group ticket sales by genre. Which genre sold more tickets and by how many?",
        files=[File(content=data, filename="films.csv", mime_type="text/csv")],
        stream=True,
    )
