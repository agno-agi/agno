# Public data

Find a route, weather report, news story or catalog entry. Run the examples from the repository root.

## Look up a place, route or catalog entry

Pick one script from the table and run it from the repository root. Install `agno openai` and set `OPENAI_API_KEY`. Spotify uses Claude, so install `agno anthropic` and set `ANTHROPIC_API_KEY` for that example. Add the packages and credentials in the chosen row. Live runs send queries to the service and share prompts and tool results with the model provider. Usage and data charges may apply. Use public locations and queries. One agent tool call can involve several service requests.

| Example | Additional packages | Setup and variations |
| --- | --- | --- |
| [OpenWeather](openweather_tools.py) | `requests` | Set `OPENWEATHER_API_KEY`. Read current conditions in Tokyo, or try `--city Oslo,NO --units imperial`. Use `--view forecast` for eight three-hour intervals or `--view air` for pollutant readings. Each lookup uses the first geocoding match. |
| [OpenRouteService](openrouteservice_tools.py) | `httpx` | Set `ORS_API_KEY`. Check the driving distance from Berlin to Amsterdam. Try `--mode cycle`, or `--mode matrix` to add Paris and compare routes in both directions. |
| [Google Maps](google_maps_tools.py) | `googlemaps google-maps-places` | Set `GOOGLE_MAPS_API_KEY` and configure [Application Default Credentials](https://docs.cloud.google.com/docs/authentication/client-libraries). Both clients initialize on every run. Enable billing and Places API (New) for the museum search. It requests all place fields, including reviews. Use `--view geocode` with the Geocoding API or `--view directions` with an eligible legacy Directions API project. |
| [YouTube captions](youtube_tools.py) | `youtube-transcript-api` | Replace `VIDEO_ID` with the 11-character ID of a talk whose captions you can share. The toolkit fetches the transcript and sends up to the first 4,000 characters to OpenAI. English is the default. Try `--language es` for captions available in Spanish. |
| [Spotify catalog](spotify_tools.py) | `httpx` | Set `SPOTIFY_TOKEN` to an access token that can search the catalog. Use `--query ambient` to change the search. Claude receives titles, artists and albums from up to five US results. Playback and playlist editing stay disabled. |
| [Custom API](custom_api_tools.py) | `requests` | No service key. Read the Dog CEO breed directory and show the terrier sub-breeds. Try `--breed hound`. The script fixes the GET endpoint in Python and filters the response locally. |
| [Unsplash credits](unsplash_tools.py) | None | Set `UNSPLASH_ACCESS_KEY`. Find photographer credits and page links for up to three mountain photos. Try `--orientation portrait`. The lookup fetches metadata only and leaves download tracking disabled. |

```bash
python cookbook/91_tools/public_data/openweather_tools.py
python cookbook/91_tools/public_data/openrouteservice_tools.py
python cookbook/91_tools/public_data/google_maps_tools.py
python cookbook/91_tools/public_data/youtube_tools.py VIDEO_ID
python cookbook/91_tools/public_data/spotify_tools.py
python cookbook/91_tools/public_data/custom_api_tools.py
python cookbook/91_tools/public_data/unsplash_tools.py
```

## Read Hacker News

Install `agno openai httpx` and set `OPENAI_API_KEY`. Model calls can incur charges.

### [Use the Hacker News toolkit](hackernews_tools.py)

Only the top stories tool is enabled. Look for a product link or an explanation that none of the returned stories mentioned a launch. Try another topic.

```bash
.venvs/demo/bin/python cookbook/91_tools/public_data/hackernews_tools.py
```

For [tool exceptions](../exceptions/), [hooks](../tool_hooks/) and [adding a tool later](../tool_configuration/), start with the example commands in each folder. More [guide examples](../../99_docs/tools/) cover injected arguments, confirmation and replacing a team’s tools.

## Read from a test account

Use test accounts with read permissions. Provider calls can incur charges. For the agent examples, install `openai` and set `OPENAI_API_KEY` as well. Those examples send the tool results to the model, which can include workspace or repository data.

| Example | Mode | Additional package | Settings | What to try |
| --- | --- | --- | --- | --- |
| [Find a GIF link](giphy_tools.py) | Agent | `httpx` | `GIPHY_API_KEY` | Try a different occasion. The script searches for an existing GIF and does not send a message. |
| [Read a subreddit](reddit_tools.py) | Agent | `praw` | `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`, `REDDIT_USER_AGENT` | Use a descriptive user agent. Try a different public subreddit. Only the top-posts tool is available. |

## Look up a profile on X

Install `agno openai tweepy`. Set `OPENAI_API_KEY` and `X_BEARER_TOKEN` for a developer app that can read profiles. API calls can incur charges. The default [X example](x_tools.py) exposes only the public profile lookup. Change the username in the question to try another account.

```bash
.venvs/demo/bin/python cookbook/91_tools/public_data/x_tools.py
```

Append `--home` to switch to the home timeline. This sends posts to the model. Use a test account and set `X_CONSUMER_KEY`, `X_CONSUMER_SECRET`, `X_ACCESS_TOKEN` and `X_ACCESS_TOKEN_SECRET` with timeline access. The toolkit can omit author details or fail on an empty timeline. Neither mode exposes posting or messaging.
