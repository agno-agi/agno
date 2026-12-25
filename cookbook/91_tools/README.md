# Tools

Examples for using and creating tools in Agno.

## Timers and reading public information

The timer runs locally by default. For its optional agent mode and the reading examples, install `openai` and set `OPENAI_API_KEY`. Model calls can incur charges. Treat retrieved text as untrusted input.

### [Sleep](sleep_tools.py)

Run locally to pause for two seconds. Use `--seconds 5` for a longer pause. With `--agent`, the model can request the timer through an argument-free tool. You still choose the duration. A pause blocks the calling thread.

```bash
uv pip install agno
python cookbook/91_tools/sleep_tools.py
```

### [SearXNG](searxng_tools.py)

Start a trusted SearXNG instance at `http://localhost:53153` with JSON responses enabled. The script searches for artificial intelligence. Use `--category news` or `--category science` for a narrower search. Up to five titles, URLs and snippets go to OpenAI. The instance can query external engines.

```bash
uv pip install agno openai
python cookbook/91_tools/searxng_tools.py
```

### [Jina Reader](jinareader_tools.py)

Ask for three things you can build with Agno. The agent reads a fixed GitHub URL through Jina Reader and streams its answer. The tool limits the source to 4,000 characters and marks longer results as truncated. Set `JINA_API_KEY` if your Jina account requires authentication. Try asking which projects on the page use teams.

```bash
uv pip install agno openai
python cookbook/91_tools/jinareader_tools.py
```

### [Newspaper](newspaper_tools.py)

Use Newspaper to parse Wikipedia’s article on language models. The script asks OpenAI to explain the first 4,000 characters and stops if the article cannot be read. Try asking for a definition in a single sentence. Install Newspaper3k and Newspaper4k in separate environments because both provide the `newspaper` module.

```bash
uv pip install agno openai newspaper3k lxml_html_clean
python cookbook/91_tools/newspaper_tools.py
```

### [Newspaper4k](newspaper4k_tools.py)

The script fetches a fixed Rocky Mountaineer article and shares up to 4,000 characters with OpenAI. The model cannot choose another URL. Use only content you have permission to share. The page must be accessible to Newspaper4k.

```bash
uv pip install agno openai newspaper4k lxml_html_clean
python cookbook/91_tools/newspaper4k_tools.py
```

## Preview a tool action

The four commands below run locally with `agno` installed. They preview the action even if your keys are already set. Each optional flag can incur provider charges. Check the destination before opting in. If delivery is uncertain, check the provider’s dashboard before trying again.

```bash
python cookbook/91_tools/composio_tools.py
python cookbook/91_tools/resend_tools.py
python cookbook/91_tools/whatsapp_tools.py
python cookbook/91_tools/gandr_tools.py
```

### [Composio](composio_tools.py)

The preview names the GitHub repository. For a real star, install `openai` and a compatible `composio-agno` release that exports the legacy `Action` and `ComposioToolSet` APIs. Set `OPENAI_API_KEY` and connect the intended GitHub account to Composio. Append `--star` only if you want to star `agno-agi/agno` with that account. The hook rejects a different owner or repository. Review the tool result and check the star on GitHub.

### [Resend](resend_tools.py)

Review the subject and HTML body in the preview. Install `openai` and `resend`, set `OPENAI_API_KEY` and `RESEND_API_KEY`, and set `RESEND_FROM_EMAIL` to an address on a [verified domain](https://resend.com/docs/send-with-python). To send a real email, append `--send EMAIL` with your own test address. The agent can trigger only the configured greeting. The toolkit reports the API result. Check delivery separately.

### [WhatsApp](whatsapp_tools.py)

Create an app with the WhatsApp product in the [Meta Apps dashboard](https://developers.facebook.com/apps/). Follow [Cloud API setup](https://developers.facebook.com/docs/whatsapp/cloud-api/get-started) to register a test recipient and set `WHATSAPP_ACCESS_TOKEN` and `WHATSAPP_PHONE_NUMBER_ID`. Set `WHATSAPP_RECIPIENT_WAID` to the recipient’s digits including country code. Set `WHATSAPP_VERSION` if your app needs a specific Graph API version.

Install `google-genai` and set `GOOGLE_API_KEY` for Gemini. Review the recipient in the preview and confirm the [approved template](https://developers.facebook.com/docs/whatsapp/cloud-api/guides/send-message-templates) `hello_world` is available in `en_US`. Append `--send` to send the template. Look for the message ID. Meta’s acceptance does not guarantee delivery.

### [Gandr](gandr_tools.py)

Check the output path in the preview. Install `openai`, set `OPENAI_API_KEY` and get `GANDR_API_KEY` from [Gandr](https://gandr.ai). Append `--generate` to request a spoken greeting and save it to `tmp/greeting.mp3`. The script refuses to overwrite an existing file. To try another greeting, change both the text and the output path first.

## Read from connected services and review outgoing actions

Use test accounts. The examples with `openai` require `OPENAI_API_KEY`, can incur model charges and send tool results to the model. The mail and x402scan examples run locally by default. Review each example’s permissions before connecting it to a service.

### [Atomic Mail Workflow](atomic_mail_tools.py)

Check a workshop inbox and stop on the first failed step. The default shows how to start. Set `ATOMIC_MAIL_CREDENTIALS_DIR` to a private directory outside the repository. Add `--register your-unique-name` to provision an inbox and store its API key. Use a unique username of 5–21 characters. Registration can use substantial CPU. Run again with the same name to see the inbox reused and the count of up to five messages. Adding `--send you@example.com` also sends a real reminder. Replace the address with your own test recipient. Each step has `HumanReview(on_error="fail")` so a failed registration or read stops delivery.

```bash
uv pip install agno httpx
python cookbook/91_tools/atomic_mail_tools.py
```

### [Discord Tools](discord_tools.py)

Read a Discord channel topic without reading message history. Set `DISCORD_BOT_TOKEN` and `DISCORD_CHANNEL_ID` for a test channel the bot can view. The agent sees only `get_channel_info`. Look for the name and topic. Try a channel without a topic. The bot needs no send or delete permission.

```bash
uv pip install agno requests openai
python cookbook/91_tools/discord_tools.py
```

### [Email Tools](email_tools.py)

Preview a workshop reminder before sending it through Gmail. Run without credentials to preview the subject and body. Set `RECEIVER_EMAIL`, `SENDER_NAME`, `SENDER_EMAIL` and `GMAIL_APP_PASSWORD` to deliver through a Gmail account that supports app passwords. Review the destination and text, then add `--send` to send one real email. Change the workshop time and compare the preview.

```bash
uv pip install agno
python cookbook/91_tools/email_tools.py
```

### [Google Drive](google_drive.py)

Find the five most recently edited spreadsheets by their metadata. Enable the Drive API. Use `GOOGLE_SERVICE_ACCOUNT_FILE` with access to sample files, or put OAuth client credentials in `~/.agno-google/credentials.json`. Interactive consent can cache `drive-token.json` there. Keep credential and token files private. Only `search_files` is exposed. Check the modification dates, then change the MIME type to `application/vnd.google-apps.document` to find documents.

```bash
uv pip install agno openai google-api-python-client google-auth-httplib2 google-auth-oauthlib
python cookbook/91_tools/google_drive.py
```

### [Google Sheets Tools](googlesheets_tools.py)

Count majors in ten rows of a sample spreadsheet. Enable the Sheets API. Use `GOOGLE_SERVICE_ACCOUNT_FILE` or an OAuth client file named `~/.agno-google/credentials.json`. Interactive consent can cache `sheets-token.json` there. Keep both files private. The sample ID is the part of the URL between `/d/` and the next slash. Column E holds majors. Compare the counts with `Class Data!E1:E11`, then switch to column D and ask about home states.

```bash
uv pip install agno openai google-api-python-client google-auth-httplib2 google-auth-oauthlib
python cookbook/91_tools/googlesheets_tools.py
```

### [Salesforce](salesforce_tools.py)

Inspect Contact field requirements without querying customer records. Set `SALESFORCE_USERNAME`, `SALESFORCE_PASSWORD` and `SALESFORCE_SECURITY_TOKEN` for a test org. Set `SALESFORCE_DOMAIN` to `test` for sandbox login. If SOAP login is disabled, pass `instance_url` and `session_id` from an authorized session to the constructor. The agent can only describe schema. Check how many fields were returned out of the total. The default cap is 100. Try another object or raise `max_fields` if the answer is partial. Field flags alone cannot capture all validation rules.

```bash
uv pip install agno openai simple-salesforce
python cookbook/91_tools/salesforce_tools.py
```

### [Shopify](shopify_tools.py)

Rank products by units in a sample of paid orders. Set `SHOPIFY_SHOP_NAME` to the store subdomain and `SHOPIFY_ACCESS_TOKEN` to a test shop token with `read_orders` and `read_products` access. Use the access token, never the app secret. The tool samples up to 250 paid orders and 100 line items per order, skipping variants without a product. Its value is original unit price times quantity, before discounts. Compare units over a shorter window by changing 29 to 6. Treat these figures as a sample.

```bash
uv pip install agno openai httpx
python cookbook/91_tools/shopify_tools.py
```

### [Telegram](telegram_tools.py)

Check the type and title of your bot’s configured chat. Set `TELEGRAM_TOKEN` and `TELEGRAM_CHAT_ID` for a demo bot and chat. The agent has only `get_chat`. Check the returned type and compare it with another test chat. Telegram may include personal details in metadata sent to the model even when the answer omits them.

```bash
uv pip install agno openai pyTelegramBotAPI
python cookbook/91_tools/telegram_tools.py
```

### [Webex](webex_tools.py)

Find group spaces visible to a Webex bot. Set `WEBEX_ACCESS_TOKEN` for a test bot already added to a space. The agent lists spaces without posting. Compare the group titles and read-only flags with what the bot can see. Change the prompt and instructions to show only read-only group spaces.

```bash
uv pip install agno openai webexpythonsdk
python cookbook/91_tools/webex_tools.py
```

### [x402scan MCP Tools](x402scan_mcp_tools.py)

List the tools advertised by an installed x402scan MCP server. The default prints a startup notice. To inspect a trusted local installation of `@x402scan/mcp`, use Node.js and npm from that project and add `--connect`. Server startup may create a local wallet. Use a separate unfunded profile. Compare the count with the sorted function names. The script never calls a listed tool or hands payment access to a model.

```bash
uv pip install agno mcp
python cookbook/91_tools/x402scan_mcp_tools.py
```

### [Zep](zep_tools.py)

Recall a workshop preference from the same thread in two runs. Use `ZEP_API_KEY` for a test project and replace `demo-user demo-thread` with a dedicated pair of IDs. Connecting can create the user and thread, even without `--save`. Each `--save` appends one persistent sample preference. Repeat without `--save` and add `--use-async` to compare recall. The model receives the thread messages as context and has no Zep tools. This example uses the 3.30.0 thread API. The 4.x client uses different identifiers.

```bash
uv pip install agno openai zep-cloud==3.30.0
python cookbook/91_tools/zep_tools.py demo-user demo-thread --save
```

## Review a tool's permissions

Run from the repository root with Agno installed. Only the Airflow and shell lessons use an OpenAI model. Set `OPENAI_API_KEY` for them. They send sample file content or names to OpenAI and may incur charges. Use disposable accounts and trusted service endpoints for remote examples.

| Example | Additional packages | What to try |
| --- | --- | --- |
| [Airflow](airflow_tools.py) | `openai` | Python saves a DAG in a temporary directory. The agent can only read. Check the schedule and task order. No Airflow installation is needed. |
| [Shell](shell_tools.py) | `openai sqlalchemy` | On macOS or Linux, approve a fixed `/bin/ls -1` in a temporary folder or press Enter to decline. Look for `report.txt` on approval. The working directory alone cannot restrict a command. |
| [AWS Lambda](aws_lambda_tools.py) | `boto3` | Configure a profile with `lambda:ListFunctions`. Inspect one page of names in `us-east-1`, or choose `--region eu-west-1`. Invocation is disabled. |
| [Docker](docker_tools.py) | `docker` | Use a trusted test daemon. Compare running counts with `--all`. The toolkit connects to a local socket with your permissions. |
| [Web browser](webbrowser_tools.py) | `ddgs` for search | Preview the fixed MCP introduction. Try `--search` for related results. Only `--open tab` or `--open window` requests a desktop browser, always for the fixed URL. |
| [Local Python](python_tools.py) | None | Review the Fibonacci loop before adding `--run`. It runs with your process permissions. Never pass untrusted source. |
| [Browserbase](browserbase_tools.py) | `browserbase playwright` | Set `BROWSERBASE_API_KEY` and `BROWSERBASE_PROJECT_ID`. Use `--run` to read two public pages in one hosted browser. The script disconnects in a finally block. |
| [Daytona](daytona_tools.py) | `"daytona<1"` | Set `DAYTONA_API_KEY`. Use `--run` to sort numbers in a new JavaScript sandbox. Auto-stop leaves the sandbox in your account. Review its ID and remove the example resource when done. |
| [E2B](e2b_tools.py) | `e2b-code-interpreter` with `Sandbox.create` | Set `E2B_API_KEY`. Use `--run` to return a sequence, sum and mean from a new Python sandbox. |
| [Superserve](superserve_tools.py) | `superserve` | Set `SUPERSERVE_API_KEY`. Use `--run` to inspect stdout and the exit status of the same calculation in a new microVM. |

Browserbase and the hosted code examples preview their inputs by default. Remote runs can incur charges. E2B and Superserve request shutdown in a finally block. Check your provider for remaining resources if a run is interrupted.

```bash
python cookbook/91_tools/airflow_tools.py
python cookbook/91_tools/aws_lambda_tools.py
python cookbook/91_tools/browserbase_tools.py
python cookbook/91_tools/daytona_tools.py
python cookbook/91_tools/docker_tools.py
python cookbook/91_tools/e2b_tools.py
python cookbook/91_tools/python_tools.py
python cookbook/91_tools/shell_tools.py
python cookbook/91_tools/superserve_tools.py
python cookbook/91_tools/webbrowser_tools.py
```

## Choose a media task

Install `agno openai` and the extra packages below. Set `OPENAI_API_KEY` and the provider key privately. Each command uses paid services. Run one from the repository root. The generation examples request one tool call. Check with the provider before retrying a timed-out job.

The URL examples leave files with the provider. Treat returned links as private. Nano Banana and GPT Image write new files to your temporary directory. Delete them when finished.

- [Luma](lumalabs_tools.py) needs `lumaai` and `LUMAAI_API_KEY`. Print the video URL. Add `--start` and optionally `--end` with public HTTPS image URLs you control to send those keyframes to Luma. Run `python cookbook/91_tools/lumalabs_tools.py`.
- [MiniMax](minimax_tools.py) needs `httpx` and `MINIMAX_API_KEY`. Look for the H3 video URL. Set `region` to match your account. Try asking for a vertical clip. Run `python cookbook/91_tools/minimax_tools.py`.
- [MLX Whisper](mlx_transcribe_tools.py) needs `mlx-whisper`. Use an Apple silicon Mac with `ffmpeg` and replace the path with an MP3, WAV or M4A you can share as text. MLX may download weights on first use. The transcript goes to OpenAI for a summary by topic. Run `python cookbook/91_tools/mlx_transcribe_tools.py ./talk.wav`.
- [ModelsLab](models_lab_tools.py) needs `requests` and `MODELS_LAB_API_KEY`. Check the MP4 URL and any wait estimate. Try `png` for a Flux image or `wav` for a sound effect. A future link can point to a pending job. Run `python cookbook/91_tools/models_lab_tools.py mp4`.
- [Nano Banana](nano_banana_tools.py) needs `google-genai Pillow` and `GOOGLE_API_KEY`. Look for a new image path. Try `--ratio 2:3` or add `--reference ./scene.png` to share one local PNG with Google. Run `python cookbook/91_tools/nano_banana_tools.py`.
- [GPT Image](openai_image_tools.py) uses the OpenAI key alone. Check the saved path. Try `panorama` for high quality or `icons` for two images in one request. Run `python cookbook/91_tools/openai_image_tools.py cafe`.
- [Replicate](replicate_tools.py) needs `replicate` and `REPLICATE_API_TOKEN`. Check the image URL. Change `image` to `video` for MiniMax or `hunyuan` for the pinned HunyuanVideo version. The same token configures both toolkit and SDK. Run `python cookbook/91_tools/replicate_tools.py image`.
- [WaveSpeed](wavespeed_tools.py) needs `wavespeed` and `WAVESPEED_API_KEY`. Look for a Seedream image URL. Add `--video` to choose Seedance. Run `python cookbook/91_tools/wavespeed_tools.py`.

## Check access before using a tool

Run the first three examples locally without any service credentials. Cartesia makes paid requests.

### [Inspect EVM transfer permissions](evm_tools.py)

The script creates a fresh unfunded account in memory and uses a placeholder endpoint. It converts 0.001 ETH to wei locally. No wallet settings or API keys are needed. Run again with `--disable` to remove the transfer function. The confirmation flag governs calls made through the agent. Direct Python calls would bypass that review.

```bash
uv pip install agno web3
python cookbook/91_tools/evm_tools.py
```

### [Inspect OpenCV camera permissions](opencv_tools.py)

The default lists only `capture_image`. Try `--allow video`, `--allow both` or `--allow none`. Add `--preview` and compare the tool names. Preview controls the display and does not grant or revoke access. No capture function runs.

```bash
uv pip install agno opencv-python
python cookbook/91_tools/opencv_tools.py
```

### [Inspect legacy DesiVocal tools](desi_vocal_tools.py)

The public service is retired. A placeholder key is sufficient to list the functions exposed by each local configuration. Disabling voice discovery leaves only `text_to_speech`. The script prints the configured voice ID and makes no speech request.

```bash
uv pip install agno requests
python cookbook/91_tools/desi_vocal_tools.py
```

### [Save a greeting with an existing Cartesia voice](cartesia_tools.py)

Set `CARTESIA_API_KEY`, `CARTESIA_VOICE_ID` and `OPENAI_API_KEY`. Choose an existing voice you have permission to use. The model supplies only the greeting text. Run with `--french` to request a translation. The script prints the new MP3 path. Remove the temporary file when finished. Both OpenAI and Cartesia requests can incur charges.

```bash
uv pip install agno openai cartesia
python cookbook/91_tools/cartesia_tools.py
```

## Try a local tool

Use an activated environment from the repository root. Install `agno openai`, set `OPENAI_API_KEY` and choose one example. The tools use sample data locally. The agent sends prompts and tool results to OpenAI and can incur charges.

```bash
python cookbook/91_tools/calculator_tools.py
```

- [Calculator](calculator_tools.py) prints the operations used to square the product of 10 and 5. Try `--mode full` to allow exponentiation, or `--mode exclude` to remove three advanced operations.
- [Files](file_tools.py) gives the agent four read and search tools over a temporary sample project. Compare the default listing with `--show packages` and `--show all`. Exclusions filter listings and searches. A direct read can still open an excluded file by name. Keep secrets outside the project.
- [Custom results](custom_tools.py) prints seven return types. Look for duplicate names in the list and set. Try `--async` for the async generator.
- [Custom events](custom_tool_events.py) prints a fictional customer's profile as the tool yields it, before the model finishes. Keep `stream_events=True` to receive it.

```bash
python cookbook/91_tools/file_tools.py
python cookbook/91_tools/custom_tools.py
python cookbook/91_tools/custom_tool_events.py
```

### Compare three ways to query data

Install the package for the script you choose. Each example starts fresh. Only the sample operation is available to the model. Use read-only roles and separately controlled permissions when connecting to real data.

| Example | Extra package | What to check |
| --- | --- | --- |
| [DuckDB](duckdb_tools.py) | `duckdb` | Three movie ratings average 8.5. Change a rating in the in-memory table. |
| [pandas](pandas_tools.py) | `pandas` | Look for 31,980 cents on Jan 5. Change a quantity and rerun. |
| [SQL](sql_tools.py) | `sqlalchemy` | The agent can inspect the temporary SQLite schema and request two sample rows. Night Map is 40 pages longer. |

```bash
python cookbook/91_tools/duckdb_tools.py
python cookbook/91_tools/pandas_tools.py
python cookbook/91_tools/sql_tools.py
```

### Pass settings to a tool

Install `httpx` for the [Hacker News lookup](tool_calls_accesing_agent.py). Agno supplies the calling agent. Its dependencies set the number of public stories to read. Titles and discussion links go to OpenAI. Try a count between 1 and 5. Deleted stories can reduce the result count.

```bash
python cookbook/91_tools/tool_calls_accesing_agent.py --count 2
```

See [tool hooks](tool_hooks/README.md) to observe individual calls or [advisor tools](advisor_tools/README.md) to ask another model for a review.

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
python cookbook/91_tools/openweather_tools.py
python cookbook/91_tools/openrouteservice_tools.py
python cookbook/91_tools/google_maps_tools.py
python cookbook/91_tools/youtube_tools.py VIDEO_ID
python cookbook/91_tools/spotify_tools.py
python cookbook/91_tools/custom_api_tools.py
python cookbook/91_tools/unsplash_tools.py
```

## Read calendars, issues and tasks

Pick one row and run its script from the repository root. Each example gives the model one read tool. Use a test account with access only to data you can share. A tool filter limits operations. The provider credentials determine which records the tool can access.

Install `agno openai` and set `OPENAI_API_KEY` for all examples except Todoist, which uses `agno google-genai` and `GOOGLE_API_KEY`. Add the packages and environment variables in the table. Live runs send prompts and results to the model provider and can incur charges. Keep credentials in your environment and out of prompts.

| Example | Additional packages | Environment | What to try |
| --- | --- | --- | --- |
| [Cal.com](calcom_tools.py) | `requests pytz` | `CALCOM_API_KEY`, numeric `CALCOM_EVENT_TYPE_ID` | Show upcoming bookings in New York time. The query covers the account's upcoming bookings, including titles and identifiers. |
| [GitHub](github_tools.py) | `PyGithub` | `GITHUB_ACCESS_TOKEN` | Ask for five open pull requests from `agno-agi/agno`. Override with `--repo owner/repo`. For Enterprise, set `GITHUB_BASE_URL` to the trusted API URL ending in `/api/v3`. |
| [GitLab](gitlab_tools.py) | `python-gitlab httpx` | `GITLAB_ACCESS_TOKEN` | Read one page of merge requests, including descriptions. Try `--async` or `--project group/project`. Set `GITLAB_BASE_URL` for a trusted self-managed instance. |
| [Jira](jira_tools.py) | `jira` | `JIRA_SERVER_URL`, `JIRA_USERNAME`, `JIRA_TOKEN` | Pass a key such as `DEMO-42`. Draft a question from the issue type and summary. |
| [Linear](linear_tools.py) | `requests` | `LINEAR_API_KEY` | Group one page of results by priority. The GraphQL request reads IDs, titles and priorities. |
| [Redmine](redmine_tools.py) | `python-redmine` | `REDMINE_SERVER_URL`, `REDMINE_TOKEN` | Pass a numeric issue ID. Compare the status with the percent complete. For password authentication, unset the token and set `REDMINE_USERNAME` and `REDMINE_PASSWORD`. |
| [Todoist](todoist_tools.py) | `todoist-api-python` | `TODOIST_API_TOKEN` | Pass a task ID. Gemini sees its title and due date, or an indication that it is unscheduled. |
| [Trello](trello_tools.py) | `py-trello` | `TRELLO_API_KEY`, `TRELLO_API_SECRET`, `TRELLO_TOKEN` | Pass a board ID. The toolkit fetches cards for each list. The agent sees list names and counts. |
| [Zendesk](zendesk_tools.py) | `requests` | `ZENDESK_COMPANY_NAME`, `ZENDESK_USERNAME`, `ZENDESK_PASSWORD` | Search Help Center article bodies. Use the subdomain alone, `you@example.com/token` as the username and an API token in the password variable. OAuth-only accounts need a different client. |

For example, with the corresponding credentials set, choose one of these commands. Replace the sample issue key or ID with one from your test project.

```bash
python cookbook/91_tools/calcom_tools.py
python cookbook/91_tools/github_tools.py --repo agno-agi/agno
python cookbook/91_tools/gitlab_tools.py --async
python cookbook/91_tools/jira_tools.py DEMO-42
python cookbook/91_tools/linear_tools.py
python cookbook/91_tools/redmine_tools.py 42
python cookbook/91_tools/todoist_tools.py TASK_ID
python cookbook/91_tools/trello_tools.py BOARD_ID
python cookbook/91_tools/zendesk_tools.py
```

## Explore market data

Start with [two fictional closing prices](finance/06_custom_provider.py). The default command runs locally with `agno` and needs no credentials.

```bash
python cookbook/91_tools/finance/06_custom_provider.py
```

The [FinanceTools guide](finance/README.md) shows how to switch providers, request statements and compare three tickers concurrently.

### Try one provider's toolkit

From the repository root, install `agno openai` and the extra packages below in your activated environment. Set `OPENAI_API_KEY` and check access to your selected data source. The data provider receives lookup requests and OpenAI receives prompts and tool results. Both can incur charges. Use public tickers and verify dates, units and source records independently.

| Script | Extra setup | What to try |
| --- | --- | --- |
| [OpenBB](openbb_tools.py) | Install `openbb openbb-yfinance polars`. Leave `OPENBB_PAT` unset unless you intend to sign in. | Get an AAPL quote. Try `--view search`, `--view profile` or `--view full`. Search uses OpenBB's default equity search provider. Check support and credentials for each endpoint. |
| [Yahoo Finance](yfinance_tools.py) | Install `yfinance`. | Compare the latest NVDA price with its recent closes. Try `--view analysts`, `--view overview` or `--view full` for other tool selections. |
| [Financial Datasets](financial_datasets_tools.py) | Install `requests`. Set `FINANCIAL_DATASETS_API_KEY`. Requests can use credits. | Get the latest annual AAPL income statement. Add `--balance` to compare three MSFT balance sheets. Each run exposes one statement method. Other methods in this older adapter can use outdated API contracts. |
| [Adanos](adanos_tools.py) | Install `httpx`. Set `ADANOS_API_KEY`. | One tool call requests four sources over seven complete UTC days. Check the coverage of each source. |

Run one command at a time.

```bash
python cookbook/91_tools/openbb_tools.py
python cookbook/91_tools/yfinance_tools.py
python cookbook/91_tools/financial_datasets_tools.py
python cookbook/91_tools/adanos_tools.py
```

### [Combine a quote with news](multiple_tools.py)

Install `agno openai yfinance ddgs` and set `OPENAI_API_KEY`. The agent can fetch a price and search news. It waits for both tools before streaming the answer. Compare the NVDA quote with the dates and links in the headlines. Quotes may be delayed. OpenAI receives both results and may charge for the request.

```bash
python cookbook/91_tools/multiple_tools.py
```

## Preview Google messages and meetings

To list unread subjects or upcoming meetings, follow the [Google setup](google/README.md#setup) and run `python cookbook/91_tools/google/gmail/basic.py` or `python cookbook/91_tools/googlecalendar_tools.py`. Both print results locally. Adding `--summarize` sends subjects or event titles and start times to OpenAI and can incur charges.

## Preview a tool before using a service

Run these scripts from the repository root in an activated environment. Without
a flag each prints help. The flagged commands use `OPENAI_API_KEY` and can incur
charges. See also the [temporary Morph edit](models/README.md#review-a-morph-edit).

### Run an Apify Actor

Install `agno openai requests apify-client` and set `APIFY_API_TOKEN`. Review
the selected Actor, its current inputs, permissions and pricing before running.
Only process public data you have permission to share with Apify and OpenAI.
Registration reads the current Actor schema. Jobs can incur separate charges.

```bash
python cookbook/91_tools/apify_tools.py --run web
```

[Choose an Actor](apify_tools.py) with `--run web` for research, `page` for
a single page, `places` for Prague coffee shops or `trends` for public hashtag
themes. `trip` combines a web search and a place lookup. Check the row counts
and sources. Asking for a small result set does not enforce a spending limit.

[Limit a job search](apify_tools_job_search.py) with a hook that clamps
`maxJobs` to 1–10 and trims each returned job to five fields. This assumes the
selected Actor still supports that parameter and those fields.

```bash
python cookbook/91_tools/apify_tools_job_search.py --run
```

### Preview an SES newsletter

Install `agno openai boto3 httpx`. [Review the proposed email](aws_ses_tools.py)
before the tool executes. The script fetches up to three public Hacker News
stories and sends their titles and links to OpenAI. It stops at the Agno
confirmation step and prints the draft. No SES send permission is needed.
Use a clean development environment since Boto3 can read local AWS configuration.

```bash
python cookbook/91_tools/aws_ses_tools.py --preview
```

### Save one preference in Mem0

Install `agno openai mem0ai` and set `MEM0_API_KEY` for a dedicated project.
Leave `MEM0_ORG_ID` and `MEM0_PROJECT_ID` unset. [Save the sample](mem0_tools.py)
to a fresh user ID. The script prints the ID and the service response.
A pending write may take time to appear and the record remains in the project.

```bash
python cookbook/91_tools/mem0_tools.py --save
```

Only `add_memory` is exposed. With `mem0ai` 2.0.7, the toolkit's search and list
methods still pass a top-level `user_id` that the Platform SDK rejects. For
those reads use an explicit user filter in the SDK. The toolkit's delete-all
operation affects every memory for the user.

## Compare search providers

Choose one script. Use public search terms, set `OPENAI_API_KEY` and the
provider key below, and install the listed packages in your environment.
Both model calls and searches can incur charges. Open the cited pages to
check dates and claims. Each example limits the agent to one search tool call.

| Script | Install with `uv pip install` | Key | What to try |
| --- | --- | --- | --- |
| [Search with Brave](bravesearch_tools.py) | `agno openai brave-search` | `BRAVE_API_KEY` | The toolkit requests up to four English web results. Results contain titles, links and descriptions. Check publication dates at the source because the web endpoint has no news-only filter here. |
| [Search with Perplexity](perplexity_tools.py) | `agno openai httpx` | `PERPLEXITY_API_KEY` | Run again with `--filtered` to request the past week from Reuters, CNBC and Bloomberg. Verify the dates on the linked pages. |
| [Choose a SerpApi search engine](serpapi_tools.py) | `agno openai google-search-results` | `SERP_API_KEY` | The default exposes Google search. Add `--youtube` to return video links without downloading or playing them. |
| [Choose a Serper search source](serper_tools.py) | `agno openai requests` | `SERPER_API_KEY` | The default uses news. Try `--source web` or `--source scholar` and compare the source URLs. Page scraping is disabled in the example. |
| [Filter You.com results](youcom_tools.py) | `agno openai httpx` | `YDC_API_KEY` | Add `--filtered` to limit sources to CNBC, Reuters and Bloomberg. The toolkit logs search results with `show_results=True`. Live crawling is off. Use `freshness="week"` for a time filter. |
| [Search arXiv abstracts](arxiv_tools.py) | `agno openai arxiv pypdf` | No search key | Search abstracts without downloading PDFs. Compare the arXiv IDs with the source links. |
| [Filter news sources with Exa](exa_tools.py) | `agno openai exa-py` | `EXA_API_KEY` | Check the domains in the answer. Add `--open-search` to remove the domain restriction. |
| [Choose a web search backend](websearch_tools.py) | `agno openai ddgs` | No search key | Try `--backend duckduckgo` for web results or `--news` to search news. Check which sources appear in each run. |
| [Select a Scavio provider](scavio_tools.py) | `agno openai "scavio>=0.4.0"` | `SCAVIO_API_KEY` | Google web search is the default. Add `--youtube` to find video links. Only the selected search tool is exposed. |
| [Search or extract with Sofya](sofya_tools.py) | `agno openai requests` | `SOFYA_API_KEY` | The default searches snippets. Add `--extract` to read the public Python documentation. Research is disabled. |
| [Search or extract with Tavily](tavily_tools.py) | `agno openai tavily-python` | `TAVILY_API_KEY` | Use `--extract` to read the Python venv page. For a deeper extraction with image URLs, add `--advanced`. |

Run from the repository root. Compare the returned sources and URLs when you change a filter.

```bash
python cookbook/91_tools/arxiv_tools.py
python cookbook/91_tools/exa_tools.py
python cookbook/91_tools/websearch_tools.py
python cookbook/91_tools/scavio_tools.py
python cookbook/91_tools/sofya_tools.py
python cookbook/91_tools/tavily_tools.py
python cookbook/91_tools/bravesearch_tools.py
python cookbook/91_tools/perplexity_tools.py --filtered
python cookbook/91_tools/serpapi_tools.py --youtube
python cookbook/91_tools/serper_tools.py --source scholar
python cookbook/91_tools/youcom_tools.py --filtered
```

### [Compare Keenable search and page reading](keenable_tools.py)

Install `agno openai httpx` and set `OPENAI_API_KEY`. Search for Python 3.13 release notes in Markdown or JSON, then compare with the first 6,000 characters of the fixed public documentation page. Leave `KEENABLE_API_KEY` unset for public access or supply it for authenticated requests. Use the default endpoint unless you trust the configured `KEENABLE_API_URL`. Keenable receives the query or URL and OpenAI receives the results. Charges may apply.

```bash
python cookbook/91_tools/keenable_tools.py
python cookbook/91_tools/keenable_tools.py --view json
python cookbook/91_tools/keenable_tools.py --view page
```

## Search, read and index public sources

Run one example from the repository root. Install `agno openai` and the
packages in its row. Set `OPENAI_API_KEY` and any variables listed below.
Each example makes live requests. Model calls, embeddings and provider
operations can incur charges. Only use content you can share with the providers.

```bash
uv pip install -U agno openai ddgs
python cookbook/91_tools/websearch_tools_advanced.py --region uk-en --period m
```

| Example | Additional packages | Additional variables | What to compare |
| --- | --- | --- | --- |
| [Compare DDGS search settings](websearch_tools_advanced.py) | `ddgs` | None | Try `--region uk-en --period m --backend duckduckgo` for a month of results. Run `--news --period d` for daily news. News requires the automatic backend and a daily, weekly or monthly window. |
| [Filter Tavily results](tavily_tools_advanced.py) | `tavily-python` | `TAVILY_API_KEY` | Search arXiv and GitHub over the past month with a US preference. Switch to `--news` for three days of news without domain restrictions. |
| [Choose a Serply source](serply_tools.py) | `requests` | `SERPLY_API_KEY` | Search the web for urban heat islands. Compare `--source news` and `--source scholar` to see which sources and metadata appear. |
| [Compare Baidu queries](baidusearch_tools.py) | `baidusearch pycountry` | None | Look for two printed queries on papermaking. The model chooses the Chinese and English wording. The provider receives only the query and a limit of five results. |
| [Find PubMed abstracts](pubmed_tools.py) | `httpx` | `NCBI_EMAIL` | Use a contact email that NCBI can receive. Search for three papers on open access publishing. Compare the default citation links with `--compact`, which omits URLs. |
| [Choose an Oxylabs lookup](oxylabs_tools.py) | `oxylabs` | `OXYLABS_USERNAME`, `OXYLABS_PASSWORD` | Start with Google reviews. Use `--lookup product` for one ASIN, `--lookup compare` for US and UK listings or `--lookup page` to read the Agno overview as Markdown. |
| [Search and read with Spider](spider_tools.py) | `spider-client` | `SPIDER_API_KEY` | Find Python documentation. Add `--read` to request a Markdown scrape of the first result. Crawling stays off. |
| [Choose an Anakin operation](anakin_tools.py) | `httpx` | `ANAKIN_API_KEY` | Use `--mode search` for results, `--mode scrape` to read a guide or `--mode map` to list site links. The latter two submit jobs and poll for completion. |
| [Summarize an Agno guide](website_tools.py) | `beautifulsoup4 httpx` | None | Use a fixed starting URL so the agent can call the tool without passing a web address. The reader can follow links and return several documents. |
| [Search a website and a local PDF](website_tools_knowledge.py) | `beautifulsoup4 httpx qdrant-client pypdf` | None | Index the guide in memory with Qdrant. Add `--pdf path/to/file.pdf` to include a local text PDF. Use only content you can share with OpenAI for embeddings and answers. |
| [Follow an llms.txt index](llms_txt_tools.py) | `beautifulsoup4 httpx` | None | Read an index and one page on `docs.agno.com`. Compare the printed URLs with the source cited in the answer. |
| [Index pages from llms.txt](llms_txt_tools_knowledge.py) | `beautifulsoup4 httpx qdrant-client` | None | Load up to three pages from the index, skipping optional entries. Check the chunk count and the agent’s search query. The in-memory Qdrant collection lasts one run and uses OpenAI embeddings. |
| [Read or index Wikipedia](wikipedia_tools.py) | `wikipedia qdrant-client` | None | Get the summary of the article on machine learning. Use `--index` to embed the summary with OpenAI, search it in memory with Qdrant and print the chunk count. |

The indexed examples use a fresh in-memory collection. Nothing needs to be
started or deleted in a separate database. Inspect the source URLs before
relying on a summary.

## Compare a knowledge catalog with a search

Install `agno openai qdrant-client` and set `OPENAI_API_KEY`. Both scripts create a fresh in-memory Qdrant collection and close it on exit. OpenAI processes sample text for embeddings and model responses. Charges may apply.

- [Inspect a catalog](knowledge_management_tools.py). Python loads a returns policy. The operator can only list content records. Check the policy name and status.
- [Search shared knowledge](knowledge_tool.py). An agent and a team each add one approved fact in Python. The receptionist can only search. Look for both the 2 PM check-in and 6 PM pickup times.

```bash
python cookbook/91_tools/knowledge_management_tools.py
python cookbook/91_tools/knowledge_tool.py
```

## Inspect a database or plot local data

Run from the repository root with Agno installed. The database examples send schema metadata to a model and can incur charges. Use small test databases and read-only accounts.

- For BigQuery, install `google-cloud-bigquery google-genai`, configure Application Default Credentials and enable BigQuery and Vertex AI. Set `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION` for Vertex AI and `BIGQUERY_DATASET` to the dataset ID.
- For Neo4j, install `neo4j openai`. Set `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD` and `OPENAI_API_KEY`. Set `NEO4J_DATABASE` if the database name differs from `neo4j`.
- For the local chart, install `matplotlib`. It writes a PNG without calling a model.

### [List PostgreSQL tables or describe one](postgres_tools.py)

Install `openai "psycopg[binary]"`. Set `OPENAI_API_KEY`, `PGHOST`, `PGDATABASE` and `PGUSER`. Configure libpq authentication and set `PGPORT` if needed. List names in `public` or choose a table to inspect columns, types and nullability. Replace the sample names below. Use a simple lowercase schema name.

```bash
python cookbook/91_tools/postgres_tools.py
python cookbook/91_tools/postgres_tools.py --schema reports --table orders
```

### [Describe an Amazon Redshift table](redshift_tools.py)

Install `openai redshift-connector`. Set `OPENAI_API_KEY`, `REDSHIFT_HOST` and `REDSHIFT_DATABASE`. Use `REDSHIFT_USER` and `REDSHIFT_PASSWORD` for password authentication. For `--iam`, configure AWS credentials and `AWS_REGION`. For a provisioned cluster also set `REDSHIFT_CLUSTER_IDENTIFIER` and `REDSHIFT_DB_USER`. Omit the cluster identifier for Serverless. Replace `orders` with a visible table and `reports` with your schema. The default schema is `public`.

```bash
python cookbook/91_tools/redshift_tools.py orders
python cookbook/91_tools/redshift_tools.py orders --schema reports --iam
```

Both scripts give the model one fixed metadata lookup with no input arguments. They send the results to OpenAI. Only use metadata you can share and grant the database user read-only access.

### [Explore BigQuery table metadata](google_bigquery_tools.py)

Use Gemini on Vertex AI to list tables and inspect one table’s column names. Try a small dataset you can share with Vertex AI. The agent can list tables and describe a table. It cannot issue a SQL query through this toolkit.

```bash
python cookbook/91_tools/google_bigquery_tools.py
```

### [Inspect a Neo4j graph](neo4j_tools.py)

Use schema information to explain one relationship in a graph. Try a test graph with two connected labels. The agent exposes only get_schema and sends the schema to OpenAI.

```bash
python cookbook/91_tools/neo4j_tools.py
```

### [Plot quarterly sales](visualization_tools.py)

Create a chart from four sample values without a model or API key. The command prints an absolute path to sales.png in a new sales- directory under the working directory. Add --line to plot the same values as a trend. Each run keeps a separate folder.

```bash
python cookbook/91_tools/visualization_tools.py
```

## Tool Types

| Type | Description |
|:-----|:------------|
| **Built-in Tools** | Pre-built toolkits (YFinance, DuckDuckGo, etc.) |
| **Custom Tools** | Your own tools with @tool decorator |
| **MCP Tools** | Model Context Protocol servers |
| **Async Tools** | Async tool execution |

## Look up information without changing an account

Start with the [redirect example](web_tools.py). It sends a HEAD request to the Python website and prints the final URL.

```bash
uv pip install agno httpx
python cookbook/91_tools/web_tools.py
```

Use test accounts with read permissions. Provider calls can incur charges. For the agent examples, install `openai` and set `OPENAI_API_KEY` as well. Those examples send the tool results to the model, which can include workspace or repository data. The four direct lookups run without a model.

| Example | Mode | Additional package | Settings | What to try |
| --- | --- | --- | --- | --- |
| [Review open pull requests](bitbucket_tools.py) | Agent | `requests` | `BITBUCKET_USERNAME`, `BITBUCKET_TOKEN`, `BITBUCKET_WORKSPACE`, `BITBUCKET_REPO_SLUG` | Use an Atlassian account email, a scoped API token, a workspace name and a repository slug. Try a second repository you can read. |
| [Look up a brand](brandfetch_tools.py) | Agent | `httpx` | `BRANDFETCH_API_KEY` | Use `--search` with `BRANDFETCH_CLIENT_ID` to search by name. The default domain lookup uses `BRANDFETCH_API_KEY`. |
| [List ClickUp spaces](clickup_tools.py) | Agent | `requests` | `CLICKUP_API_KEY`, `MASTER_SPACE_ID` | Use the workspace ID for `MASTER_SPACE_ID`. Compare the IDs with the spaces in your workspace. |
| [Find Confluence spaces](confluence_tools.py) | Agent | `atlassian-python-api` | `CONFLUENCE_URL`, `CONFLUENCE_USERNAME`, `CONFLUENCE_API_KEY` | Use a test site with a small number of spaces. Compare the returned keys with your space directory. |
| [Find a GIF link](giphy_tools.py) | Agent | `httpx` | `GIPHY_API_KEY` | Try a different occasion. The script searches for an existing GIF and does not send a message. |
| [Read a subreddit](reddit_tools.py) | Agent | `praw` | `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`, `REDDIT_USER_AGENT` | Use a descriptive user agent. Try a different public subreddit. Only the top-posts tool is available. |
| [List public Slack channels](slack_tools.py) | Agent | `"agno[slack]"` | `SLACK_TOKEN` | Use a test workspace and a bot with `channels:read`. The example does not read message history or post a message. |
| [Follow a public redirect](web_tools.py) | Direct | `httpx` | None | Use a trusted public URL. If the destination matches the input, there may be no redirect or the request may have failed. |
| [Check carrier details](plivo_tools.py) | Direct | `plivo` | `PLIVO_AUTH_ID`, `PLIVO_AUTH_TOKEN`, `PLIVO_LOOKUP_NUMBER` | Set `PLIVO_LOOKUP_NUMBER` to your own number in E.164 format. A lookup can incur charges and Plivo can log the number. |
| [Count message statuses](twilio_tools.py) | Direct | `twilio` | `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` | The lookup reads message records locally. Only status counts are printed. No phone number or message text is sent to a model. |
| [List scheduled meetings](zoom_tools.py) | Direct | `requests` | `ZOOM_ACCOUNT_ID`, `ZOOM_CLIENT_ID`, `ZOOM_CLIENT_SECRET`, `ZOOM_USER_ID` | Use a Server-to-Server OAuth app with meeting read access. Set `ZOOM_USER_ID` to the target user ID or email. Compare meeting topics and start times. |

## Write and read files

Install `agno`, `openai` and `reportlab` and set `OPENAI_API_KEY`. Model calls can incur charges. The notes example uses a new temporary directory. The PDF stays in memory unless you add `--save`, which keeps a copy in a new `workshop-*` directory under the working directory.

```bash
python cookbook/91_tools/local_file_system_tools.py
python cookbook/91_tools/file_generation_tools.py
```

Look for the saved text and PDF size. Try `--write-only` on the [notes example](local_file_system_tools.py). Python still prints the file while the agent can only write. Run the [agenda example](file_generation_tools.py) with `--save` to see its local path.

## Search the web or read a page

Run from the repository root with `OPENAI_API_KEY` set. Model calls and hosted tools can incur charges. Each script sends its question or URL to the relevant provider. Use public pages you have permission to read.

```bash
uv pip install agno openai ddgs
python cookbook/91_tools/duckduckgo_tools.py
```

Look for a link to the official Python tutorial. Change the question to look for a different language. For the other examples, install the listed packages alongside `agno` and `openai`. Set any additional key in the environment.

| Example | Packages | Additional key | What to try |
| --- | --- | --- | --- |
| [Find a Python tutorial](duckduckgo_tools.py) | `ddgs` | None | Look for a link to the official Python tutorial. Try changing the programming language. |
| [Filter recent news](duckduckgo_tools_advanced.py) | `ddgs` | None | Compare the weekly results with a one-day window by changing `timelimit` to `d`. |
| [Find sources with Linkup](linkup_tools.py) | `linkup-sdk` | `LINKUP_API_KEY` | Look for a source next to each claim. Try changing the question to ask about river water monitoring. |
| [Choose a SearchAPI engine](searchapi_tools.py) | `requests` | `SEARCHAPI_API_KEY` | Run again with `--video` to replace Google web search with YouTube. The agent gets one search tool per run. |
| [Read Seltz results](seltz_tools.py) | `seltz` | `SELTZ_API_KEY` | Compare the logged search results with the answer. Change the day and check whether both pages cover it. |
| [Search papers with Valyu](valyu_tools.py) | `valyu` | `VALYU_API_KEY` | Run with `--paper` to ask about multi-head attention within a specific paper. |
| [Read a page with AgentQL](agentql_tools.py) | `agentql playwright` | `AGENTQL_API_KEY` | Install Chromium with `python -m playwright install chromium`. This opens a visible browser. Look for the Example Domain heading. |
| [Read Markdown with Bright Data](brightdata_tools.py) | `requests` | `BRIGHT_DATA_API_KEY` | Use an active Web Unlocker zone. Set `BRIGHT_DATA_WEB_UNLOCKER_ZONE` if its name differs from `web_unlocker1`. Check the link in the answer against the page. |
| [Trim a page with Crawl4AI](crawl4ai_tools.py) | `crawl4ai playwright` | None | Install Chromium with `python -m playwright install chromium`. Use `--short` to send the first 1,000 characters instead of 5,000. |
| [Read one page with Firecrawl](firecrawl_tools.py) | `firecrawl-py` | `FIRECRAWL_API_KEY` | The default reads one page. `--crawl` submits a crawl with a requested limit of two pages and can consume extra credits. |
| [Choose an extraction format](scrapegraph_tools.py) | `scrapegraph-py` | `SGAI_API_KEY` | Compare the default structured fields with `--format markdown` or `--format html`. Check that each format yields the same heading. |
| [Extract article text with Trafilatura](trafilatura_tools.py) | `trafilatura` | None | Use `--metadata` for JSON with metadata. Compare the details available in each result. |

## Write a tool or use a toolkit

Install `agno`, `openai` and `httpx` and set `OPENAI_API_KEY`. Run from the repository root. Model calls can incur charges. The examples read public Hacker News stories.

### [Review paused schedules](scheduler_tools.py)

Install `agno[scheduler]` and `sqlalchemy` too. Ask an agent to inspect a paused Friday recap in temporary SQLite. Its only tool lists schedules. The model call can incur charges. No scheduler runs.

```bash
python cookbook/91_tools/scheduler_tools.py
```

Look for Friday at 16:00 UTC. Change the cron expression to try another time. To create a schedule from a request, run the [AgentOS scheduling preview](../05_agent_os/12_scheduler/README.md#schedulertools).

### [Use a Python function as a tool](python_function_as_tool.py)

Agno exposes the function signature and docstring to the model. The function limits each lookup to five stories and links to the discussions. Try asking for two.

```bash
.venvs/demo/bin/python cookbook/91_tools/python_function_as_tool.py
```

### [Use the Hacker News toolkit](hackernews_tools.py)

Only the top stories tool is enabled. Look for a product link or an explanation that none of the returned stories mentioned a launch. Try another topic.

```bash
.venvs/demo/bin/python cookbook/91_tools/hackernews_tools.py
```

For [tool exceptions](exceptions/), [hooks](tool_hooks/) and [adding a tool later](other/), start with the example commands in each folder. More [guide examples](../99_docs/tools/) cover injected arguments, confirmation and replacing a team’s tools.

## Look up a profile on X

Install `agno openai tweepy`. Set `OPENAI_API_KEY` and `X_BEARER_TOKEN` for a developer app that can read profiles. API calls can incur charges. The default [X example](x_tools.py) exposes only the public profile lookup. Change the username in the question to try another account.

```bash
.venvs/demo/bin/python cookbook/91_tools/x_tools.py
```

Append `--home` to switch to the home timeline. This sends posts to the model. Use a test account and set `X_CONSUMER_KEY`, `X_CONSUMER_SECRET`, `X_ACCESS_TOKEN` and `X_ACCESS_TOKEN_SECRET` with timeline access. The toolkit can omit author details or fail on an empty timeline. Neither mode exposes posting or messaging.

## Search Notion by tag

Install `agno openai notion-client`. Set `OPENAI_API_KEY`, `NOTION_API_KEY` and `NOTION_DATABASE_ID`. Use a dedicated database with a single data source, a title property called `Name` and a select property called `Tag` with a `travel` option. Share it with a read-only integration for the default [Notion example](notion_tools.py). Model calls can incur charges. Results sent to the model can include page IDs, titles, tags and URLs.

```bash
.venvs/demo/bin/python cookbook/91_tools/notion_tools.py
```

The agent sees only the search tool. It returns one page of matches from the legacy database API. Change `travel` in the prompt to another tag.

For a write demonstration, use a disposable database with insert access. Each run with `--add-sample` creates a new travel page and appends one paragraph to that page before searching. The URL prints as soon as the page is created. A later failure can leave it in the database.

## Call a tool from Python

Run [direct_invocation.py](direct_invocation.py) without an API key. Both a decorated
function and a toolkit accept keyword arguments through `invoke()` or `await ainvoke()`.
A toolkit with more than one registered name takes the name first, for example
`await weather.ainvoke("get_temperature", city="London")`. This leaves `name`,
`tool_name` and `arguments` available as tool inputs. Sync and async implementations
under the same name count as one tool. Unknown or ambiguous names raise `ValueError`.

- The return value keeps its Python type. For `ToolResult`, check `result.is_error`
  before using `result.content` or `result.structured_content`. Media and metadata
  stay on the result. A failed execution without a result raises `agno.exceptions.AgnoError`,
  with the original exception as its `__cause__`.
- `ainvoke()` prefers async code and runs synchronous tools in a worker. Cancelling
  the await cannot stop work already running in a thread. Use `ainvoke()` for
  async tools or hooks. Generators stay lazy. Iterate the returned generator
  with `for` or `async for`. Iteration errors surface during consumption.
- Standalone calls run the tool's validation and hooks with no Agent, Team or run
  context. Passing `agent`, `team`, `run_context` or `fc` raises `AgnoError`. Tools
  that declare `images`, `videos`, `audios` or `files` receive the values you pass.
  Active caller permissions still apply. A failed pre-hook stops the call. Use an
  Agent or Team for managed connections, approvals, user input and external execution.
- Reuse the original tool for direct calls. Tools built for a specific run,
  such as knowledge search with a bound response, raise `AgnoError`.
  Standalone caches are separate from run caches. Bound methods and closures
  keep their cached results within the same tool registration.
- Existing tool registration and callable detection stay the same. Use
  `FunctionCall.execute()` or `aexecute()` when you need the full execution record.

## Compare a CSV answer with SQL

Install `openai` and `duckdb`, then set `OPENAI_API_KEY`. The agent makes paid requests and sees a four-row fictional movie dataset. The CSV file is temporary.

```shell
python cookbook/91_tools/csv_tools.py
```

The agent can list the file, inspect its columns and read the rows. Setting `enable_query_csv_file=False` keeps SQL out of its tool list. The script calls `query_csv_file` directly with a fixed query so you can check the answer. Look for Night Map followed by Paper Moonlight. Change the 8.0 score to 8.4 and try again.

## MCP Tools

Model Context Protocol allows connecting to external tool servers:

```python
from agno.tools.mcp import MCPTools

tools = MCPTools(servers=["npx", "-y", "@anthropic/mcp-server-filesystem"])
agent = Agent(tools=[tools])
```

## Run one media tool

Set `OPENAI_API_KEY` for the agent. These examples also need an account with the media provider. Both services can incur charges. Run one example from the repository root.

- [Fal video](fal_tools.py) uses `FAL_KEY`. Install `agno openai fal-client`, then run `python cookbook/91_tools/fal_tools.py`. Check the printed video URL. The client reads `FAL_KEY` directly and the script supplies the same key to the toolkit.
- [ElevenLabs speech](elevenlabs_tools.py) uses `ELEVEN_LABS_API_KEY`. Install `agno openai elevenlabs`, then run `python cookbook/91_tools/elevenlabs_tools.py`. The script prints the path of a fresh MP3 in your temporary directory. Delete the file when finished.

## TwelveLabs

Run [twelvelabs_tools.py](twelvelabs_tools.py) from the repository root.
Install the `agno[twelvelabs]` extra and add `openai` for analysis.

Set `TWELVELABS_API_KEY` and choose one operation. Each command makes a paid
request. Only `--analyze` also needs `OPENAI_API_KEY`. Use a public HTTPS
video you have permission to share with the services involved.

```bash
.venvs/demo/bin/python cookbook/91_tools/twelvelabs_tools.py --text "A flower opening in sunlight"
.venvs/demo/bin/python cookbook/91_tools/twelvelabs_tools.py --embed-video https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4
.venvs/demo/bin/python cookbook/91_tools/twelvelabs_tools.py --analyze https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4
```

With no arguments the script embeds the flower description. Both embedding
commands print the Marengo model and vector size. Video embedding waits
for the task to finish and lists the time range of each segment. The analysis
agent uses Pegasus to describe the action in the video.

## Smallest speech

### Choose a Smallest voice for a greeting

Install `agno openai`. Set `SMALLEST_API_KEY`. Set `OPENAI_API_KEY` only for the optional greeting. Requests can incur charges.

```bash
.venvs/demo/bin/python cookbook/91_tools/smallest_tools.py
```

Without arguments the script prints the voice catalog. Append `--voice` followed by a Pro voice ID from the catalog to have an agent request a museum greeting. Check the printed WAV path. The file stays in your temporary directory until removed.

## Workspace speech

`sixtydb_tools.py` uses 60db workspace voices. Set `SIXTYDB_API_KEY` and the
credentials for the agent's model. `SIXTYDB_VOICE_ID` is optional: without it,
the example calls `get_voices()` and selects the first voice in the quality
catalog. Set the voice ID explicitly to use another voice, including one from
`get_voices(model="fast")`. Voice IDs are specific to your workspace.

Run `python cookbook/91_tools/sixtydb_tools.py` from the repository root. The
example writes WAV audio to `tmp/greeting.wav`, prints the output path, and
reports when no audio is returned. Discovery and synthesis failures log
diagnostics without API keys or response bodies.

The toolkit requests mono LINEAR16 at 24 kHz and reads `audio_base64` from a
JSON object, either at the top level or under `backendResponse`. It decodes
the base64 once and removes a WAV header when present before producing an
Agno WAV audio artifact. Incompatible audio formats fail explicitly.

## Folders

- `finance/` - FinanceTools: one finance toolkit, swappable data providers (yfinance, financialdatasets.ai)
- `mcp/` - MCP server examples
- `tool_decorator/` - Custom tool patterns
- `tool_hooks/` - Pre/post processing
- `async/` - Async execution

## Embed timed subtitles

Use the two sample cues or pass `--srt captions.srt` to try your own timed subtitles. This example runs locally without a model.

Use MoviePy 2 and FFmpeg with H.264 and AAC support. Run [moviepy_video_tools.py](moviepy_video_tools.py) from the repository root.

```bash
uv pip install agno "moviepy>=2.2,<3"
python cookbook/91_tools/moviepy_video_tools.py
```

The script uses a [sample video](../11_knowledge/testing_resources/agno_description.mp4). To try your own short MP4, append its path to the command. Check the timing in the new MP4 at the printed path. Set `CAPTION_FONT_PATH` to a local font file if you need more characters. Remove the output when finished.

## Compare typed tools

See [decorated tools](tool_decorator/) for more examples.

### [Stream progress from a typed search tool](async_generator_tool_with_pydantic_args.py)

Look for a progress message followed by two gardening books. Try `--tool sync_search` to use a synchronous generator or `--tool search` to skip progress. All three tools take the same typed input.

```bash
.venvs/demo/bin/python cookbook/91_tools/async_generator_tool_with_pydantic_args.py
```
