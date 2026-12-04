# Server API, version 1

The device depends only on this contract. It is the same for every
speech-to-text provider.

All endpoints except health need `Authorization: Bearer <APP_TOKEN>`.
Transcript text is printable ASCII on one line (no Enter, no emoji).

HTTP errors: `{"error": {"code": "...", "message": "..."}}`

## GET /api/v1/health

`{"status": "ok", "api": "v1"}`. No token needed.

## GET /api/v1/info

`{"api": "v1", "product": "...", "machine": "Windows PC", "stt": {"provider": "...", "label": "Sarvam", "currency": "INR"}}`

The top-level fields of `stt` describe the default service. `stt.choices` lists
every service the device may use, in menu order:
`[{"id": "sarvam", "label": "Sarvam", "currency": "INR"}, ...]`. A device picks
one by adding `?provider=<id>` to either transcribe endpoint; without it the
default is used. An id that is not offered gets `unknown_provider` (HTTP 400, or
an `error` message on the stream instead of `ready`).

`label` is a short name for the screen. `currency` is empty for a free service.
Cost objects are `{"billed_seconds": 3, "amount": 0.0245, "currency": "INR"}`:
the server's estimate from list prices, before taxes.

## POST /api/v1/transcribe

The request body is the audio file itself, not a multipart form. Send
`Content-Type: audio/mpeg` or `audio/wav` and a `Content-Length`.

`200`: `{"text": "...", "duration_ms": 2719, "processing_ms": 1250, "machine": "...", "cost": {...}}`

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

Add `?mode=dictation` (default `live`; combine with `provider` using `&`) to get
the whole text at the end instead of phrase by phrase: nothing but `usage`
messages arrives until the client sends `stop` (or something fails), then one or
more `transcript` messages, each about `APP_DICTATION_PIECE_CHARS` long, which
join with single spaces. On a failure the text so far is sent before the `error`.
`ready` repeats the `mode`; an unknown one gets `unknown_mode`. Dictation audio
is transcribed in stretches of up to `APP_DICTATION_STRETCH_MS`, not cut at each
pause.

A dictation may also ask for a cleanup level with `refine=off|light|smart`
(without it, the server's default). `/info` lists them as
`"refine": {"default": "off", "choices": ["off", "light", "smart"]}`, `ready`
repeats the one in use as `refine` (`off` for live mode), and one not offered
gets `unknown_refine`.
With `APP_REFINE_LEVEL` other than `off`, the dictated text is cleaned up before
those messages are sent, which can add up to `APP_REFINE_TIMEOUT_S` (`smart`:
`APP_REFINE_SMART_TIMEOUT_S`) after `stop`. The messages and their format are the same.

A device that can start a new line adds `newlines=1` (dictation only). The text
may then contain `\n`, for lists and paragraphs, which it should type as
Shift+Enter. Without it, text never contains a line break.

1. Server: `{"type": "ready", "sample_rate": 16000, "channels": 1, "format": "pcm_s16le", "machine": "...", "provider": "sarvam", "service": "Sarvam", "currency": "INR", "mode": "live"}`
2. Client (optional): `{"type": "start", "sample_rate": 16000, "channels": 1, "format": "pcm_s16le"}`
3. Client: binary audio frames.
4. Server, whenever a phrase is finished:
   `{"type": "transcript", "final": true, "seq": 0, "text": "...", "start_ms": 0, "end_ms": 2240}`
   Phrases arrive in order, without leading or trailing spaces.
   With a paid service, each phrase sent to it is first reported as
   `{"type": "usage", "billed_seconds": 3, "amount": 0.0245, "currency": "INR"}`,
   even if no words come back. Clients ignore message types they do not know.
5. Client, on button release: `{"type": "stop"}`
6. Server: remaining transcripts, then `{"type": "done", "segments": 3}`, then closes.

Errors: `{"type": "error", "code": "...", "message": "..."}` then close. Codes:
`unsupported_format`, `bad_message`, `timeout` (nothing received for 15 s),
`too_long` (over 10 minutes), `stt_failed`, `internal_error`.

Closing the connection without `stop` discards the unfinished audio.
