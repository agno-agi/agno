# Test Log

## 28 December 2026 · Final catalog checks

**PASS** Checked all 29 guide links and starting scripts, plus the file links and commands in every Tools guide. The final 311 Python files include four shared prompt helpers. All imported with network access blocked in development Python. Demo Python imported 310 and ran the remaining [task server](mcp/tasks/server.py) with temporary matching task dependencies. The [MCP checks](mcp/TEST_LOG.md) cover local discovery, simulated tools and failure handling. No live provider calls were made.

## 28 December 2026 · Tool catalog

**PASS** Checked the guide and first script in each of 29 sections. All 309 Python files passed the pattern check, Ruff and imports in development Python with outbound requests blocked. Demo Python imported 308. Its environment lacks the optional `fastmcp_tasks` extension for [the task server](mcp/tasks/server.py). The [filesystem example](mcp/filesystem.py) now covers the former root MCP lesson using an isolated project. Live providers were not exercised.

The tests below record earlier checks. Follow the section guides for current commands.

## 2026-12-25 · Reader and action tools

Checked in both development and demo Python. Each script imported in a fresh process without credentials. Runs used isolated temporary state and simulated model responses with outbound access blocked. The four previews ran without keys or optional SDKs. The opt-in paths used synthetic credentials and fixture services. Live provider behavior remains unverified.

### composio_tools.py

**Status:** PASS (offline)

**Description:** `python cookbook/91_tools/code_hosting/composio_tools.py` — Preview a GitHub star.

**Result:** A stand-in for Composio’s legacy action exposed one tool. A request for another repository was rejected. Two requests for the approved repository in one response invoked the fixture once. No account was connected.

---

### gandr_tools.py

**Status:** PASS (offline)

**Description:** `python cookbook/91_tools/speech/gandr_tools.py` — Preview a speech request and its output path.

**Result:** The simulated request used the MP3 setting. Inert text bytes exercised exclusive file creation in a temporary folder. A second run refused to overwrite the file. Failed, skipped and wrong-format replies created no output. No audio was generated.

---

### jinareader_tools.py

**Status:** PASS (offline)

**Description:** `python cookbook/91_tools/web_readers/jinareader_tools.py` — Summarize Agno’s repository overview.

**Result:** Verified the fixed Jina Reader URL, requests with and without an API key, truncation at 4,000 characters and streaming. An HTTP error produced an unavailable-page notice for the model.

---

### newspaper_tools.py

**Status:** PASS (offline)

**Description:** `python cookbook/91_tools/web_readers/newspaper_tools.py` — Explain a Wikipedia excerpt.

**Result:** A stand-in for Newspaper3k exercised the article download and parse methods on a fixed URL. OpenAI received 4,000 characters. Blank text, a failed fetch and a skipped tool each stopped the script.

---

### resend_tools.py

**Status:** PASS (offline)

**Description:** `python cookbook/91_tools/messaging/resend_tools.py` — Preview an email greeting.

**Result:** A cached Resend 2.11.0 client sent a fixed greeting to a simulated transport. Two calls in a single model reply resulted in one request. A skipped or failed call stopped the script. No email was sent.

---

### whatsapp_tools.py

**Status:** PASS (offline)

**Description:** `python cookbook/91_tools/messaging/whatsapp_tools.py` — Preview an approved template.

**Result:** A simulated Gemini reply requested the action twice. One intercepted request used the configured recipient and the English template. Skipped, failed and missing-ID responses stopped the script. No message was sent.

---

## 2026-12-25 · Timers and reading public information

The development and demo interpreters used simulated model and service responses with networking blocked. All three scripts imported without the optional Newspaper4k dependency. The article checks then used a cached Newspaper4k 0.9.6.1 installation with a stubbed article fetch. Each agent exposed one argument-free tool and checked for a missing key.

### sleep_tools.py

**Status:** PASS (offline)

**Description:** `python cookbook/91_tools/building_tools/sleep_tools.py` — Pause for a fixed interval with SleepTools.

**Result:** Simulated both durations in local and agent modes. An invalid duration was rejected before waiting, and the local runs made no model requests.

---

### searxng_tools.py

**Status:** PASS (offline)

**Description:** `python cookbook/91_tools/search/searxng_tools.py` — Summarize web, news or science search results.

**Result:** Checked JSON searches in three categories and the five-result limit on eight fixtures. An empty response reached the model as a list. A simulated service error stopped the script.

---

### newspaper4k_tools.py

**Status:** PASS (offline)

**Description:** `python cookbook/91_tools/web_readers/newspaper4k_tools.py` — Summarize the beginning of a travel article.

**Result:** The reader used the fixed address and passed only the first 4,000 characters to the model. A missing body and a fetch error both stopped the script.

---

## 2026-12-25 · Messaging, spreadsheets, commerce and memory

Offline checks in both development and demo Python with simulated service and model responses. Development used optional packages from demo. Both used the cached Zep 3.30.0 client. No real accounts or providers were contacted.

### atomic_mail_tools.py

**Status:** PASS (offline)

**Description:** `python cookbook/91_tools/messaging/atomic_mail_tools.py` — Check a workshop inbox and stop on the first failed step.

**Result:** Preview and missing arguments left registration untouched. Simulated registration, reuse and delivery preserved the recipient. Forced failures at each step stopped the workflow before any later action. No credentials were created.

---

### discord_tools.py

**Status:** PASS (offline)

**Description:** `python cookbook/91_tools/messaging/discord_tools.py` — Read a Discord channel topic without reading message history.

**Result:** The agent exposed only `get_channel_info`. One simulated GET returned the channel topic. A malformed ID stopped before the request.

---

### email_tools.py

**Status:** PASS (offline)

**Description:** `python cookbook/91_tools/messaging/email_tools.py` — Preview a workshop reminder before sending it through Gmail.

**Result:** The preview skipped SMTP. The explicit send passed one message to a simulated Gmail connection with the expected recipient and body. An empty app password stopped delivery.

---

### recent_spreadsheets.py

**Status:** PASS (offline)

**Description:** `python cookbook/91_tools/google/drive/recent_spreadsheets.py` — Find the five most recently edited spreadsheets by their metadata.

**Result:** The agent exposed only search. A simulated ten-result request was capped at five, excluded trash and returned file metadata. Read-only scope and the separate Drive token path were verified.

---

### class_sample.py

**Status:** PASS (offline)

**Description:** `python cookbook/91_tools/google/sheets/class_sample.py` — Count majors in ten rows of a sample spreadsheet.

**Result:** Only `read_sheet` was exposed. The configured spreadsheet ID and range took precedence over different simulated tool arguments. Verified the read-only scope and separate Sheets token path.

---

### salesforce_tools.py

**Status:** PASS (offline)

**Description:** `python cookbook/91_tools/business/salesforce_tools.py` — Inspect Contact field requirements without querying customer records.

**Result:** Only `describe_object` reached the model. A simulated Contact schema with a required field was passed back through the agent. No customer records were requested.

---

### shopify_tools.py

**Status:** PASS (offline)

**Description:** `python cookbook/91_tools/business/shopify_tools.py` — Rank products by units in a sample of paid orders.

**Result:** Only the top-selling products function was available. The GraphQL fixture received the date bound. Three units at 5.25 produced an original-price value of 15.75.

---

### telegram_tools.py

**Status:** PASS (offline)

**Description:** `python cookbook/91_tools/messaging/telegram_tools.py` — Check the type and title of your bot’s configured chat.

**Result:** A simulated group lookup returned the chat title. The agent received only `get_chat` and made one bot call.

---

### webex_tools.py

**Status:** PASS (offline)

**Description:** `python cookbook/91_tools/messaging/webex_tools.py` — Find group spaces visible to a Webex bot.

**Result:** Only `list_rooms` was available. The agent made one simulated room listing and received a read-only group space.

---

### x402scan_mcp_tools.py

**Status:** PASS (offline)

**Description:** `python cookbook/91_tools/mcp/x402scan_mcp_tools.py` — List the tools advertised by an installed x402scan MCP server.

**Result:** The default started no process. A simulated session received `npx --no-install @x402scan/mcp` and listed two names in order without invoking either. No server, wallet or payment service was used.

---

### zep_tools.py

**Status:** PASS (offline)

**Description:** `python cookbook/91_tools/knowledge/zep_tools.py demo-user demo-thread --save` — Recall a workshop preference from the same thread in two runs.

**Result:** Both sync and async paths used the 3.30.0 thread signatures. Each saved only when requested, supplied the simulated messages to the agent without tools and stopped before calling the model on a read error.

---

## Execution and permissions · 25 December 2026

Both interpreters ran with synthetic service and model responses. Optional dependencies came from demo packages and locally cached Python wheels. E2B used a recording SDK substitute. No live provider, browser, container or host command was exercised.

### cookbook/91_tools/execution/airflow_tools.py

**Status:** PASS (offline, 2026-12-25)

**Description:** Saved a sample DAG in a new temporary directory and exercised the read-only agent through intercepted OpenAI requests. Checked the complete DAG text, skipped reads, error handling and cleanup. Airflow never ran.

**Result:** Passed in development and demo using temporary state with outgoing connections blocked.

---

### cookbook/91_tools/execution/aws_lambda_tools.py

**Status:** PASS (offline, 2026-12-25)

**Description:** Checked the region, function names, empty listing, error handling and client closure using a recording boto3 client. No Lambda function ran.

**Result:** Passed in development and demo using temporary state with outgoing connections blocked.

---

### cookbook/91_tools/execution/browserbase_tools.py

**Status:** PASS (offline, 2026-12-25)

**Description:** Simulated the remote session and both page visits through Browserbase and Playwright fixtures. Checked text extraction, truncation, empty content, failed navigation and cleanup. No browser launched.

**Result:** Passed in development and demo using temporary state with outgoing connections blocked.

---

### cookbook/91_tools/execution/daytona_tools.py

**Status:** PASS (offline, 2026-12-25)

**Description:** Checked preview mode and intercepted the creation of a private JavaScript sandbox. Verified the fixed numeric sort, TLS setting, inactivity timeout, returned ID and simulated failure. No sandbox was created.

**Result:** Passed in development and demo using temporary state with outgoing connections blocked.

---

### cookbook/91_tools/execution/docker_tools.py

**Status:** PASS (offline, 2026-12-25)

**Description:** Replaced the Docker connection with a fixture. Checked the running-only and all-container counts, an empty daemon, errors and client closure. No labels, ports or container names reached the output.

**Result:** Passed in development and demo using temporary state with outgoing connections blocked.

---

### cookbook/91_tools/execution/e2b_tools.py

**Status:** PASS (offline, 2026-12-25)

**Description:** Used a simulated E2B SDK with the real Agno toolkit. Checked preview mode, the fixed expression, response handling and shutdown after success or failure, including a failed shutdown. No sandbox was created.

**Result:** Passed in development and demo using temporary state with outgoing connections blocked.

---

### cookbook/91_tools/execution/python_tools.py

**Status:** PASS (offline, 2026-12-25)

**Description:** Intercepted the execution step in PythonTools. Checked the fixed loop, returned list, preview and failure handling. The sample source was never executed.

**Result:** Passed in development and demo using temporary state with outgoing connections blocked.

---

### cookbook/91_tools/execution/shell_tools.py

**Status:** PASS (offline, 2026-12-25)

**Description:** Exercised approval, rejection, a skipped request and failures with real in-memory SQLite state, intercepted OpenAI responses and a simulated ShellTools command. Only approval requested the fixed directory listing. No process ran for the tool.

**Result:** Passed in development and demo using temporary state with outgoing connections blocked.

---

### cookbook/91_tools/execution/superserve_tools.py

**Status:** PASS (offline, 2026-12-25)

**Description:** Verified the Superserve SDK call signature, temporary script path, timeout, deletion policy, exit status and shutdown using simulated VM operations. No files or commands reached a VM.

**Result:** Passed in development and demo using temporary state with outgoing connections blocked.

---

### cookbook/91_tools/execution/webbrowser_tools.py

**Status:** PASS (offline, 2026-12-25)

**Description:** Intercepted both browser request modes and DuckDuckGo searches. Checked that an unrelated search result was displayed without opening it, along with empty and failed searches. No pages were opened.

**Result:** Passed in development and demo using temporary state with outgoing connections blocked.

---

## Media tool examples, 2026-12-25

Both development and demo Python passed eight silent imports and 75 offline cases each. The commands below identify the entry points. Tests used isolated temporary files, intercepted OpenAI responses and simulated provider results. Seven generation scripts rejected missing credentials, missing artifacts, provider failures and direct replies without artifacts. A duplicate tool request ran the operation once. The MLX script tested transcript handling separately. Four more cases per environment used cached Luma and WaveSpeed clients with simulated requests. No live services, generation, media processing, playback, uploads or downloads. Provider availability and media quality remain unverified.

### lumalabs_tools.py

**Status** PASS offline

`python cookbook/91_tools/media/lumalabs_tools.py`

Verified text, one and two keyframes, caller-only URLs, `ray-2`, rejection of invalid combinations and URLs, a failed job and a video URL. Repeated text and two-keyframe paths with Luma 1.21.0 against intercepted HTTP.

### minimax_tools.py

**Status** PASS offline

`python cookbook/91_tools/media/minimax_tools.py`

Verified H3 submission, task ID polling, the video URL, cancellation and a completed task with no URL. No actual wait or job.

### mlx_transcribe_tools.py

**Status** PASS offline

`python cookbook/91_tools/speech/mlx_transcribe_tools.py ./talk.wav`

The MLX stand-in received only the chosen path. The summarizer received its text. Missing files, a directory, empty text and transcription errors stopped before OpenAI. No real MLX, model download or audio processing.

### models_lab_tools.py

**Status** PASS offline

`python cookbook/91_tools/media/models_lab_tools.py mp4`

Checked MP4 future and immediate links, ETA handling, Flux PNG, WAV audio and empty output. The script leaves downloads and readiness checks to the caller.

### nano_banana_tools.py

**Status** PASS offline

`python cookbook/91_tools/media/nano_banana_tools.py`

Checked three ratios, PNG and JPEG branches, rejected a non-PNG path and passed only the selected reference to the Google stand-in. Placeholder bytes went to fresh paths through a simulated image codec.

### openai_image_tools.py

**Status** PASS offline

`python cookbook/91_tools/media/openai_image_tools.py cafe`

Checked the image-only tool, panorama settings, two-icon output, incomplete results and fresh PNG and WebP paths with inert bytes.

### replicate_tools.py

**Status** PASS offline

`python cookbook/91_tools/media/replicate_tools.py image`

Verified all three model IDs, single and list outputs, image and video URLs, unsupported extensions and mismatched media types with an SDK stand-in.

### wavespeed_tools.py

**Status** PASS offline

`python cookbook/91_tools/media/wavespeed_tools.py`

Verified the prompt-only tool and caller-selected image and video models. Checked empty output and repeated both routes with WaveSpeed 2.0.3 and simulated submission and polling.

## 25 December 2026 · Offline checks

Development and demo used temporary state with external connections blocked. Provider responses, where needed, were simulated. Development used the optional Cartesia, OpenCV and web3 packages from the demo environment.

### cookbook/91_tools/finance/evm_tools.py

**Status:** PASS

**Description:** Compare requiring confirmation with leaving the transfer tool unregistered.

**Result:** The local conversion returned 1000000000000000 wei. The tool required confirmation by default in this example and was absent with --disable. Network and signing guards recorded zero calls.

---

### cookbook/91_tools/media/opencv_tools.py

**Status:** PASS

**Description:** Choose which camera functions an agent would have without opening a device.

**Result:** All eight combinations of preview and tool selection matched the expected function lists. Neither camera access nor display was attempted.

---

### cookbook/91_tools/speech/cartesia_tools.py

**Status:** PASS

**Description:** Choose a voice in the application and give an agent control of the spoken words.

**Result:** Synthetic English and French requests carried only the transcript in the model tool arguments. Cartesia received the caller’s voice ID. Inert bytes reached a fresh MP3 path. Missing keys, skipped calls and empty responses stopped the example. No audio was generated or played.

---

### cookbook/91_tools/speech/desi_vocal_tools.py

**Status:** PASS

**Description:** Compare the default and fixed-voice configurations without contacting the service.

**Result:** The default list contained get_voices and text_to_speech. The second configuration omitted voice discovery.

---

## 25 December 2026 · Knowledge, discovery and database metadata

Offline checks in development and demo with temporary working directories, dummy credentials and network access blocked. Each script imported without side effects in both environments. Runtime checks used intercepted OpenAI requests, including skipped tools and failed responses. Development also used demo packages for optional Qdrant and Redshift dependencies. No live service, account permissions or model answers were verified.

### cookbook/91_tools/knowledge/knowledge_management_tools.py

**Status:** PASS (offline)

**Description:** Loaded the returns policy in a fresh in-memory Qdrant collection. Checked the async operator saw only the content listing and received the policy metadata.

**Result:** Passed in both environments.

---

### cookbook/91_tools/knowledge/knowledge_tool.py

**Status:** PASS (offline)

**Description:** Exercised both Python writers against one in-memory Qdrant collection. Checked both records were returned through the agent's only search tool. Both knowledge scripts closed their collections on repeated runs.

**Result:** Passed in both environments.

---

### cookbook/91_tools/finance/multiple_tools.py

**Status:** PASS (offline)

**Description:** Streamed a price and headlines using ticker and news fixtures. Verified the stream withheld the answer when either lookup failed or was skipped.

**Result:** Passed in both environments.

---

### cookbook/91_tools/databases/postgres_tools.py

**Status:** PASS (offline)

**Description:** Checked table listing, bound table names, an invalid schema, an empty result and connection cleanup with a recording psycopg connection. The model had no SQL argument.

**Result:** Passed in both environments.

---

### cookbook/91_tools/databases/redshift_tools.py

**Status:** PASS (offline)

**Description:** Checked password, IAM, profile and temporary credentials with a connector fixture. Verified bound catalog arguments and connection cleanup after failure. Neither database script executed SQL against a server.

**Result:** Passed in both environments.

---

### cookbook/91_tools/search/keenable_tools.py

**Status:** PASS (offline)

**Description:** Intercepted async public and authenticated requests for Markdown, JSON and the fixed page. Checked empty results, invalid arguments and provider errors.

**Result:** Passed in both environments.

---

## 25 December 2026 · Read-only discovery examples

From the repository root, use `python cookbook/91_tools/<script>` with the arguments shown below. Development and demo each passed seven clean imports and 70 offline scenarios with temporary state, dummy credentials, synthetic responses and outbound connections blocked. Each agent exposed one read tool. The probes covered missing model credentials, skipped tools, malformed input, empty results, provider failures and model errors. Development loaded the Maps packages from demo for runtime checks. Live access, permissions, data, billing and answer quality remain unverified.

| Script under `cookbook/91_tools/` | Status | Observation |
| --- | --- | --- |
| [openweather_tools.py](public_data/openweather_tools.py) | PASS (offline) | Checked geocoding, metric and imperial requests, eight forecast intervals and air pollution. A simulated 401 kept the dummy key out of Agno logs and model input. |
| [openrouteservice_tools.py](public_data/openrouteservice_tools.py) | PASS (offline) | Checked car and cycling profiles, longitude before latitude, conversion from meters to kilometers and a three-city matrix with second-based durations. |
| [google_maps_tools.py](public_data/google_maps_tools.py) | PASS (offline) | Checked Places text search with anonymous test credentials and the Maps clients for geocoding and directions. Missing dependencies and credentials stopped early. A simulated transport error kept the key out of printed output. |
| [youtube_tools.py](public_data/youtube_tools.py) `VIDEO_ID` | PASS (offline) | Used a synthetic talk ID and transcript objects. Checked language choice, the 4,000-character cutoff and rejection of a malformed ID. No real captions or media were retrieved. |
| [spotify_tools.py](public_data/spotify_tools.py) | PASS (offline) | Only catalog search was requested. The intercepted Claude request contained names, artists and albums without preview URLs or track URIs. No playback or playlists. |
| [custom_api_tools.py](public_data/custom_api_tools.py) | PASS (offline) | Checked the fixed GET path and TLS verification. Only the requested breed's entries reached the model. An unknown breed and an API error inside an HTTP 200 both stopped the run. |
| [unsplash_tools.py](public_data/unsplash_tools.py) | PASS (offline) | Both orientations requested three metadata records. Photographer, profile and page links reached the model. Asset and download URLs stayed out. |

---

## 25 December 2026 · Read-only calendar, issue and task examples

Both development and demo passed cold imports in empty directories and 64 offline scenarios each. Each agent exposed one read tool. Every example stopped on missing model credentials, missing provider configuration, a skipped lookup, a simulated provider failure and a simulated model error. Traffic was intercepted with synthetic data and outbound access blocked. Development loaded the GitHub, GitLab and Redmine packages from demo. Both loaded the cached Todoist SDK. Neither had the Jira or Trello SDK, so those two Agno adapters used stand-in clients. Live authentication, provider data, SDK compatibility for those two clients, answer quality and billing remain unverified.

| Script under `cookbook/91_tools/` | Status | Observation |
| --- | --- | --- |
| [calcom_tools.py](productivity/calcom_tools.py) | PASS (offline) | A 17:30 UTC December booking reached the model as 12:30 EST. Checked an empty schedule and an invalid event type. |
| [github_tools.py](code_hosting/github_tools.py) | PASS (offline) | PyGithub returned seven fixture pull requests. The agent received five. Also checked the Enterprise API URL and a different repository. |
| [gitlab_tools.py](code_hosting/gitlab_tools.py) | PASS (offline) | The sync and async requests included the encoded project path, opened state and a five-item page. The async client closed. |
| [jira_tools.py](productivity/jira_tools.py) | PASS (offline) | The adapter used the supplied key and token credentials with a stand-in client. The model received the issue summary without the reporter or description. |
| [linear_tools.py](productivity/linear_tools.py) | PASS (offline) | Captured a GraphQL query filtering priority at most two. The issue title reached the model. |
| [redmine_tools.py](productivity/redmine_tools.py) | PASS (offline) | Tested token and password authentication, an invalid ID and 55 percent progress. The request omitted journals and the model received no author or description. |
| [todoist_tools.py](productivity/todoist_tools.py) | PASS (offline) | The Todoist 4.0.1 client decoded dated and unscheduled tasks. Only title and scheduling information reached the Gemini request. |
| [trello_tools.py](productivity/trello_tools.py) | PASS (offline) | Stand-in board, list and card objects exercised counting, including empty lists and an empty board. Card text and list IDs stayed local. |
| [zendesk_tools.py](business/zendesk_tools.py) | PASS (offline) | Checked the encoded article query, token authentication, HTML removal, invalid subdomain and missing username suffix. |

---

## 25 December 2026 · Offline market data checks

Run each example from the repository root with `python cookbook/91_tools/<filename>`. Both development and demo passed cold imports without credentials or files in the working directory. Tests used synthetic market data, dummy keys and blocked network access. All agent runs surfaced a simulated OpenAI error and a skipped lookup in separate checks. OpenBB used a substitute client. Yahoo Finance used synthetic ticker objects. Financial Datasets and Adanos used intercepted HTTP requests. Live provider access, billing, real responses and model answers remain unverified.

| Example | Status | Observation |
| --- | --- | --- |
| [openbb_tools.py](finance/openbb_tools.py) | PASS (offline) | Checked the quote, symbol search, profile and full views through the real Agno toolkit with a synthetic OpenBB client. Neither environment had OpenBB or Polars installed. The live integration remains unverified. |
| [yfinance_tools.py](finance/yfinance_tools.py) | PASS (offline) | Checked all four views with fixture tickers. They exposed two, three, two and nine tools respectively. Each used the default session with no TLS override. |
| [financial_datasets_tools.py](finance/financial_datasets_tools.py) | PASS (offline) | Both modes sent one intercepted request with the API key header. Checked one AAPL income period and three MSFT balance sheets. Missing credentials and a simulated HTTP 402 stopped the example. |
| [adanos_tools.py](finance/adanos_tools.py) | PASS (offline) | Checked four requests with the same inclusive seven-day UTC window. One failed source left the other results available. Missing credentials and failure of all four sources stopped the run. |

---

## 25 December 2026 · Offline local tools and injected settings

Run from the repository root with `python cookbook/91_tools/<filename>`. Both development and demo imported each file in a fresh process without credentials or local files. The runs used isolated temporary state, synthetic credentials and intercepted SDK requests. All scripts surfaced a simulated model error and a skipped tool. Hacker News used fixture responses. No web data was fetched. Live provider access, charges and answer quality remain unverified.

| Example | Status | Observed result |
| --- | --- | --- |
| [calculator_tools.py](building_tools/calculator_tools.py) | PASS | Basic, exclusion and full modes exposed four, five and eight operations respectively. Both calculation paths yielded 2,500. |
| [file_tools.py](files/file_tools.py) | PASS | Compared three filters in fresh temporary projects. Read both CSVs, matched the package text only when visible and confirmed no save, replace or delete tool reached the agent. |
| [duckdb_tools.py](data_analysis/duckdb_tools.py) | PASS | Ran the fixed aggregate in DuckDB twice. Both runs returned three films and a mean of 8.5. |
| [pandas_tools.py](data_analysis/pandas_tools.py) | PASS | Created a real DataFrame twice. The model received per-row totals, including the largest sale of 31,980 cents. |
| [sql_tools.py](data_analysis/sql_tools.py) | PASS | Created, inspected and disposed of two temporary SQLite databases. Only list, describe and sample tools were exposed. Both titles reached the next request. |
| [custom_tools.py](building_tools/custom_tools.py) | PASS | Checked all seven result types in sync and async runs. The set removed duplicate names and both generators assembled all three greetings. |
| [custom_tool_events.py](building_tools/custom_tool_events.py) | PASS | Observed Ada’s event before the streamed response. An unknown ID produced no event and stopped the example with a clear error. |
| [agent_dependencies.py](building_tools/agent_dependencies.py) | PASS | Verified three default item requests, a one-item override, a missing item and an HTTP 503. Only titles and discussion links reached the next request. The model schema omitted the injected agent. |

---

## 25 December 2026 · Service toolkits

Development and demo checks ran with isolated temporary state and network
access blocked. Missing optional dependencies came from the local wheel cache.
Unflagged commands printed usage without starting a service. Flagged commands
with missing credentials stopped early. No live service was used.

### [apify_tools.py](web_readers/apify_tools.py)

**Status:** PASS with simulated Apify responses.

**Description:** Registered sample Actor schemas using `apify-client` 3.6.0.
Checked web, page, places, trends and the two-Actor trip.

**Result:** The agent used the selected tools. Registration errors, skipped
calls, empty data and Actor errors stopped the example. Live schemas, billing
and returned data are unverified.

### [apify_tools_job_search.py](web_readers/apify_tools_job_search.py)

**Status:** PASS with a simulated jobs Actor.

**Description:** Intercepted the Actor input and inspected the model's next request.

**Result:** Requested job counts of 900, -3 and 2 became 10, 1 and 2. Only the
selected fields reached the summary. Failed and missing jobs stopped the run.

### [aws_ses_tools.py](messaging/aws_ses_tools.py)

**Status:** PASS with simulated headlines and model responses.

**Description:** Captured an SES confirmation for a draft based on three stories.

**Result:** The draft preserved the fixture subject, recipient and link. The
agent paused before sending. The email method and AWS transport received zero
calls. Missing headlines, skipped tools and failed requests stopped the script.

### [mem0_tools.py](knowledge/mem0_tools.py)

**Status:** PASS for isolated writes with intercepted Mem0 Platform responses.

**Description:** Checked Mem0 2.0.7 add requests from two runs, an invalid
configuration and rejected write.

**Result:** Only addition was exposed, with distinct IDs and inference disabled.
The service fixture returned a pending event. Filtered SDK reads succeeded
against fixtures. The toolkit's search and list calls failed locally because
they passed a top-level `user_id`. Those tools remain disabled in the script.

## 25 December 2026 · Search and extraction

Both environments used OpenAI response fixtures and intercepted search SDK calls or HTTP responses. The checks used cached packages for missing optional dependencies. Each mode ran twice. A skipped lookup stopped every example, and the four keyed providers stopped before making a request when their key was missing. No live searches ran.

### arxiv_tools.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/91_tools/search/arxiv_tools.py`. Search arXiv abstracts.

**Result:** The toolkit requested the supplied query and returned the fixture abstract. Only the metadata search function was offered.

---

### exa_tools.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/91_tools/search/exa_tools.py`. Filter news sources with Exa.

**Result:** Both searches requested three news results. Only the default sent a domain list.

---

### websearch_tools.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/91_tools/search/websearch_tools.py`. Choose a web search backend.

**Result:** The default, four explicit backends and the news mode requested three results from the selected tool.

---

### scavio_tools.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/91_tools/search/scavio_tools.py`. Select a Scavio provider.

**Result:** The agent received one search tool in each mode. Google and YouTube received the expected query.

---

### sofya_tools.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/91_tools/search/sofya_tools.py`. Search or extract with Sofya.

**Result:** The default called the search endpoint. Extraction called the fetch endpoint and returned the fixture text.

---

### tavily_tools.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/91_tools/search/tavily_tools.py`. Search or extract with Tavily.

**Result:** The default requested basic search. Basic and advanced extraction passed the target URL, depth and text back through the toolkit.

---

## 25 December 2026 · Search providers

Each environment ran all ten search modes twice with simulated responses and
outbound connections blocked. Every script stopped for a missing provider
key or a skipped search. Live accounts and result quality remain unverified.

### bravesearch_tools.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/91_tools/search/bravesearch_tools.py`. Use Brave’s web endpoint with a fixed language and result limit.

**Result:** Checked the actual Brave client request for English and four results and parsed a fixture response.

---

### perplexity_tools.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/91_tools/search/perplexity_tools.py`. Compare an unrestricted query with recent reporting from selected news domains.

**Result:** Checked the default and filtered POST bodies. A second requested search hit the tool limit without another provider call.

---

### serpapi_tools.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/91_tools/search/serpapi_tools.py`. Find tutorials through Google or YouTube with one tool available per run.

**Result:** Verified mutually exclusive Google and YouTube tools and their query arguments with SDK substitutes. The real SerpApi package was unavailable.

---

### serper_tools.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/91_tools/search/serper_tools.py`. Select one of web, news and scholarly search with SerperTools.

**Result:** Verified each source exposed only the selected tool and sent a US query to its matching endpoint. No scraping tool was exposed.

---

### youcom_tools.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/91_tools/search/youcom_tools.py`. Compare a web search with results from three news domains.

**Result:** The default omitted the domain restriction. The filtered request sent the three domains. The returned link reached the next model request.

---

## 25 December 2026 · Guide checks

Both development and demo ran in isolated directories. External requests were blocked and model responses were simulated where needed. Live services remain unverified.

### google_bigquery_tools.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/91_tools/databases/google_bigquery_tools.py`. Use Gemini on Vertex AI to list tables and inspect one table’s column names.

**Result:** Verified metadata-only registration and the fully qualified table name. The BigQuery client closed on success, an empty catalog and a simulated service failure. Google SDK calls used fixtures.

---

### neo4j_tools.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/91_tools/databases/neo4j_tools.py`. Use schema information to explain one relationship in a graph.

**Result:** The driver checked connectivity, ran the schema procedure in the requested database and closed for nonempty, empty and failed lookups. No user-supplied Cypher tool was available.

---

### visualization_tools.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/91_tools/data_analysis/visualization_tools.py`. Create a chart from four sample values without a model or API key.

**Result:** Rendered two bar charts and a line chart in separate temporary folders with Matplotlib. Verified four data points and nonblank PNGs. A simulated save error exited with the cause.

---

### upcoming_events.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/91_tools/google/calendar/upcoming_events.py`. List all-day and timed events with read-only access. Check that only titles and start times reach the model with `--summarize`.

**Result:** Both environments used a simulated browser, Google API and streamed model responses. Verified empty results, errors, removal of temporary credentials and preservation of an existing token file. No live authorization or model calls.

---

## Read-only lookups, 25 December 2026

Both development and demo environments ran 51 offline scenarios across these eleven scripts. The agent examples used streamed model fixtures. Network calls and provider services were simulated. Twilio used a stand-in SDK. No real accounts, messages, media or provider credentials were accessed.

### bitbucket_tools.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/91_tools/code_hosting/bitbucket_tools.py`. Find open pull requests in one Bitbucket repository.

**Result:** Only the pull request list was exposed. The request used the configured workspace and repository with the OPEN state.

---

### brandfetch_tools.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/91_tools/business/brandfetch_tools.py`. Compare a domain lookup with a company name search.

**Result:** Both async modes passed. The domain used a bearer key, name search used the client ID, and both forwarded missing-brand results.

---

### clickup_tools.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/91_tools/productivity/clickup_tools.py`. Find a place to review documentation without creating a task.

**Result:** Only the workspace space list was requested. No task creation endpoint was exposed.

---

### confluence_tools.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/91_tools/productivity/confluence_tools.py`. Count the Confluence spaces visible to your account.

**Result:** Read two pages of spaces and an empty result with a simulated Confluence service.

---

### giphy_tools.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/91_tools/public_data/giphy_tools.py`. Search for one birthday GIF and print its link.

**Result:** The request asked for one result. Verified a synthetic GIF URL and an empty search. No images were retrieved.

---

### reddit_tools.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/91_tools/public_data/reddit_tools.py`. Summarize the top posts from a public subreddit.

**Result:** Verified the weekly filter and five-post request with a fixture and an empty subreddit.

---

### slack_tools.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/91_tools/messaging/slack_tools.py`. Find a public channel for a documentation question.

**Result:** Only the channel list was exposed. Checked two cursors, public channels and the empty result.

---

### web_tools.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/91_tools/web_readers/web_tools.py`. Check the destination of a known Python documentation link.

**Result:** Followed a simulated redirect and reported an unchanged destination separately.

---

### plivo_tools.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/91_tools/messaging/plivo_tools.py`. Look up a number you control without sending a message or starting a call.

**Result:** Only the lookup received the sample number. Rejected a malformed input before contacting the fixture.

---

### twilio_tools.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/91_tools/messaging/twilio_tools.py`. Count delivery statuses in up to ten recent Twilio messages.

**Result:** The simulated SDK returned three records. Output contained only status counts, with a separate empty state.

---

### zoom_tools.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/91_tools/productivity/zoom_tools.py`. Read one page of scheduled Zoom meetings for a specific user.

**Result:** Authentication preceded the scheduled meeting request. Verified the user ID, first-page count, missing token and rejection of the me alias.

---

### local_file_system_tools.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/files/local_file_system_tools.py`. Write meeting notes and read them back.

**Result:** Two runs per mode in each environment used scripted responses and real files. UTF-8 text survived the round trip, `--write-only` hid the read tool and temporary files were removed. A missing write stopped the example.

---

### file_generation_tools.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/files/file_generation_tools.py`. Generate a PDF in memory and optionally keep a copy with `--save`.

**Result:** Two runs per mode in each environment used scripted model responses and real ReportLab output. The PDF bytes matched the saved files in separate directories. The missing dependency and missing artifact paths stopped with a message. Development used the demo ReportLab package.

---

## Search and page extraction, 24 December 2026

In development and demo, the examples used real Agno toolkits with simulated services and streamed model responses. Each run verified the selected tool, the data sent back to the model and the visible answer. The eight keyed examples also stopped on missing credentials. No live service, provider, browser or external page was tested.

### duckduckgo_tools.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/search/duckduckgo_tools.py`. Find the official Python tutorial with three DuckDuckGo results.

**Result:** The web search kept the three-result limit even when asked for more.

---

### duckduckgo_tools_advanced.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/search/duckduckgo_tools_advanced.py`. Search UK news from the past week for rail projects.

**Result:** The news request used the UK region and weekly window and kept its four-result limit.

---

### linkup_tools.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/search/linkup_tools.py`. Collect sources about swimming in the Seine.

**Result:** The Linkup adapter received the key, standard depth and searchResults option. The Linkup SDK was simulated.

---

### searchapi_tools.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/search/searchapi_tools.py`. Compare a web guide with a YouTube tutorial on the same topic.

**Result:** The default used Google. With `--video` the YouTube tool returned three of five results. A request error reached the second model call.

---

### seltz_tools.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/search/seltz_tools.py`. Compare museum opening hours using Seltz results.

**Result:** The Seltz request asked for five results. The model received the parsed document.

---

### valyu_tools.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/search/valyu_tools.py`. Find research on attention or look inside a single paper.

**Result:** Verified academic source filters and `--paper` with a single arXiv URL.

---

### agentql_tools.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/web_readers/agentql_tools.py`. Read the visible text on a sample page in Chromium.

**Result:** A simulated browser visited the requested page. The adapter extracted text and handled a navigation failure.

---

### brightdata_tools.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/web_readers/brightdata_tools.py`. Fetch a single page as Markdown through a Bright Data Web Unlocker zone.

**Result:** The request used the Markdown format and the default Web Unlocker zone. Only the Markdown tool was exposed.

---

### crawl4ai_tools.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/web_readers/crawl4ai_tools.py`. Compare how much of a page reaches the model at two character limits.

**Result:** A simulated crawler returned a real Crawl4AI result with nested Markdown. The adapter selected raw text and applied the 5,000 and 1,000 character limits. Also verified a failed request.

---

### firecrawl_tools.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/web_readers/firecrawl_tools.py`. Scrape a single page or opt in to a small crawl.

**Result:** The default scraped a single page. With `--crawl` the fixture received a two-page limit.

---

### scrapegraph_tools.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/web_readers/scrapegraph_tools.py`. Read the same heading from structured data, Markdown or HTML.

**Result:** Fields, Markdown and HTML exposed one tool each. The fields tool also reported a simulated failure.

---

### trafilatura_tools.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/web_readers/trafilatura_tools.py`. Compare clean article text with an extraction that includes metadata.

**Result:** The real parser processed local HTML. The `--metadata` run included the author and the text run omitted it.

---

### scheduler_tools.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/productivity/scheduler_tools.py`. Identify a paused routine with `list_schedules`.

**Result:** Two runs in development and two in demo read the disabled Friday recap from separate temporary databases. Only the list tool was exposed to the scripted model. No live OpenAI request or scheduled dispatch.

---

## Read-only integration defaults, 24 December 2026

Each example imported without credentials and ran twice per scenario in both environments with scripted model responses. No external service was contacted.

### x_tools.py

**Status:** PASS (offline with a Tweepy stand-in)

**Description:** Run `.venvs/demo/bin/python cookbook/91_tools/public_data/x_tools.py` to look up a public X profile. The optional `--home` sends timeline posts to the model.

**Result:** Missing credentials stopped the script before a model call. Only the requested lookup was exposed. The profile returned a sample count of 174. The timeline requested five posts and returned the fixture text. Tweepy was unavailable. Client compatibility, authorization and live responses are unverified.

---

### notion_tools.py

**Status:** PASS (offline with notion-client 3.1.0)

**Description:** Run `.venvs/demo/bin/python cookbook/91_tools/productivity/notion_tools.py` to search the travel tag. The optional `--add-sample` creates and extends a page.

**Result:** The default sent only a query. HTTP fixtures covered a matching title, empty results and denied access. The optional path sent create, append to the returned page ID and search in order. Create and append errors each stopped later steps. Requests used the 2022-06-28 API. Workspace permissions and live API compatibility are unverified.

---

## 24 December 2026

Imported without API keys and ran the following examples twice in both environments with scripted model replies. Public story lookups used HTTP fixtures. Provider behavior and live data remain unverified.

### python_function_as_tool.py

**Status:** PASS (offline)

**Description:** Use a Python function as a tool. Run `.venvs/demo/bin/python cookbook/91_tools/building_tools/python_function_as_tool.py`.

**Result:** The tool skipped a missing story, included the other two titles and discussion links, and sent the result to the model.

---

### hackernews_tools.py

**Status:** PASS (offline)

**Description:** Use the Hacker News toolkit. Run `.venvs/demo/bin/python cookbook/91_tools/public_data/hackernews_tools.py`.

**Result:** Only the stories function appeared on the request. Two fixture titles reached the model and a missing story was skipped.

---

## 24 December 2026

Ran both environments with scripted responses and placeholder bytes. Each path ran twice and handled a simulated failure. No live providers, media generation or playback.

### smallest_tools.py

**Status:** PASS (offline)

**Description:** Choose a Smallest voice for a greeting. Run `.venvs/demo/bin/python cookbook/91_tools/speech/smallest_tools.py` from the repository root.

**Result:** The catalog path used no model. The agent path passed the selected voice to the Pro endpoint and saved the exact test bytes. Both paths stopped on simulated HTTP errors.

---

### antigravity/antigravity_directory_tools.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Imported without constructing the toolkit and loaded the
relocated agent's YAML, AGENTS.md, skills and files with the directory parser.

**Result:** Simulated registration responses 201 and 409 each reached one
delegated prompt. A 403 response and a missing key both stopped before model
execution. No network requests, real registrations or model calls were made.

---

### twelvelabs_tools.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Ran the real toolkit in the demo environment with a simulated
TwelveLabs SDK and intercepted the agent prompt. Blocked network access.

**Result:** The default and custom text queries printed dimensions without
vectors. Video embedding polled and retrieved two timed segments. The agent
exposed only `analyze_video`. Blank queries, malformed options, missing keys,
insecure or credentialed URLs, empty vectors and failed tasks all stopped.
The toolkit suite passed 22 tests and skipped two live checks. No media or
provider requests were sent.

---

### direct_invocation.py

**Status:** PASS

**Description:** Ran `cookbook/91_tools/building_tools/direct_invocation.py` without a model or provider key.

**Result:** Both calls to the decorated function printed the London forecast. Both toolkit implementations returned the same temperature dictionary.

---

### nano_banana_tools.py (Nano Banana 3 default, reference images)

**Status:** PASS

**Description:** Ran all four agents against the live Gemini API with the new
`gemini-nano-banana-3` default. Example 4 attaches a public photo to the run;
the tool receives it through the injected `images` parameter and sends it to
Gemini alongside the prompt.

**Result:** Text-to-image generation saved `generated_image.png`. The
reference-image run saved `banana_scene.png`, which keeps the source photo's
composition and restyles it as requested, confirming the image reached the
model.

---

### sixtydb_tools.py

**Status:** PASS (local HTTP and cookbook checks); live agent run pending

**Description:** Discover a workspace voice when `SIXTYDB_VOICE_ID` is unset,
generate a WAV artifact, and save audio under `tmp/` with an explicit result
message. Set `SIXTYDB_API_KEY` and the credentials for the agent's model.

**Result:** `pytest libs/agno/tests/unit/tools/test_sixtydb.py` covers real
loopback HTTP requests, top-level and `backendResponse` JSON audio, WAV
validation, rejection of unsupported response shapes, error diagnostics,
and the actual cookbook through `runpy`. The cookbook checks substitute only
the LLM response and verify voice discovery, output bytes and the no-audio
message. These do not verify an LLM-driven conversation or live synthesis;
those require service and model credentials.

---

### atomic_mail_tools.py (AtomicMailTools + workflow)

**Status:** PASS

**Description:** Deterministic (no-LLM) Agno workflow exercising `AtomicMailTools` end to end against the live AtomicMail API: register (autonomous proof-of-work signup) -> read inbox (JMAP `Email/query` + `Email/get`) -> send email (`Email/set` + `EmailSubmission/set`). Username and recipient are supplied via `additional_data`/env so the committed example hardcodes no address.

**Result:** 18 unit tests pass (`pytest libs/agno/tests/unit/tools/test_atomic_mail.py`). Live run registered `agno-818723@atomicmail.ai`, listed the inbox, and delivered an email (verified received by the recipient). A real-workflow bug was found and fixed: `send_email` used the capability JWT's bare `inboxId` local-part as the From address, which JMAP rejects with `forbiddenFrom` ("From address is malformed"). Fix derives the full `<inboxId>@<allowedFromDomain>` address from the capability JWT, prefers that live-derived address over any stale stored credential, and adds the required `identityId` to `EmailSubmission/set`. Added a regression test asserting the wire-level From address and identityId. Note: proof-of-work solve time is dynamic (observed 4s-160s depending on server-set difficulty).
### smallest_tools.py (switch to Gemini for audio-input support)

**Status:** PASS

**Description:** Switched `audio_agent` and `pro_audio_agent` from `OpenAIResponses(id="gpt-5.5")` to `Gemini(id="gemini-pro-latest")` so the agent actually receives the audio a tool call generates, instead of it being silently dropped with an "audio input unsupported" warning.

**Result:** Ran both agents end-to-end. No warning logged; each agent's response accurately described the audio it generated, confirming Gemini received the audio content.

---

### file_generation_tools.py (generate_code_file)

**Status:** PASS

**Description:** Added `generate_code_file` to `FileGenerationTools` so agents can emit source code as downloadable file artifacts for any language (Python, JS, TS, Go, Rust, Java, etc.). The tool maps a `language` (or the filename extension) to a file extension and a valid MIME type, falling back to `text/plain` for languages without a dedicated allowlisted MIME type. Added `example_code_generation()` to the cookbook (Python + TypeScript) and wired it into `__main__`.

**Result:** Unit tests pass (`pytest libs/agno/tests/unit/tools/test_file_generation.py` — 45 passed, 2 skipped) covering Python (`.py`, `text/x-python`), TypeScript fallback (`.ts`, `text/plain`), unknown-language default (`.txt`), extension inference from filename, alias resolution (`py`/`c++`/`c#`/`bash`/`golang`), and the `enable_code_generation` toggle. Standalone check confirmed `File` artifacts construct without raising (MIME type stays within `File.valid_mime_types()`) and content round-trips for python/typescript/go/rust. Live agent run not executed (no OpenAI credentials / demo venv in this environment).

---

### file_tools.py (Examples 6-8: exclude_patterns)

**Status:** PASS

**Description:** Added three new examples (6-8) to the existing FileTools cookbook demonstrating the `exclude_patterns` parameter from PR #7618. Example 6 uses the default exclusion list (hides `.venv`, `.git`, `__pycache__`, etc.); Example 7 subtracts `.venv` from `DEFAULT_EXCLUDE_PATTERNS` so the agent can inspect installed packages while still filtering noise; Example 8 uses `exclude_patterns=[]` for full visibility. A `setup_exclusion_sandbox()` helper creates a deterministic fixture (real source + stub `.venv/lib/python3.12/site-packages/requests/` + `.git/HEAD`) so Examples 6-8 are reproducible. New examples use `model=OpenAIResponses(id="gpt-5.4")` per project convention.

**Result:** Ran the three new agents end-to-end with `PYTHONPATH=/Users/coolm/Developer/agno-pr-7618/libs/agno timeout 120 .venvs/demo/bin/python cookbook/91_tools/files/file_tools.py` (PYTHONPATH needed because the demo venv's editable install resolves to main, but the PR's new `DEFAULT_EXCLUDE_PATTERNS` export lives on the PR branch). Default agent returned only `README.md` and `main.py`; the `.venv`-allowed agent read `__version__ = '2.31.0'` from `.venv/lib/python3.12/site-packages/requests/__init__.py`; the no-exclusions agent listed `.git/HEAD` and every `.venv` file. Module import also verified under importlib — all three agents wire up with the expected `exclude_patterns` lengths (47, 46, 0).

---

### file_tools.py (Example 9: directory-scoped list_files)

**Status:** PASS

**Description:** Added Example 9 demonstrating the optional `directory` argument on `list_files`, backed by a `setup_subdir_sandbox()` fixture (`root_notes.txt` plus a `reports/` subdir with `q1.csv`, `q2.csv`, `summary.md`). Example 1's prompt was made concrete ("List three leading LLM providers and save the list to 'llm_providers.txt'") so the agent saves a file and creates the shared `tmp/file` base_dir that the read-only Example 2 then lists. `list_files` now falls back to `base_dir` when `directory` is empty, matching the `if directory:` guard `search_content` uses. New example uses `model=OpenAIResponses(id="gpt-5.4")` to match Examples 6-8. `ruff format` also reflowed `file_generation_tools.py` and `cookbook/scripts/cookbook_runner.py`.

**Result:** All nine examples run clean end-to-end; the directory-scoped agent calls `list_files(directory="reports")` and returns only the `reports/` files. 24 filetools unit tests pass; `ruff format`, `ruff check`, and mypy clean.

---

### docling_tools/run.py

**Status:** PASS

**Description:** Refactored the original single-file Docling cookbook into a modular folder (`docling_tools/`) with separate files for shared paths, basic conversion examples, and OCR examples. Added PPTX and image conversion examples using static resources (`ai_presentation.pptx` and `restaurant_invoice.png`).

**Result:** Syntax validation passed for `paths.py`, `basic_examples.py`, `ocr_example.py`, and `run.py` using `python -m py_compile`. Re-ran Docling unit tests with `pytest libs/agno/tests/unit/tools/test_docling.py -q` and all 24 tests passed. Full cookbook runtime execution was not performed because agent model credentials are required.

---

### gitlab_tools.py

**Status:** PASS

**Description:** Added GitLab toolkit example and validated sync + async GitLab toolkit behavior with mocked unit tests and live GitLab API checks using a real project (`SalimELMARDI/agno-gitlab-tools-test`).

**Result:** Ran `pytest libs/agno/tests/unit/tools/test_gitlab.py -q` and all 18 tests passed, including async methods, internal async client handling coverage, and `enable_*` tool-toggle coverage (with `enable_get_projects` as the canonical project-read toggle). Also ran `ruff check` for changed files and both validation scripts (`libs/agno/scripts/validate.bat`, `libs/agno_infra/scripts/validate.bat`) with no issues. Live toolkit checks passed for `get_project`, `list_issues`, and `list_merge_requests` against `SalimELMARDI/agno-gitlab-tools-test`. Negative live check also passed: `get_project('wrong-group/wrong-project')` returned expected JSON error (`404 Project Not Found`). The cookbook agent runtime file was not executed because it requires model credentials.

---

### antigravity_tools.py

**Status:** PENDING

**Description:** Gemini-driven Agno agent delegates a research sub-task to an Antigravity sandbox via `AntigravityTools.run_antigravity_task`. The toolkit POSTs to the Gemini Agents API `/interactions` endpoint, caches `environment_id` in `agent.session_state` so the sandbox persists across calls in non-streaming mode, and returns the final text response.

**Result:** Unit tests pass covering session-state caching, env-id reuse on subsequent calls, HTTP error surfacing, custom-agent creation, and the delete endpoint. Live cookbook run with a partner Gemini API key remains the gating verification before merge.

---

### antigravity_agents_crud_tools.py

**Status:** PENDING

**Description:** Gemini-driven Agno agent drives the full Agents API lifecycle via `AntigravityTools` — `create_custom_antigravity_agent`, `run_custom_antigravity_agent`, then `delete_antigravity_agent`. Toolkit also exposes `get_custom_antigravity_agent`, `update_custom_antigravity_agent`, `list_antigravity_agents`, and `list_antigravity_agent_versions` for full CRUD coverage of `/v1beta/agents`.

**Result:** Unit tests pass. Live cookbook run with a partner Gemini API key remains the gating verification.

---

### antigravity_directory_tools.py

**Status:** PENDING

**Description:** `AntigravityTools(agent_directory=...)` parses a local agent folder (`agent.yaml` + `AGENTS.md` + `workspace/` + `skills/`), registers it via POST /agents (idempotent), and routes subsequent `run_antigravity_task` calls at the named agent. Re-uses the `example_agent/` folder from `cookbook/06_coding_agents/03_antigravity/`.

**Result:** Unit tests pass for the new constructor path (register=False parse-only, register=True POSTs, 409 = success, agent= / default_sources= conflict validation, required-key validation, run_antigravity_task routes at the named agent post-load). Live cookbook awaiting partner key.

---

### antigravity_snapshot_tools.py

**Status:** PENDING

**Description:** Gemini-driven Agno agent runs `run_antigravity_task` to write a few files in the sandbox, then calls `download_antigravity_environment_snapshot` with `environment_id="current"` to resolve the env id from `agent.session_state` and save the resulting tar to disk. Demonstrates the full sandbox-write → archive flow through tool calls.

**Result:** Unit tests pass covering snapshot URL construction, byte-for-byte write to disk, "current" resolution from session_state, and the no-cached-env error path. Live cookbook awaiting partner key.

---

### tavily_tools_advanced.py

**Status:** PASS

**Description:** Runs two agents with advanced Tavily search parameters against the live API: domain-restricted research (include_domains=["arxiv.org", "github.com"], exclude_domains=["reddit.com"], time_range="month", country="united states") and recent news scoped by day count (topic="news", days=3). Request payloads were additionally verified at the wire level: configured parameters present in every request, unset parameters omitted (the {query, search_depth, include_answer, max_results} baseline is unchanged when nothing is configured).

**Result:** Both examples completed without errors. Domain-restricted search returned arxiv-sourced MoE papers, and the news agent returned items from the last few days. Note: answer text is model-composed; the domain restriction applies to the search results feeding it.

---

### neo4j_tools.py

**Status:** PASS

**Description:** Moved off `o3-mini` to `OpenAIResponses(id="gpt-5.6-sol")`. Ran against Neo4j 5 in Docker on `bolt://localhost:7687`.

**Result:** The agent calls `get_schema` and `run_cypher_query` and describes the schema.

---

### openai_image_tools.py

**Status:** PASS

**Description:** Replaces `dalle_tools.py`, since `DalleTools` is deprecated. Uses `OpenAITools` with only image generation enabled: the default model, a `1536x1024` high-quality image, and `image_n=2`. Ran against the live OpenAI API with `gpt-image-2`.

**Result:** All three agents called `generate_image`. The script saved `tmp/nature_0.png`, `tmp/apple_0.png` and `tmp/apple_1.png` from the returned image bytes.

---

## 2026-12-24 · CSV tools

**Offline** · Ran the [CSV example](README.md#compare-a-csv-answer-with-sql) twice with simulated OpenAI replies and real CSV and DuckDB operations. Import created no file. No live model was tested.

| Script | Status | Observed offline |
| --- | --- | --- |
| `csv_tools.py` | PASS | The model received just the three reading tools. The script's SQL ranked Night Map above Paper Moonlight and excluded the 8.0 score. Both runs and an HTTP 400 left the temporary directory empty. |

### fal_tools.py · 2026-12-24

**Status:** PASS (offline)

**Description:** Ran twice in development and demo using simulated OpenAI replies and a stand-in for the provider SDK.

**Result:** Only generate_media was offered. One call used the configured video model and the script printed the URL. Missing keys and empty results stopped the script. No real media or external calls.

### elevenlabs_tools.py · 2026-12-24

**Status:** PASS (offline)

**Description:** Ran twice in development and demo using simulated OpenAI replies and a stand-in for the provider SDK.

**Result:** Only text_to_speech was offered. Each invocation wrote the exact placeholder bytes to a distinct temporary path. Missing keys and empty results stopped the script. No real media or external calls.

### moviepy_video_tools.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/91_tools/media/moviepy_video_tools.py` twice in each environment with MoviePy 2.2.1 from the local cache and FFmpeg. Compared the supplied MP4 and a copy with spaces in the filename with each output.

**Result:** Imports made no calls. Each run preserved the input, saved a distinct file with audio, and changed the bottom of the frame during the cue. Checked built-in cues and a UTF-8 SRT file. Missing input, untimed text, reversed times and nonfinite times produced no output.

---

### async_generator_tool_with_pydantic_args.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/91_tools/building_tools/async_generator_tool_with_pydantic_args.py` in development and demo with scripted model responses. Search a local book list using a Pydantic input and a custom progress event.

**Result:** Both generators emitted a progress event. The ordinary coroutine skipped it. All three returned only the two matching titles.

---

## Search, reading and retrieval checks

Ran in both development and demo with external connections blocked. Scripted
OpenAI responses drove real agent and toolkit calls. HTTP fixtures and SDK
doubles supplied public content. The retrieval paths used local Qdrant with
fixed embedding vectors. Optional packages came from the local cache where
needed. All 13 scripts imported without calls or output and stopped for
missing configuration or a skipped lookup. Live accounts, result quality
and provider availability remain unverified.

### baidusearch_tools.py

**Status:** PASS (offline, 2026-12-25)

**Description:** Ran `cookbook/91_tools/search/baidusearch_tools.py` with controlled inputs.

**Result:** Two calls forwarded distinct Chinese and English keywords, each with a five-result limit.

---

### llms_txt_tools.py

**Status:** PASS (offline, 2026-12-25)

**Description:** Ran `cookbook/91_tools/knowledge/llms_txt_tools.py` with controlled inputs.

**Result:** The agent requested the index, then a single linked guide on the allowed host.

---

### llms_txt_tools_knowledge.py

**Status:** PASS (offline, 2026-12-25)

**Description:** Ran `cookbook/91_tools/knowledge/llms_txt_tools_knowledge.py` with controlled inputs.

**Result:** Only the index and three eligible pages were requested. Retrieval returned indexed text. An empty index stopped the run.

---

### oxylabs_tools.py

**Status:** PASS (offline, 2026-12-25)

**Description:** Ran `cookbook/91_tools/web_readers/oxylabs_tools.py` with controlled inputs.

**Result:** The selected operation ran in each of four modes. Page mode requested Markdown. Missing products, empty pages and a missing second market stopped the run.

---

### pubmed_tools.py

**Status:** PASS (offline, 2026-12-25)

**Description:** Ran `cookbook/91_tools/search/pubmed_tools.py` with controlled inputs.

**Result:** Parsed NCBI search and article XML. Only the expanded response included the PMID link.

---

### spider_tools.py

**Status:** PASS (offline, 2026-12-25)

**Description:** Ran `cookbook/91_tools/web_readers/spider_tools.py` with controlled inputs.

**Result:** Only the second mode scraped a page. Neither mode crawled, and a skipped read stopped the run.

---

### website_tools.py

**Status:** PASS (offline, 2026-12-25)

**Description:** Ran `cookbook/91_tools/knowledge/website_tools.py` with controlled inputs.

**Result:** The no-argument tool fetched the fixed guide and forwarded extracted text to the agent.

---

### website_tools_knowledge.py

**Status:** PASS (offline, 2026-12-25)

**Description:** Ran `cookbook/91_tools/knowledge/website_tools_knowledge.py` with controlled inputs.

**Result:** Retrieved passages with and without an extra local PDF. A missing file and empty web content stopped the run.

---

### wikipedia_tools.py

**Status:** PASS (offline, 2026-12-25)

**Description:** Ran `cookbook/91_tools/web_readers/wikipedia_tools.py` with controlled inputs.

**Result:** Direct lookup and indexed retrieval both returned the fixture summary. Indexed mode stored chunks in memory.

---

### serply_tools.py

**Status:** PASS (offline, 2026-12-25)

**Description:** Ran `cookbook/91_tools/search/serply_tools.py` with controlled inputs.

**Result:** The selected endpoint received a three-result limit in all three modes. Provider error data stopped the run.

---

### tavily_tools_advanced.py

**Status:** PASS (offline, 2026-12-25)

**Description:** Ran `cookbook/91_tools/search/tavily_tools_advanced.py` with controlled inputs.

**Result:** The research request forwarded domain, country and monthly filters. News mode used a separate three-day window.

---

### websearch_tools_advanced.py

**Status:** PASS (offline, 2026-12-25)

**Description:** Ran `cookbook/91_tools/search/websearch_tools_advanced.py` with controlled inputs.

**Result:** Verified request arguments for seven text backends and news. Empty results and incompatible news flags stopped the run.

---

### anakin_tools.py

**Status:** PASS (offline, 2026-12-25)

**Description:** Ran `cookbook/91_tools/web_readers/anakin_tools.py` with controlled inputs.

**Result:** Search completed directly. Map and scrape submitted jobs and polled their IDs.

---
