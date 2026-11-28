# Kehkey: ESP32 Bluetooth push-to-talk voice keyboard (POC)

> This file is the project brief plus a progress log. Read the **Progress**
> section at the bottom before doing anything, and keep it updated.

## At the start of every session
The owner switches between a Windows PC and a MacBook Pro (requirement added
2026-11-28: "every time I start I should be able to tell which machine I am
on").

1. Run `uv run --no-project server/app/machine.py`.
2. Begin the first reply by naming the machine, e.g. "You're on: Windows PC".
3. If the owner says which machine they are on, that wins. Point out any
   mismatch.
4. Use that machine's notes under **Machines**, and its shell (PowerShell on
   Windows, zsh on macOS). Update the notes when facts change.

## Goal
An ESP32 acts as a Bluetooth LE keyboard with one button. While I hold the
button, it records my speech. The audio goes over Wi-Fi to a speech-to-text
(STT) server, and the text is typed into whatever text field is focused on
the paired device. The paired device should need no extra software.

## Name
"Kehkey" is the working name (project folder: kehkey). It may change, so
keep the product and device name in config, not scattered through the code.
The BLE device name is "Kehkey".

## Architecture
ESP32 --(Wi-Fi, local network)--> STT server on my computer --> Whisper
ESP32 <-- text -- STT server
ESP32 --(BLE keyboard)--> paired device

The repo has two parts: firmware/ (PlatformIO) and server/ (Python, FastAPI).

## Hardware
- ESP32 NodeMCU 30-pin dev board (normally ESP32-WROOM-32: about 520 KB RAM,
  4 MB flash, no PSRAM), CP2102 USB chip. Verify the chip and flash size
  once connected.
- Button: onboard BOOT button (GPIO0) for the whole POC. It is a strapping
  pin, so it must not be held during power-on or reset. Keep the pin number
  configurable so I can add an external button later (to GND, INPUT_PULLUP).
- Mic (final phase only, not wired yet): INMP441 I2S digital mic.
- Possible fallback if memory is not enough: ESP32-S3 with PSRAM.

## STT server
- Use Whisper running locally on my computer (suggest faster-whisper). No
  paid API and no API key. Check my CPU, GPU and RAM, then recommend a model
  size (for example base.en or small.en).
- Must be easily swappable with an API-based service later. Define one
  provider interface with two operations: transcribe a file, and transcribe
  a stream. Implement only the local Whisper provider now. Select the
  provider through a config value or environment variable.
- The ESP32 talks only to my server, with the same endpoints and response
  format whichever provider is used. Switching provider must not require a
  firmware change. API keys, if added later, stay on the server.
- Whisper is not natively streaming. For the streaming endpoint, use voice
  activity detection to split speech at pauses, transcribe each segment, and
  send it back as a final transcript. Flush the remaining audio on release.
- Plain HTTP and ws:// on the local network are fine for the POC. Listen on
  the LAN, and require a simple shared token from the ESP32.

## Decisions already made
- Type the text as keystrokes. Do NOT rely on Ctrl+V, because a BLE keyboard
  cannot set the host's clipboard.
- English only for the POC, US keyboard layout. Non-Latin scripts and emoji
  are out of scope.
- The ESP32 supports 2.4 GHz Wi-Fi only. The ESP32 and the computer must be
  on the same network.
- Type only FINAL transcripts, phrase by phrase. Live partial typing with
  Backspace corrections is a later option, only if final-only feels too slow.
- Toolchain: PlatformIO from the command line, Arduino framework. If I am on
  Windows, run natively, not in WSL.
- No emulator for Bluetooth testing. Test on the real board.

## Phases
0. (No board needed) Build and test the Whisper server first using a test
   audio file on my computer, including both the file and streaming
   endpoints. Also write the phase 1 firmware and check that it compiles
   with: pio run
   Do not mark any firmware phase as complete until I test it on the real
   board.
1. (Board needed) BOOT button press types "hello world" over BLE.
2. Button press uploads data/sample.mp3 from LittleFS to the server (read in
   small chunks) and types the returned text.
3. Button press streams data/sample.wav over a WebSocket in chunks at
   real-time speed (PCM audio, WAV header handled), and types final
   transcripts as they arrive.
4. Replace the file with the live INMP441 mic: stream while the button is
   held, stop and flush the last transcript on release. Propose the wiring
   before I connect anything.

## Audio files and formats
I will record a 3-5 second clip saying "This is a test of my voice keyboard"
and save it as input.m4a in the firmware folder. Run these from that folder.

Create the data folder:

    mkdir data

Compressed MP3 (16 kHz, mono, 32 kbps), for phase 0 and phase 2:

    ffmpeg -i input.m4a -ar 16000 -ac 1 -c:a libmp3lame -b:a 32k data/sample.mp3

Uncompressed WAV (16 kHz, mono, 16-bit PCM), for phase 0 and phase 3:

    ffmpeg -i input.m4a -ar 16000 -ac 1 -c:a pcm_s16le data/sample.wav

Upload both files to the board (only once the board is connected):

    pio run -t uploadfs

Live mic (phase 4): capture directly at 16 kHz, mono, 16-bit PCM from the
INMP441 and stream it as is (about 32 KB per second). Do not record at a
higher rate and downsample, and do not encode to MP3 on the ESP32.

## Constraints and risks
- Use NimBLE to save RAM. Some older BLE keyboard libraries do not build with
  newer ESP32 cores or NimBLE versions, so check compatibility and pin
  library and platform versions.
- Main risk: BLE and Wi-Fi together without PSRAM. Log free heap at each
  stage and tell me early if it is too tight.
- Do not try to buffer long recordings in RAM.
- Keep Wi-Fi credentials, server address and token in a git-ignored header,
  with a committed example file. I will fill in the real values myself.
- Handle failures (no Wi-Fi, BLE not connected, server unreachable, STT
  error) with clear serial logs, and never type error messages into the host.

## Future roadmap (distant future, do NOT build now, but design for it)
Product
- Two modes: typing device (current) and notes taker.
- Notes mode uses press to start and press to stop.
- microSD card for longer recordings and offline use.
- Possible move to ESP32-S3 with PSRAM and battery power.
- A small screen shows status and a QR code.

Accounts and data
- Users create an account. The server is the source of truth for notes,
  audio and device settings.
- The app reads and writes through the server, not from the device.
- Link a device to an account by scanning its QR code (short-lived claim
  code). Each device gets its own revocable token.
- The device records to SD, uploads when online, resumes interrupted
  uploads, and deletes local audio only per a retention setting and only
  after the server confirms receipt.
- Settings (mode, keyboard layout, STT service) are changed in the app and
  fetched by the device when online.

Connectivity
- Getting the device online is a manual user step. Wi-Fi details are given
  to the device locally (BLE or a setup page on the device) and saved in
  NVS, with support for several networks.
- The app cannot enable the phone hotspot. The user turns it on.
- The app shows setup progress step by step, times out after about 30
  seconds, and gives a specific error with a retry option.

Server
- Hosted online later, running our own Whisper model, with the STT provider
  swappable. HTTPS/WSS, easy to containerise.
- Encrypt data in transit and at rest, and let users delete their data.

What this means for the POC
- Keep firmware modular: audio source, audio destination (stream or file),
  text output, button handling, mode logic and config are separate.
- Keep board pins in one place and the server URL fully configurable.
- Version the server API and keep authentication separate.
- Before finalising the board, test TLS/wss with BLE and log free heap.
- Do not add accounts, app, SD card, screen or notes code during phases 0-4.

## How to work with me
- First save this brief to CLAUDE.md and keep a progress section updated, so
  we can resume in a later session.
- Check my setup (OS, Python, PlatformIO, ffmpeg) and help install what is
  missing. Check the serial port and CP2102 driver when the board is
  connected. Use a Python virtual environment for the server.
- Help me find the computer's local IP and allow the server port through the
  firewall.
- Do one phase at a time. Build, run, read the logs, tell me exactly how to
  test, and wait for my confirmation before the next phase.
- I will do the physical steps: plugging in, pairing Bluetooth, pressing the
  button, wiring.
- Give every command in full, ready to copy and paste.

---

## Progress

Current phase: **4, not started**. **Phase 3 is complete**: confirmed on the
real board by the owner on 2026-11-28 ("Phase 3 OK"). Next: investigate the
network stalls (see Phase 3 below), then propose the INMP441 wiring before the
owner connects anything. Phase 0 was confirmed by the owner on
2026-11-28 ("works"). **Phase 1 is complete**: confirmed on the real board by
the owner on 2026-11-28 ("works as expected") with the type-on-release build.

**Phase 2 is complete**: confirmed on the real board by the owner on 2026-11-28
("working") over the PC's Mobile Hotspot. Server log: the board
(192.168.137.102) reached `/api/v1/info`, then two uploads returned HTTP 200
(29,834 bytes, 1.55 s and 1.41 s processing, 73 characters each).
Failure cases not reported as tested.

Heap with BLE + Wi-Fi (bytes free / largest block 110,580 throughout): boot
220,960; BLE started 197,976; Wi-Fi started 147,600; idle after use 146,124;
**lowest ever 126,448** (during upload). Not tight.

Owner feedback after Phase 2: one character lost ("ecording"; the board's log
had the correct text), and typing looked slow (73 characters in about 2.0 s;
they compare it with Wispr Flow's instant paste). Fix on 2026-11-28, **awaiting
board test**: one report per character, request an 11.25-15 ms connection
interval, pace to the actual interval (8-20 ms), release twice at the end.

**Result of that fix (2026-11-28, 20 presses into Notepad): worse.** Only 6
lines complete, 26 characters lost; connection interval 15 ms, 74 characters
in about 1.17 s. **Every loss is directly after a space.** Suspects, untested:
Notepad spell check/autocorrect (the lossless Phase 1 test typed into a .yaml
tab), or Wispr Flow, which was running. Added `kPauseAfterSpaceMs = 50`
(compiles, not yet uploaded). Over those 20 presses: heap lowest 122,872;
replies 1.8-2.0 s.

**Fixed (board test 2026-11-28): 18 presses, 18 perfect lines** with the 50 ms
pause after spaces. 74 characters now take about 1.9 s (15 ms per report);
replies 1.86-2.14 s; heap lowest 122,708. Do not shorten the pause or remove it
without repeating this test. Cause not confirmed: no spell check in Notepad.
A dictation tool that watches the keyboard (Wispr Flow) was running on the PC;
whether it plays any part is untested.

Also seen: second upload took 5.2 s total with 1.37 s server processing (first:
1.9 s). Cause unknown; matters for Phase 3 streaming. One "pairing failed /
Host reset reason=19" right after a reset, which recovered by itself.

Phase 2 (2026-11-28):
- Owner chose the iPhone hotspot.
- `FileUploadMode` replaced the Phase 1 demo mode. Triggers on release, types
  the transcript plus a space. Checks `/api/v1/info` when Wi-Fi comes up.
- Partition table changed to `huge_app.csv` (no OTA): the default app partition
  was 93.6% full.
- `ArduinoJson@7.4.3` added. Board settings are `SERVER_URL`, `SERVER_TOKEN`,
  `WIFI_SSID`, `WIFI_PASSWORD` in `firmware/include/secrets.h`.
- To do: owner fills secrets.h, adds firewall rule, uploads firmware and files,
  tests. Report heap with Bluetooth and Wi-Fi together.

Phase 1 board test, 2026-11-28 (build that typed on press):
- Upload worked with BOOT held. Paired with the Windows PC, bonded.
- 16 presses gave 16 complete copies, none missing or doubled.
- Heap (bytes free / largest block): boot 252,108 / 110,580; BLE started,
  connected, paired and after typing 230,932 / 110,580. No leak.
- Owner wanted typing on release; changed, re-uploaded and accepted.

Owner's own recording (7.25 s, real voice, `small.en`): transcribed as a clean
sentence by both endpoints and accepted by the owner. File: 1.21 s processing.
Stream: 0.61 s after release (the phrase had already closed on trailing
silence).

### Phase 3 (2026-11-28, complete)
Board test, 9 complete runs: four phrases at about 7.5, 14.9, 17.2 and 21.7 s;
longest send 8-11 ms; furthest behind 66-71 ms; done 0.7-1.0 s after the audio;
lowest heap 113,040; typing task had 2,312 bytes of stack unused. No letters
lost. **A few spaces after a full stop were missing** at the end of a phrase
(the log shows they were sent; cause unknown). Spaces inside phrases all
arrived. Changed so the space leads the next phrase, plus one after the last
phrase. Press-during-stream and server-stopped tests not yet reported.
Missing spaces in pasted *monitor* text ("thelast") are a copy artifact.

Retest with the spacing change (2026-11-28): **5 of 5 streams typed perfectly**
including all spaces; presses during a stream were ignored; with the server
stopped, two presses failed cleanly after 5 s and typed nothing. Lowest heap
111,172.

**Risk found: network stalls.** In this retest the longest blocked send was
0.6-4.5 s (furthest behind 1.0-4.5 s), against 8-11 ms in the first session.
One connect took 1.5 s. Signal was strong (-23 dBm, channel 6). Cause unknown;
the Phase 2 upload that took 5.2 s may be related. Harmless with a file. For
the live mic, 4.5 s is about 144 KB of PCM, more than the free heap. The
WebSocket library gives up on a send after 5 s. Investigate before phase 4.
(The firmware's "built" time only changes when `main.cpp` is recompiled.)
- `StreamMode`: press and release starts; `WavFileSource` (a `PcmSource`, so
  the mic can replace it) releases 64 ms chunks at real-time speed; `SttStream`
  uses `links2004/WebSockets@2.7.3`; `TypingQueue` types on its own task.
- `kStreamAudio` in `app_config.h` selects streaming or the Phase 2 upload.
- RAM 58,988 bytes static, flash 1,250,981 of 3,145,728.
- `data/sample.wav` is now from `input2.m4a` (20.9 s). Server-side check: four
  phrases, split at pauses of 1.92, 0.77 and 2.69 s.
- Check on the board: typed text complete **while Wi-Fi is busy**, the log's
  "furthest behind" and "longest send" figures, heap.
- Phase 4 notes: change the trigger to hold-to-talk; a blocking send must not
  stall the mic (separate capture task and buffer); the mic must start at press
  while the socket is still connecting.

### Status
- [x] Server: health, info, file and streaming endpoints, token, provider
      interface. 43 tests pass, including the real model (synthetic voice).
- [x] Owner's own recording (`firmware/input.m4a`) tried against the server,
      and converted to `firmware/data/sample.mp3` and `sample.wav`.
- [x] Phase 1 firmware written; `pio run` succeeds (RAM 35,580 bytes static,
      flash 597,361 of 1,310,720 bytes).
- [x] CP2102 driver installed 2026-11-28 (Silicon Labs VCP 6.7.6, from the
      owner's download; signatures checked). Board is on COM3.
- [x] Chip verified from the boot log: ESP32-D0WD-V3 rev 3, 2 cores, 4096 KB
      flash, no PSRAM. The board cannot enter download mode by itself: hold
      BOOT from before starting the upload until "Writing at".
- [x] GitHub: `origin` is https://github.com/ishaankarnik11/kehkey.git
      (public). `main` holds Phases 0-2. Branch `phase-3` holds Phase 3 on top
      (pushed 2026-11-28, not merged into `main`). Commit, push and merge only
      when the owner asks.
- [x] Phase 1 tested on the board.
- [x] Phase 2 tested on the board.
- [x] Phase 3 tested on the board.
- [ ] Phase 4.

### Choices made
- `espressif32@6.13.0` (Arduino core 2.0.17, lighter on RAM than 3.x) and
  `NimBLE-Arduino@2.5.2`. The BLE keyboard is our own small module on
  NimBLE's HID device class; no third-party keyboard library.
- Whisper `small.en`, int8, CPU, 8 threads, beam 5.
- VAD: Silero through `pysilero-vad`; a 600 ms pause ends a phrase.
- Upload is the raw file as the request body (easy to send in chunks).
- Server settings use the `APP_` prefix so the product name can change.
- Python 3.11 through `uv`; dependencies locked in `server/requirements.txt`.

### Benchmark, Windows PC (best of 3, 8 threads, beam 5, synthetic voice)
| Model | 2.7 s clip | 11.5 s clip |
| --- | --- | --- |
| base.en | 0.34 s | 0.42 s |
| small.en | 1.22 s | 1.46 s |

Both transcribed the synthetic clips perfectly, so accuracy on real speech is
still to be compared. Streaming test: last phrase arrived 0.97 s after release.

### Watch
- BLE + Wi-Fi memory is unmeasured. Log heap in phase 2 and report early.
- Flash: Wi-Fi, HTTP and later TLS may not fit the default 1.25 MB app
  partition. Be ready to change the partition table.
- Phase 3: typing blocks the main loop; it must not stall audio streaming.
- Phase 2: the first connection test depends on the firewall rule (README)
  and on the network letting clients reach each other (phone hotspot).

## Machines

### Windows PC (set up 2026-11-28)
- Project at `C:\kehkey`. Windows 11 Home 10.0.26200, native (no WSL).
- AMD Ryzen 7 5700X3D (8 cores / 16 threads), 32 GB RAM, Radeon RX 9060 XT
  (no CUDA, so Whisper runs on the CPU).
- Installed: uv, Python 3.11 (uv), PlatformIO 6.2.0 (`uv tool`), ffmpeg 9.0.2
  (winget), git. `python` on PATH is only the Microsoft Store stub; use
  `server\.venv\Scripts\python.exe`.
- Network on 2026-11-28: iPhone hotspot, 2.4 GHz, PC at 172.20.10.11, profile
  Public. The IP can change. The SSID contains a curly apostrophe (U+2019).
- Firewall rule "STT server (TCP 8000)": added by the owner 2026-11-28,
  confirmed enforced on the Public profile.
- 2026-11-28: a tablet could not open the server over the iPhone hotspot. The
  PC saw only the gateway (no ping or ARP reply from any other address), while
  the server and firewall checked out. Likely the hotspot isolates its clients.
  Proposed instead: Windows Mobile Hotspot (PC at 192.168.137.1, 2.4 GHz) or a
  home router.
- Later on 2026-11-28 the owner added a Wi-Fi repeater fed by the iPhone
  hotspot, for the PC and the tablet. PC now on Ethernet at 172.20.10.13/28
  (Wi-Fi disconnected, profile Public). The PC can ping another client
  (172.20.10.12). Tablet-to-server and board tests still to be done. The board
  should join the repeater's network, not the iPhone's.
- Owner then reported "still no success" through the repeater. Cause not
  established; `secrets.h` still had the old address (.11) at that point.
  Windows reports Mobile Hotspot capability "Enabled" and the Wi-Fi adapter is
  free (internet comes over Ethernet), so a PC-hosted hotspot was recommended.
- 2026-11-28: **Windows Mobile Hotspot works**: SSID `ISHAAN-PC`, PC at
  192.168.137.1, tablet connected and pingable. Band was "Auto"; set 2.4 GHz.
  `firmware/tools/write_secrets.ps1` writes `secrets.h` from the hotspot
  settings and `server/.env` (the hand-filled file contained pasted commands).
- **Resolved:** the tablet loads
  `http://192.168.137.1:8000/api/v1/health` (it had been opening port 8080).
  Next: owner updates `secrets.h`, uploads firmware and files, tests Phase 2.

### MacBook Pro
- Not set up yet. See the macOS steps in README (untested). Dependencies
  resolve for Apple Silicon.
