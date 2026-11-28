# Server API, version 1

The device depends only on this contract. It is the same for every
speech-to-text provider.

All endpoints except health need `Authorization: Bearer <APP_TOKEN>`.
Transcript text is printable ASCII on one line (no Enter, no emoji).

HTTP errors: `{"error": {"code": "...", "message": "..."}}`

## GET /api/v1/health

`{"status": "ok", "api": "v1"}`. No token needed.

## GET /api/v1/info

`{"api": "v1", "product": "...", "machine": "Windows PC", "stt": {"provider": "..."}}`

## POST /api/v1/transcribe

The request body is the audio file itself, not a multipart form. Send
`Content-Type: audio/mpeg` or `audio/wav` and a `Content-Length`.

`200`: `{"text": "...", "duration_ms": 2719, "processing_ms": 1250, "machine": "..."}`

`text` is empty when there is no speech.

| Status | code | Meaning |
| --- | --- | --- |
| 400 | `empty_audio`, `bad_audio`, `incomplete_upload` | Fix the upload |
| 401 | `unauthorized` | Missing or wrong token |
| 413 | `too_large` | Over the size limit (25 MB) |
| 415 | `unsupported_media_type` | A form was sent instead of raw audio |
| 502 | `stt_failed` | The provider failed |

## WebSocket /api/v1/transcribe/stream

Send the token in the `Authorization` header. A bad token gets HTTP 403.

Audio is raw PCM: signed 16-bit little-endian, 16000 Hz, mono, in binary
frames of any size. No WAV header.

1. Server: `{"type": "ready", "sample_rate": 16000, "channels": 1, "format": "pcm_s16le", "machine": "..."}`
2. Client (optional): `{"type": "start", "sample_rate": 16000, "channels": 1, "format": "pcm_s16le"}`
3. Client: binary audio frames.
4. Server, whenever a phrase is finished:
   `{"type": "transcript", "final": true, "seq": 0, "text": "...", "start_ms": 0, "end_ms": 2240}`
   Phrases arrive in order, without leading or trailing spaces.
5. Client, on button release: `{"type": "stop"}`
6. Server: remaining transcripts, then `{"type": "done", "segments": 3}`, then closes.

Errors: `{"type": "error", "code": "...", "message": "..."}` then close. Codes:
`unsupported_format`, `bad_message`, `timeout` (nothing received for 15 s),
`too_long` (over 10 minutes), `stt_failed`, `internal_error`.

Closing the connection without `stop` discards the unfinished audio.
