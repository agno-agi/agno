# Test voice in AgentOS

Run one example at a time from the SDK repository root. Each script starts its own AgentOS. Pick a file based on what you want to test.

| Cookbook | Open in the frontend | Test |
| --- | --- | --- |
| [voice_realtime.py](voice_realtime.py) | Realtime Assistant | Start realtime voice and ask for the UTC time. Ask for the time ten minutes later to test tool use and history. |
| [voice_gemini_realtime.py](voice_gemini_realtime.py) | Gemini Realtime | Try the same conversation with Gemini Live. |
| [voice_stt.py](voice_stt.py) | Dictation | Click **Dictate**, speak and pause. The reply is text only. |
| [voice_tts.py](voice_tts.py) | Spoken Replies | Click **Start spoken replies** and type a question. Listen without granting microphone access. |
| [voice_agent.py](voice_agent.py) | Voice Assistant | Click **Start voice** to test STT → chat model → TTS. |
| [voice_team.py](voice_team.py) | Teams → Trip Planners | Speak directly to the realtime team leader. |
| [voice_super_agent.py](voice_super_agent.py) | Super Agent | Test OS Manager, Company tasks and delegation to a text-only Trip Planners team. |
| [check_microphone.py](check_microphone.py) | Terminal | Check the local microphone and WebRTC path before connecting a provider. |

## Run an example

Install the dependencies and set `JWT_VERIFICATION_KEY` for your control plane. Set `OPENAI_API_KEY` for OpenAI examples. The standalone Gemini example needs a Google key and the [Gemini dependencies](#gemini-realtime). The OS Manager and team examples use OpenAI for text, including when the manager speaks through Gemini.

```sh
uv pip install -e 'libs/agno[os,openai,voice,ddg]' 'openai[realtime]>=3.29.0'
.venv/bin/python cookbook/05_agent_os/35_voice/voice_realtime.py --check
.venv/bin/python cookbook/05_agent_os/35_voice/voice_realtime.py
```

Replace the filename in either command to switch examples. Every server script accepts `--check` to validate configuration without opening a microphone, calling a model or starting a server. To load keys from a local `.env`, use the following command.

```sh
uv run --no-sync --env-file .env python cookbook/05_agent_os/35_voice/voice_super_agent.py
```

Connect the local agno-os frontend to `http://localhost:7777`. The examples accept frontend origins on localhost ports 3000 and 3001. Stop the previous script with Ctrl+C before switching, then refresh Chat. To run two side by side, prefix the second command with `AGENT_OS_PORT=7778` and connect to that port separately.

Each example stores history under `tmp/<script-name>.db`. OS Manager keeps the original `tmp/voice.db` so existing Super Agent conversations remain available. The local microphone check has its own instructions below.

## Teams and Super Agent

- In **Chat → Teams → Trip Planners**, choose **Start realtime voice**. Ask “Plan an afternoon in Kyoto with a vegetarian dinner.” Follow up with “Can we do that in two hours?” The leader uses OpenAI Realtime and can delegate to the itinerary planner and food guide. The specialists keep their text models. Only the leader speaks.
- Open **Super Agent** and choose **Start realtime voice**. Ask “Which teams are available?” Follow up with “What does Trip Planners do?” Disconnect and continue by typing in the same session.

Teams opt in with `Team(..., voice=VoiceConfig(realtime=OpenAIRealtime()))`. All four voice modes work on a team with a database. AgentOS uses `POST /teams/{team_id}/voice` for both teams and Super Agent. The caller needs team run access and must own the saved session. Starting voice from a new chat creates that session automatically.

Super Agent has voice disabled by default. To enable it, pass a `VoiceConfig` to `OSManager`. The regular model still handles typed messages.

```python
from agno.os import OSManager
from agno.voice import VoiceConfig
from agno.voice.realtime import OpenAIRealtime

manager = OSManager(model=model, voice=VoiceConfig(realtime=OpenAIRealtime()))
```

Omit `voice` or pass `None` to disable speech. The Super Agent cookbook opts into OpenAI Realtime and accepts `SUPER_AGENT_VOICE` set to `realtime` (default), `gemini`, `cascade`, `stt`, `tts` or `off`. Restart the cookbook and refresh Chat after changing it. For example, to dictate requests and receive text replies, run

```sh
SUPER_AGENT_VOICE=stt .venv/bin/python cookbook/05_agent_os/35_voice/voice_super_agent.py
```

## Try tools from voice

Run `voice_super_agent.py` for these checks. Sign in to the local frontend and select the same AgentOS and chat when following up.

1. **Run a team.** Tell Super Agent “Run Trip Planners for a three-day Japan trip under $1,000.” The manager submits the request through the team's authenticated background route. The ordinary voice run tools for agents, teams and workflows follow the job for about 90 seconds. A progress message appears after about eight seconds if the job is still queued or running, then roughly every 30 seconds. OpenAI Realtime calls and cascaded speech also speak these updates. OpenAI uses a separate short response without tools or conversation history, which counts toward provider usage.
2. **Disconnect and check.** Wait for a progress update, disconnect, then return to the same chat and ask “Did Trip Planners finish? Read its result.” Disconnect and Interrupt stop the voice turn. An accepted job continues. Ask Super Agent to stop the background job explicitly to cancel it. For an immediate receipt, say “Run this in the background and don't wait.” A receipt confirms submission only. This demo uses in-memory execution, so avoid restarting the server during a job. Configure a durable queue for restart recovery.
3. **Create a task.** Ask “Create a Company task for GitHub issue triage. Leave it ready, don't start it.” Check Company Tasks. This records work and does not give an executor access to GitHub. The demo leaves Company enabled. A user needs task write access and permission to run the chosen executor. If no executor is specified, the default is Mini Agent. Disabled Company features or missing permissions can prevent creation.
4. **Search the web.** Ask Super Agent “Search for the latest news about Python and name your sources.” This example and the standalone realtime agents register Agno's `WebSearchTools` for web and news queries. Queries go to external search providers through `ddgs`. Avoid including private workspace content.

The background behavior applies to Super Agent's component run tools. Ordinary tool calls and internal team member calls follow their parent run. Cancelled manager turns can contain dispatch attempts without confirmed results. Super Agent receives a short summary of recent attempts and can check linked jobs before suggesting a retry.

## Inspect voice configuration

Open **Primitives** and select an agent or team. The **Model** section describes the regular chat model. **Voice** shows the mode, providers, model IDs, voice name and microphone input behavior when configured. Switch scripts to compare Voice Assistant with Realtime Assistant.

`GET /config` exposes the same optional `voice` object on agent and team summaries as their detail endpoints. The object contains `mode`, `continuous_input` and display fields for the configured `stt`, `tts` or `realtime` adapters. The detail field `voice_enabled` indicates whether AgentOS can offer voice for that component, which requires a database.

## Voice modes

You can start any mode from a new chat. Disconnect to return to regular text chat. For direct SDK calls, pass a string to `voice_turn` in TTS-only mode and mono 16 kHz signed 16-bit little-endian PCM in the other modes. Omit the voice configuration entirely for text-only chat.

### Provider classes

`Voice` manages provider clients within one call. `RealtimeVoice` binds a completed utterance to the Agno model used for that run. Providers supporting continuous input extend `StreamingVoice` and supply the audio rate, connection and speech events. WebRTC and the agent runtime use these shared contracts.

### Gemini Realtime

Install `uv pip install -e 'libs/agno[google]' 'google-genai>=2.30.1'` and set `GOOGLE_API_KEY` or `GEMINI_API_KEY` before starting the cookbook. The standalone Gemini agent uses [Gemini Live](https://aistudio.google.com/docs/live-api) for spoken output. Both adapters are available from `agno.voice.realtime`.

The Gemini adapter uses local speech detection. Each completed utterance goes to Gemini Flash for transcription before Agno runs its input hooks. This adds a request, cost and latency. The adapter then opens a Gemini Live connection for that turn and sends the original audio again, or the rewritten text when a hook changes the prompt. It streams audio and text back and handles function calls on that connection. Agno supplies prior text history on subsequent turns.

### OpenAI Realtime

Choose **Realtime Assistant** and **Start realtime voice**. The browser connects to AgentOS over WebRTC. AgentOS opens one OpenAI WebSocket for the call. While connected, unmuted microphone audio streams continuously to OpenAI, including background sounds. Mute disables the browser microphone track and sends silence. Disconnect ends the call.

[Server VAD](https://developers.openai.com/api/docs/guides/realtime-vad) detects speech and commits after about 500 ms of silence. **Send now** lets you finish earlier. Agno waits for the provider transcript so input hooks and history work, then references the original audio in the [Realtime response](https://developers.openai.com/api/docs/guides/realtime-conversations). If a hook rewrites the prompt, the model gets the revised text. Agno runs function tools and stores text history. Standalone SDK calls to `voice_turn` still take a finalized utterance and open a connection for that turn.

**Interrupt by voice** starts off for each call. Enable it to try asking for a long explanation, then say “Summarize that in one sentence” during playback. When the provider detects speech, playback stops immediately, before transcription. Background noise or speaker echo can also interrupt playback. A saved answer may include words you did not hear. Use headphones or turn off voice interruption if the speaker triggers the microphone. The manual **Interrupt** button works either way.

The separate OpenAI TTS adapter uses the Speech API. [OpenAI’s speech guide](https://developers.openai.com/api/docs/guides/text-to-speech) lists January 6, 2027 as its model shutdown date. Realtime uses a separate API and requires an account with access to the configured model.

## Check microphone input first

Run from the SDK root. No frontend, API key or running AgentOS server is needed.

```sh
uv pip install --python .venv/bin/python sounddevice
.venv/bin/python cookbook/05_agent_os/35_voice/check_microphone.py --debug --quiet --seconds 8
.venv/bin/python cookbook/05_agent_os/35_voice/check_microphone.py --debug --playback
```

Allow microphone access for your terminal. Stay silent during the first check. Any trigger during that interval is a potential false positive. For the second check, speak a short sentence and pause. After the microphone closes, listen for that sentence in the local replay. The check stops after one completed turn or 15 seconds. It sends audio between two local WebRTC peers, uses the SDK detector and counts the bytes at the transcription input. The stub deliberately returns an empty transcript. No audio is saved and no model runs.

- **Silence or no frames** — Check microphone permissions and the selected device. Run with `--list`, then pass `--device N` using the current input number.
- **Input levels but no speech** — Try speaking closer to the microphone. To isolate capture, try `--wav path/to/speech.wav` with mono 16-bit PCM speech.
- **Speech detected but no turn** — Check the background level and pause. The debug log shows how each turn ended.
- **PASS** on the quiet check means no trigger occurred during that interval. **Audio delivery confirmed** means a segment arrived. Only listening to the replay tells you what was captured. The browser may use a different microphone.

## Optional transcription check

To compare the replay with recognized words, run the following from the SDK root. Only `--transcribe` sends the captured segment to OpenAI. It reads `OPENAI_API_KEY` from the environment or the local `.env` and prints the transcript and request duration after the local capture check. No agent or speech synthesis runs.

```sh
.venv/bin/python cookbook/05_agent_os/35_voice/check_microphone.py --playback --transcribe
```

## Debug the browser session

Start the server with `AGNO_VOICE_DEBUG=1` to see RTC and ICE state, first decoded audio, speech boundaries, transcription and agent timing, first audio, playback underruns with gap duration and disconnect. These voice logs omit audio, transcripts and credentials.

Set the server's `JWT_VERIFICATION_KEY` to the RS256 public key for your control plane before starting. For the following cascaded example, run `voice_agent.py` with `OPENAI_API_KEY` on the server. Use a signed-in user with agent read and run access plus session read and write access. Start the frontend with `pnpm dev` from agno-os, connect to the local AgentOS instance and select Voice Assistant.

1. Choose **Start voice** above the composer in a new or existing chat. Allow microphone access. A new chat gets a saved session automatically.
2. Ask a question and pause. Speech detection ends the turn after about 600 ms of quiet. If the room is noisy or you want to finish immediately, choose **Send now** while **Speech detected** is visible. The server sends that utterance to OpenAI for transcription and streams AI-generated speech back over WebRTC.
3. By default, the browser pauses microphone transmission during a reply to avoid picking up the speaker. Wait for **Listening** to continue, or press **Interrupt** to stop the reply. Enable **Interrupt by voice** to talk over playback, preferably with headphones. Use **Mute** to disable microphone input. **Disconnect** returns to the text composer.

The demo stores chat history in local SQLite. It sends speech to the selected provider and does not write raw audio to disk. Stopping speech cannot undo a completed tool action. A stored answer may include text you did not hear.

This prototype uses host ICE candidates only. Run both ends locally on localhost. Sessions last up to 15 minutes with one connection per conversation and eight per worker. No TURN relay, cross-worker resume, or partial transcription is configured.

### OpenAI Realtime connection recovery

AgentOS attempts to reopen a dropped provider connection twice while retaining the browser peer. Wait for **Listening** before speaking again. Unfinished requests are never replayed automatically. Check the history before repeating an action since tools may already have run. Realtime playback can queue up to 6,000 events (at most two minutes of audio). If that buffer fills, ask for a shorter reply.
