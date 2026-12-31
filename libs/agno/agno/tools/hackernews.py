import json
from typing import Any, List

import httpx

from agno.tools import Toolkit
from agno.utils.log import log_debug, logger


class HackerNewsTools(Toolkit):
    """
    HackerNews is a tool for getting top stories from Hacker News.

    Args:
        enable_get_top_stories (bool): Enable getting top stories from Hacker News. Default is True.
        enable_get_user_details (bool): Enable getting user details from Hacker News. Default is True.
        all (bool): Enable all tools. Overrides individual flags when True. Default is False.
        timeout (int): Per-request HTTP timeout in seconds. Defaults to 30.
    """

    def __init__(
        self,
        enable_get_top_stories: bool = True,
        enable_get_user_details: bool = True,
        all: bool = False,
        timeout: int = 30,
        **kwargs,
    ):
        tools: List[Any] = []
        if all or enable_get_top_stories:
            tools.append(self.get_top_hackernews_stories)
        if all or enable_get_user_details:
            tools.append(self.get_user_details)

        super().__init__(name="hackers_news", tools=tools, timeout=timeout, **kwargs)

    def get_top_hackernews_stories(self, num_stories: int = 10) -> str:
        """Use this function to get top stories from Hacker News.

        Args:
            num_stories (int): Number of stories to return. Defaults to 10.

        Returns:
            str: JSON string of top stories.
        """

        try:
            log_debug(f"Getting top {num_stories} stories from Hacker News")
            # Fetch top story IDs
            response = httpx.get("https://hacker-news.firebaseio.com/v0/topstories.json", timeout=self.timeout)
            response.raise_for_status()
            story_ids = response.json()

            # Fetch story details. A negative count would slice from the
            # end of the list, fetching nearly every top story instead of
            # none, so clamp it to zero like an explicit 0.
            stories = []
            for story_id in story_ids[: max(0, num_stories)]:
                story_response = httpx.get(
                    f"https://hacker-news.firebaseio.com/v0/item/{story_id}.json",
                    timeout=self.timeout,
                )
                story_response.raise_for_status()
                story = story_response.json()
                if story is None:
                    continue
                story["username"] = story.get("by", "unknown")
                stories.append(story)
            return json.dumps(stories)
        except Exception as e:
            logger.exception(e)
            return f"Error fetching stories: {e}"

    def get_user_details(self, username: str) -> str:
        """Use this function to get the details of a Hacker News user using their username.

        Args:
            username (str): Username of the user to get details for.

        Returns:
            str: JSON string of the user details.
        """

        try:
            log_debug(f"Getting details for user: {username}")
            response = httpx.get(
                f"https://hacker-news.firebaseio.com/v0/user/{username}.json",
                timeout=self.timeout,
            )
            response.raise_for_status()
            user = response.json()
            user_details = {
                "id": user.get("id"),
                "karma": user.get("karma"),
                "about": user.get("about"),
                "total_items_submitted": len(user.get("submitted", [])),
            }
            return json.dumps(user_details)
        except Exception as e:
            logger.exception(e)
            return f"Error getting user details: {e}"
