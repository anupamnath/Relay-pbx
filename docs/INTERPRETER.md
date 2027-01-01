# Live interpreter

The interpreter uses two independent streaming speech-to-speech model sessions on a connected two-party call. The default service is OpenAI Realtime Translation. No model, API key or paid account is included. The provider receives both sides of the call when enabled. This is an online integration. A local endpoint would need to implement the same streaming translation protocol.

## Set up a private test

1. Confirm access to the translation model and the desired output languages, and check the provider's cost and retention terms. Verify both participants agree to the processing. Use synthetic test content first.
2. Supply RELAY_TRANSLATE_KEY through the service manager or a local environment variable. Keep secrets out of the panel, source tree and logs. In an interactive Bash shell, the following prompt hides input.

```sh
read -rs -p "Translation API key: " RELAY_TRANSLATE_KEY
echo
export RELAY_TRANSLATE_KEY
./relay-pbx
```

3. Use a connected two-party call. Open **Interpreter** and the call's **…** menu. Choose the language the caller should hear on the left and the language the recipient should hear on the right. For example, the caller speaks English and the other party speaks Spanish. Choose English first and Spanish second.
4. Confirm consent, then select **Start interpreting**. The server opens two sessions. Speech from each participant is routed to the other participant's language. The language selectors describe the ears receiving the audio. They do not force the model to recognize only a specified input language. Unsupported language pairs can fail.
5. Check a short sentence in each direction. Check names, numbers, silence and interruptions with fluent listeners. Confirm that only the intended party hears each translation. Press **Stop interpreting** to restore direct speech. Hold or transfer also stops interpretation. Verify direct audio before resuming sensitive discussion.

Streaming can incur provider charges in both directions. Each participant's output captions are delivered to their connected browser if available. The admin can also view recent caption text in call controls. The latest 500 characters per direction are held in memory during interpretation. Relay omits captions from its CDRs. If an extension has recording enabled, Relay writes the original two-party mix to disk independently of the interpreter. The provider's own data handling is separate.

## Protocol

| Stage | Implementation |
| --- | --- |
| Default connection | `wss://api.openai.com/v1/realtime/translations?model=gpt-realtime-translate` |
| Authorization | Server-side Bearer key in the WebSocket handshake |
| Configuration | `session.update` sets `audio.output.language` for the receiving party |
| Input | Each source is resampled from 8 kHz to 24 kHz mono PCM16. Five 20 ms frames are sent together using `session.input_audio_buffer.append`. |
| Output | `session.output_audio.delta` is decoded, resampled and played on the opposite leg. `session.output_transcript.delta` updates that listener's caption. |
| Failure | Establishment times out after ten seconds. A rejected or closed translation session shuts down both streams and restores direct audio. There can be silence during setup. A connected but stalled provider may require manual stop. |

Review the [translation guide](https://developers.openai.com/api/docs/guides/realtime-translation) and [translation client events](https://developers.openai.com/api/reference/resources/realtime/translation-client-events) before enabling a paid pilot. RELAY_TRANSLATE_URL is a host-level override for a trusted compatible service. The configured key is sent to that address. Do not set it to an untrusted destination.

**Verification boundary.** The bundled test launches an isolated loopback WebSocket fixture. It acknowledges language selection, returns submitted audio, and emits distinct caption markers in both directions. This checks frame transport and routing. It cannot validate recognition, translation, model access, quality or live latency. No participant's speech was sent to a commercial provider during this build.

## Version 0.3: Configure a provider in the console

Open **System → AI provider** as the workspace administrator. Select a protocol, enter full endpoints and models, enter keys in the password fields, and save. The old environment-managed realtime key remains a fallback when no workspace profile is set. Disabling a profile disables that workspace's interpreter. Blank keys are retained only when the same protocol and endpoint are unchanged; explicit clear removes them. API keys are hidden in state responses, but the server stores panel-configured credentials in the local SQLite data directory. Protect the data directory and backups as secrets; at-rest encryption is not implemented.

| Protocol | Translation connection | Speech endpoints |
| --- | --- | --- |
| Realtime audio-to-audio | Compatible OpenAI translation WebSocket, default URL above | Built into the streaming service |
| OpenAI-compatible | Full HTTPS chat-completions URL and chosen GPT, local model or other compatible model ID | Separate OpenAI-compatible transcription and WAV synthesis |
| Anthropic | `https://api.anthropic.com/v1/messages`, chosen Claude model ID | Separate speech APIs |
| OpenCode | OpenCode inference gateway compatible chat-completions endpoint, selected supported model ID | Separate speech APIs |

Consult the [OpenCode gateway documentation](https://opencode.ai/docs/zen/) for the current endpoint, supported model/protocol and access requirements. The adapter supports the OpenAI-compatible chat protocol with a stable per-direction session header, not execution of OpenCode coding agents. For Claude or providers offering Anthropic-shaped endpoints, use Anthropic mode as supported by the endpoint. A text-only model does not become a direct audio streaming model by supplying its API key.

Microsoft, local LLM servers, or other vendors may work through a compatible adapter. Arbitrary proprietary protocols are not automatically supported. STT must accept a multipart WAV file plus model and language, and return JSON containing `text`. TTS must accept an OpenAI-style JSON request (model, voice, input and response_format=wav) and return PCM WAV. API subscriptions and model IDs are supplied by the operator. Use HTTPS/WSS; loopback HTTP/WS requires explicit `RELAY_AI_ALLOW_LOCAL=1`. Restrict hosts with `RELAY_AI_HOSTS` if desired.

```mermaid
flowchart LR
    A[Caller audio] --> B[Voice activity and utterance buffer]
    B --> C[STT API]
    C --> D[Text translation LLM]
    D --> E[WAV TTS API]
    E --> F[Recipient audio and caption]
```

Two independent directions operate in parallel, but the text-model pipeline is **turn-based** (speech detection and segmentation, then transcription, translation and playback), not continuous native speech-to-speech streaming. The pipeline uses bounded buffers and HTTP timeouts; failures stop interpreting and restore direct audio. Inaccurate translation, latency and interruptions are possible. For true native streaming use the realtime protocol.

### Example test

Use synthetic sentences; obtain consent and review all three services' retention/cost terms. Start a private two-party test call, select receiving languages, confirm consent and start interpreting. Test both directions, captions, stopping, and disconnecting a provider. The 0.3 loopback fixtures cover the transcription → translation → synthesis API sequence and key redaction; no commercial provider calls or actual translation-quality evaluations were performed.
