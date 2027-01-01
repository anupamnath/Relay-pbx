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
