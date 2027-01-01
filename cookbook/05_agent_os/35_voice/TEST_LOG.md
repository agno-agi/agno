## Voice input required

**Status:** PASS

**Description:** Ran `--check` on all six server scripts listed below after removing standalone speech synthesis.

**Result:** All six passed. The SDK voice suite passed 41 tests, including rejection of TTS without STT and typed voice input, plus ordered speech synthesis after transcription.

---

## Independent voice cookbooks

Checked the scripts from temporary working directories with isolated databases. Each server ran on its own loopback port. These tests used no microphone or live model calls.

### cookbook/05_agent_os/35_voice/voice_realtime.py

**Status:** PASS

**Description:** OpenAI Realtime Assistant with time and search tools.

**Result:** `--check` passed and `/health` returned OK with `tmp/voice_realtime.db`.

---

### cookbook/05_agent_os/35_voice/voice_gemini_realtime.py

**Status:** PASS

**Description:** Gemini Realtime as the only agent.

**Result:** `--check` passed and `/health` returned OK with `tmp/voice_gemini_realtime.db`.

---

### cookbook/05_agent_os/35_voice/voice_stt.py

**Status:** PASS

**Description:** Dictation with speech input and text output.

**Result:** `--check` passed and `/health` returned OK with `tmp/voice_stt.db`.

---

### cookbook/05_agent_os/35_voice/voice_agent.py

**Status:** PASS

**Description:** Voice Assistant with the cascaded STT and TTS pipeline.

**Result:** `--check` passed and `/health` returned OK with `tmp/voice_agent.db`.

---

### cookbook/05_agent_os/35_voice/voice_team.py

**Status:** PASS

**Description:** Trip Planners with a realtime leader and two text specialists.

**Result:** `--check` passed and `/health` returned OK with `tmp/voice_team.db`.

---

### cookbook/05_agent_os/35_voice/voice_super_agent.py

**Status:** PASS

**Description:** OS Manager with Company enabled and a text-only Trip Planners team.

**Result:** `--check` passed and `/health` returned OK with `tmp/voice.db`. All five supported SUPER_AGENT_VOICE settings passed --check (realtime, gemini, cascade, stt and off). The retired tts option was rejected. The server used the default realtime setting.

---

## Earlier tests before the cookbook split

### cookbook/05_agent_os/35_voice/voice_agent.py --check

**Status:** PASS

**Description:** Loaded the AgentOS app using a temporary RS256 public key and verified the voice signaling route and optional WebRTC imports.

**Result:** aiortc 1.18.0 and webrtcvad 2.0.14.post1 loaded. OpenAPI also warned about a duplicate get_config operation ID in the components router. Live OpenAI and browser audio were not tested.

---

### cookbook/05_agent_os/35_voice/check_microphone.py --list

**Status:** PASS

**Description:** Enumerated local input devices without opening a capture stream.

**Result:** Found the built-in MacBook Pro microphone and ZoomAudioDevice. Device numbers can change.

---

### cookbook/05_agent_os/35_voice/check_microphone.py --debug --wav

**Status:** PASS

**Description:** Ran synthesized speech through two local WebRTC peers, the SDK detector and a local transcription stub.

**Result:** The detector finalized 2.52 seconds of audio after a pause. Both peers closed. This test bypasses the physical microphone and external providers.

---

### cookbook/05_agent_os/35_voice/check_microphone.py --debug --quiet --seconds 3 --wav

**Status:** PASS

**Description:** Sent generated stationary noise through the local WebRTC path.

**Result:** The input registered a peak of -34.7 dBFS and the detector did not start a turn.

---

### cookbook/05_agent_os/35_voice/check_microphone.py --debug --wav

**Status:** PASS

**Description:** Retested synthetic speech after tightening the onset criteria.

**Result:** 2.48 seconds of audio reached the transcription stub. No speech recognition was performed.

---

### cookbook/05_agent_os/35_voice/check_microphone.py --playback --wav

**Status:** PASS

**Description:** Routed synthetic speech to a mocked output device after WebRTC detection.

**Result:** Verified that the playback buffer received over one second of PCM. Physical microphone and speaker behavior remain unverified.

---

### cookbook/05_agent_os/35_voice/check_microphone.py --wav --playback --transcribe

**Status:** PASS

**Description:** Used synthetic speech with a mocked speaker and transcription adapter.

**Result:** Verified that both received identical PCM bytes and that the CLI printed the sample transcript. No live provider request was made.

---

### cookbook/05_agent_os/35_voice/voice_agent.py --check

**Status:** PASS

**Description:** Loaded four voice configurations, checked dependencies and verified the signaling endpoint. Started the authenticated demo on localhost and checked health.

**Result:** All four modes loaded. The health endpoint returned OK. OpenAPI also reported the existing duplicate get_config operation ID warning.

---

### cookbook/05_agent_os/35_voice/check_microphone.py --wav --debug

**Status:** PASS

**Description:** Sent a synthetic WAV through the dictation-only microphone checker with the local transcription stub.

**Result:** WebRTC connected and delivered 2.48 seconds of PCM. The check used no physical microphone or external API.

---

### libs/agno/tests/unit/agent/test_voice.py and frontend voice checks

**Status:** PASS

**Description:** Ran 23 SDK tests, including two-turn WebRTC sessions, ordered synthesis and a simulated realtime tool call with history. Ran 23 frontend tests across the voice hook and chat input container. Used Chrome with synthetic input and local providers to check both one-way modes.

**Result:** Chrome completed two dictations and one typed request. Two synthetic one-second phrases with 800 ms startup each produced all 100 audio frames without a playback underrun. Live OpenAI calls and subjective speech quality remain unverified.

---

### Realtime connection recovery

**Status:** PASS

**Description:** Simulated setup and mid-response timeouts and blocked playback while a local WebSocket server sent 500 audio frames and a ping.

**Result:** The ping received a pong before playback resumed and all 500 frames arrived. Setup retried once. A mid-response failure left the next turn available without replaying the failed run. All 26 SDK voice tests and 24 frontend tests passed. Live provider recovery remains unverified.

---

### Persistent Realtime WebRTC call

**Status:** PASS

**Description:** Ran 27 SDK tests and 25 frontend tests. A local Chrome test used synthetic microphone input, WebRTC, the OpenAI SDK and a local WebSocket provider simulator.

**Result:** A single socket handled two turns. A simulated provider speech event cancelled the first reply and the second finished with no playback underrun. SDK tests covered manual commit, late response filtering and a third turn after reconnect. Real OpenAI VAD sensitivity, acoustic echo and live latency remain unverified.

---

### Realtime interruption confirmation

**Status:** PASS

**Description:** The Chrome simulator injected an echo and an empty transcript during playback, followed by a different utterance. The SDK test also included a brief acknowledgment and an explicit stop.

**Result:** The first two detections left playback running. The distinct utterance cancelled the first response and the second reply finished. All 27 SDK voice tests passed. Actual room acoustics remain unverified.

---

### Voice provider separation and immediate interruption

**Status:** PASS

**Description:** Checked cookbook startup with the optional Gemini agent, ran 28 SDK voice tests and 25 frontend tests, and checked both provider SDKs against local WebSocket simulators.

**Result:** Chrome interrupted OpenAI playback on speech onset before transcription. Two simulated Gemini Live turns returned audio, a transcript and tool results, with history sent on the second turn. The first simulator run timed out because it expected different JSON field names. It passed after correcting the simulator. Both upstream services were simulated. Live Google requests and real microphone behavior remain unverified.

---

### cookbook/05_agent_os/35_voice/voice_team.py

**Status:** PASS

**Description:** Checked the registered route, realtime leader and two text members with `--check`. Tested delegation with a simulated realtime model and a local member model.

**Result:** The leader received the member's result, spoke only its own answer and retained history for the next turn. A Chrome WebRTC check with synthetic input and a simulated provider completed a second turn after an interruption.

---

### cookbook/05_agent_os/35_voice/voice_super_agent.py

**Status:** PASS

**Description:** Ran `--check` for realtime, Gemini, cascade, STT, TTS and off. Verified Super Agent session ownership, team scopes and configurable voice in the SDK tests.

**Result:** All configurations loaded. The Chrome voice controls connected to the Super Agent route, interrupted one reply with voice interruption explicitly enabled and completed the second on one simulated provider connection. No live provider or physical microphone was used.

---

### cookbook/05_agent_os/35_voice/voice_agent.py

**Status:** PASS

**Description:** Checked the combined demo with `--check` and started the authenticated server locally.

**Result:** The health endpoint returned OK. OpenAPI generation reported a duplicate operation ID for the existing component configuration route.

---

### cookbook/05_agent_os/35_voice/voice_super_agent.py and voice_agent.py

**Status:** PASS

**Description:** Rechecked the combined demo and the Super Agent demo after making OSManager voice opt-in.

**Result:** The explicit realtime configuration and the off setting both loaded as expected. The combined demo passed its configuration check. The existing duplicate get_config operation ID warning remains.

---

### cookbook/05_agent_os/35_voice/voice_agent.py and voice_super_agent.py

**Status:** PASS

**Description:** Checked registration of Company tools and web search. Ran configuration checks for all six manager settings and the combined demo. Tested task creation with a scripted model and an isolated SQLite database. Tested a delayed team via Chrome, WebRTC and a simulated OpenAI Realtime service.

**Result:** The authorized user recorded a Ready task. The negative permission test created no task. The browser received progress audio at about eight seconds, then the team's result and a completed turn. A separate disconnect test showed an accepted run finishing after the voice turn closed. Live web and news toolkit checks each returned one result for a public query. No physical microphone or live OpenAI model was used.

---

### cookbook/05_agent_os/35_voice/voice_team.py

**Status:** PASS

**Description:** Rechecked standalone team configuration with `--check`.

**Result:** The realtime leader and both text specialists loaded successfully.

---

### cookbook/05_agent_os/35_voice/voice_super_agent.py

**Status:** PASS

**Description:** Tested a signed-in WebRTC call through the Super Agent voice route with a simulated realtime provider and a temporary SQLite database.

**Result:** The provider was offered `add_company_task`, `run_team` and `web_search`. The task tool created one Ready task for GitHub issue triage with `start=false`. The test database was discarded. No task was created in the live workspace.
