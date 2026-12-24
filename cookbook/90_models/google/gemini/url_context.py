"""Compare two recipes with Gemini's URL context tool."""

from agno.agent import Agent
from agno.models.google import Gemini

if __name__ == "__main__":
    agent = Agent(model=Gemini(id="gemini-3.7-flash", url_context=True))
    first = "https://www.foodnetwork.com/recipes/ina-garten/perfect-roast-chicken-recipe-1940592"
    second = "https://www.allrecipes.com/recipe/83557/juicy-roasted-chicken/"

    agent.print_response(
        f"Compare the ingredients and cooking times at {first} and {second}. "
        "If you can't read a page, tell me which one."
    )
