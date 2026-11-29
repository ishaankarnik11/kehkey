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

Current phase: **waiting for the digital mic (phase 7)**. Phases 5 (external
button) and 6 (display) are complete. Phase 8 (battery) is deferred. Cloud speech-to-text is working with Sarvam (all 2026-11-29; see the
Phase notes below). **Phase 4 is closed** by the owner (2026-11-29, "there is nothing to do
in phase 4"), with the limitation that the MAX4466 needs very close speech.
**Nothing after Phase 3 is committed yet.** **Phase 3 is complete**: confirmed
on the real board by the owner on 2026-11-28 ("Phase 3 OK"). Phase 0 was
confirmed by the owner on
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

How it works:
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

### Before phase 4 (proposed 2026-11-28)
- **Mic changed:** the owner's mic is a **MAX4466 analog module**, not the
  INMP441 in the brief. Wiring (diagram `docs/wiring-max4466.png`), not yet
  confirmed: VCC 3V3, GND GND, OUT **GPIO34** (ADC1, usable with Wi-Fi).
  Phase 4 must read it with the ESP32 ADC (I2S built-in ADC mode, 16 kHz),
  remove the DC offset and scale to 16-bit; keep it behind `PcmSource` so an
  INMP441 can replace it. Expect more noise than a digital mic; test accuracy.
- No SD card is needed (`SD` on an INMP441 is its data pin).

### Phase 4 (branch `phase-4`, not committed; compiles, not yet on the board)
- Owner reported "wiring done" 2026-11-28 (no photo; verify with the check).
- `AnalogMic` (a `PcmSource`): I2S built-in ADC mode, capture task, 64 KB
  buffer, DC removal. Logs a start-up check (rest level should be near 2000,
  background level, samples per second) and levels while recording.
- `config::kMode`: `Microphone` (hold to talk), `StreamFile`, `UploadFile`.
- Server: `APP_SAVE_STREAM_AUDIO=true` saves each stream to
  `server/testdata/streams/`. 45 tests pass.
- `firmware/tools/read_serial.py COM3 <seconds>` resets the board and prints
  its log (close the monitor first).
- First board check (2026-11-28): rest level 1943 and 1599 on two starts (mic
  responding), background -17 dB (far too loud), **88,192 samples per second**
  (16 kHz overflows the ESP32 I2S clock divider in ADC mode). Heap with the
  buffer: about 60,500 free after Wi-Fi, lowest 57,224, largest block 47,092.
- Fix, awaiting board check: sample at 32 kHz and average pairs to 16 kHz. This
  **departs from the brief's "no downsampling" rule**; the owner has been told.
- Then verify: rate, noise and clipping (check now runs after Wi-Fi starts),
  saved audio, dictation.
- 32 kHz fix on the board (2026-11-28): 16,071 samples per second. With the
  mic (header now soldered): rest level 1816-1938, background -16 to -17 dB,
  readings 0 to about 2,860 even with the room closed. Far too noisy.
- **D34 jumpered to 3V3 (mic OUT disconnected): every reading 4095, -90 dB,
  three starts. The ADC and firmware are good; the noise comes from the mic,
  its power or its wiring.** Next: reconnect, photo of the wiring, then see
  how the gain knob changes the noise. Candidates: gain too high, poor
  ground or VCC contact, supply noise (try 10-100 uF across mic VCC and GND).
- Photos (`wiring_images/`, git-ignored, HEIC; ffmpeg converts them): single
  breadboard. **Owner's wiring: a jumper under the board runs from the 3V3
  column to a spare column, and the red wire goes from there to mic VCC** (not
  visible in photos). An "unpowered mic" conclusion was withdrawn. Mic header
  solder joints look messy (bad joint or bridge not ruled out).
- `pins::kMicPower = -1` (optional GPIO power, unused).
- Column tests passed: VCC column 4095, GND column 0; owner confirmed columns.
- **Gain knob was the main cause.** Reseated or fully clockwise: -10 dB,
  clipping. **Fully anticlockwise (leave it there): -28 dB, readings about
  1200-2070, no clipping**, three starts. Dips below the rest level (about
  1880) are larger than rises; supply noise suspected, untested.
- Voice test (21:15-21:16, two recordings): streaming works (no audio lost,
  furthest behind 176 ms, lowest heap 55,784) but only "Let's..." recognised.
  Level about -25 dB throughout. **Noise is radio interference: 92-95% downward
  spikes, median gap 14-15 ms, tone at 67 Hz and its harmonics, matching the
  15 ms BLE connection interval; 49-62% of the energy.** Mic sits beside the
  ESP32 antenna.
- Next, one change at a time, compared with the boot check (-28 dB): move the
  mic to the USB end of the breadboard; then 10-100 uF across mic VCC and GND.
  Later options: firmware spike filtering; INMP441 (digital).
- Moved to the USB end: boot check -24 to -25 dB (was -28). **No improvement**,
  so the noise likely arrives through power or ground rather than the antenna.
- Offline trial on the two voice recordings: spikes are short (median 3
  samples, 90% under 10). Removing them (13% of samples interpolated) turned
  "Let's..." / nothing into full sentences, consistent across filter variants.
  Accuracy unknown until the owner says what was spoken. Not in firmware.
- No capacitor available (owner offered an SW-520D tilt switch and an IRF540N
  MOSFET; neither is usable).
- **Spike filter added** (`audio/SpikeFilter`, factor 3, floor 2500, downward
  only, 32 samples delay; `kMicSpikeFactor = 0` disables). The compiled C++ was
  run on this PC (zig, undefined-behaviour checks): matches the tuning mirror;
  clean speech transcript unchanged; noisy recordings went from "Let's..." and
  nothing to full sentences, with unknown accuracy. Firmware builds (static RAM
  61,628). **Not yet uploaded or tested on the board.**
- Residual noise is still about -28 dB. Recommend an INMP441 if dictation stays
  unreliable.
- Board test with the filter (build 21:30, recording 21:36, 16.4 s): **nothing
  recognised or typed.** Filter replaced 11.4% of samples and removed most
  spikes; stream fine (furthest behind 112 ms, nothing lost). The spectrogram
  shows speech only faintly above the remaining noise (flat -26 to -28 dB, with
  a 67 Hz Bluetooth tone). Stop tuning software for this mic unless a
  very close (2-3 cm) speech test works. The owner is considering buying an
  INMP441 (a combo pack with a MAX98357A amplifier, which is not needed).
- **Phase 4 works at close range** (2026-11-28 21:39, owner: "worked!"): 14.1 s
  hold, four phrases, the first three typed while still holding, finished
  0.65 s after release, nothing lost, furthest behind 144 ms. **Lowest heap
  45,196** (watch this before adding TLS). Typed "This is the test of... me
  using this Eboard. I am speaking. Can you hear me?"; the same audio as one
  file gave "This is the test of me using this keyboard. ..." so phrase
  splitting costs accuracy (try `APP_VAD_MIN_SILENCE_MS=900`).
- Not yet confirmed as complete or committed. `APP_SAVE_STREAM_AUDIO` is still
  on in the owner's server window.
- Reading serial output: use `read_serial.py` (reads only waiting bytes; the
  CP210x 6.7.6 driver returned repeated data to timed reads).
- Stall test: `pio device monitor -f time -f log2file` (logs in
  `firmware/logs/`), 5 streams per setup. A as is; B tablet off the hotspot and
  other Bluetooth devices off; C also the PC's USB Wi-Fi and Bluetooth adapters
  moved well apart.
  - **A** (`device-monitor-261128-191511.log`): furthest behind 405, 393, 170,
    2058, 356 ms (median 393, worst 2058); all 4 phrases each time; signal
    -19 dBm; lowest heap 112,744.
  - **B** (same log, streams 6-10): furthest behind 76, 66, 66, 66, 78 ms (no
    stall); tablet confirmed off the hotspot (board was the only client);
    whether other Bluetooth devices were off was not verified; lowest heap
    unchanged at 112,744.
  - C: skipped as unnecessary. Cause not proven: whether the tablet was
    connected in A was not checked, and the first Phase 3 session had no stalls.
  - Plan: phase 4 gets a capture task and about 2 s (64 KB) of audio buffer,
    logging any dropped audio; verify the remaining heap on the board.

### Further phases (requested by the owner 2026-11-29; plan not yet confirmed)
This lifts the brief's "no screen code" rule, which covered phases 0-4. Same
rules apply: one phase at a time, propose wiring first, owner tests.

5. External push button instead of BOOT: D27 to button to GND (BOOT is still
   needed to upload).
6. OLED GME12864-11/12/13 (0.96", 128x64, I2C expected; confirm controller and
   pin order): SDA D32, SCL D13. Show Wi-Fi name, IP address, Bluetooth name,
   connected host's name, status. Host name needs a GATT read from the host
   (central role is disabled now), may be unavailable; watch heap.
7. Digital mic arriving 2026-11-29 (confirm it is an INMP441), replaces the
   MAX4466: SCK D26, WS D25, SD D33, L/R GND, native 16 kHz, spike filter off.
8. Power without USB using the owner's "ES-3x2" module: **not identified** (web
   search found nothing); need photos before any wiring.

Breadboard: only the VIN/D34 side has free holes. Plan: 3V3 jumper to the red
rail, GND to the blue rail; never VIN on the red rail.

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
      (public). On 2026-11-29 the owner had `phase-4` merged into `main`, so
      `main` holds Phases 0-6 and the cloud providers. The `phase-3` and
      `phase-4` branches remain. Start new work on a new branch from `main`.
      Commit, push and merge only when the owner asks. "Not committed" remarks
      in the notes below date from before the 2026-11-29 push.
- [x] Phase 1 tested on the board.
- [x] Phase 2 tested on the board.
- [x] Phase 3 tested on the board.
- [x] Phase 4 tested on the board (close-range speech only).
- [x] Phase 5 tested on the board (2026-11-29, owner: "working"). Button on
      GPIO27, ground shared with the mic's GND column. Holds of 77 s and 44 s:
      8 and 5 phrases typed during the hold, 0 ms audio lost, furthest behind
      112 ms, lowest heap 45,088. Owner (said while dictating): holding the
      button is hard and uncomfortable, and suspected memory had run out (it
      had not: quiet speech was missed, the mic limitation). One release was
      followed 78 ms later by a press, ignored because the stream was still
      finishing; a short release grace period or a press-to-start,
      press-to-stop option would address this (not built, ask first).
- [ ] Phases 6-8.
- Phase 6 (2026-11-29): code written, compiles (static RAM 62,356, flash
  1,291,645), **not wired or tested**. `display/StatusScreen` (U8g2 2.36.18
  text mode, no frame buffer, address 0x3C/0x3D) and `StatusReporter`. NimBLE
  central role re-enabled to read the host's name (GAP 0x2A00, with address
  fallback). Diagram `docs/wiring-oled.png`.
  - Board, 2026-11-29: owner "display working!". Found at 0x3C, start-up takes
    about 1.4 s, host name read ("ISHAAN-PC"). Heap after server check 55,156,
    lowest at idle 51,988 (about 5 KB less than before). Mic boot check -24 dB
    in three starts (-31 dB once without the display; -24 to -33 seen without
    it the day before, so no conclusion).
  - Owner asked for 180 degree rotation: `kDisplayRotate180 = true`, uploaded.
  - **With the display fitted, dictation mostly fails.** Recordings 06:00-06:03
    have a noise floor of -21 to -23 dB against -33 dB at 05:42-05:44 (no
    display), up 9-14 dB in every band with the same frequencies; speech
    detected in 0-1% of frames in most (one 39%). Suspected: the display's
    current on the shared 3V3 column and, especially, its ground in the mic's
    GND column (suggested by Claude).
  - Test: all four display wires disconnected gave -25 dB in three starts
    (with it -24; before fitting it -31). **The display being connected is not
    the main cause.** Next suspects: mic, wires or the 3V3 jumper disturbed
    while fitting; gain knob moved; wire routing.
  - **Owner stopped MAX4466 troubleshooting** (2026-11-29, it is being
    replaced).
  - **Dictation with the display, checked 2026-11-29** (log
    `device-monitor-261129-060927.log`, 21 recordings, 255 s, longest 33.9 s):
    none failed, 0 ms audio lost, furthest behind 112-192 ms, longest send
    48 ms, finished 241-912 ms after release, no typing errors. **Lowest heap
    38,768, smallest largest-free-block 29,684** (without display: about
    45,100 and 40,900). Free before each recording 55,140 falling to 54,016,
    then steady. Level -20 to -25 dB (noisy). 6 of 19 recordings of 2 s or more
    produced no text (cause not checked). One BLE "Host reset reason=19" at
    start-up, recovered. Harmless warning: I2C bus started twice. Not tested:
    server stopped, screen error states. **Phase 6 complete.**
  - TLS later needs a big free block; about 30 KB is likely too small without
    shrinking the audio buffer or moving to an ESP32-S3.
- Phase 8 started by the owner 2026-11-29: battery plus on/off switch. No
  wiring until the power module, battery and switch are identified from photos
  (none received). Intended shape: battery -> charger/protection/5 V output
  module -> switch in the + lead -> VIN, common GND; 500 mA or more; never raw
  battery to 3V3; not powered from battery and USB at once until checked.
  - Owner has a **2xAA holder** (red and black leads). 3 V is too low for VIN
    and unreliable on 3V3: do not connect it alone. Offered: 4xAA (or two such
    holders in series) via switch to VIN; or a 5 V boost module (500 mA+); or a
    USB power bank. Relation to "ES-3x2" unknown.
  - **Deferred by the owner (2026-11-29):** stay on USB for now (4xAA too
    bulky); they will order a LiPo later. Resume phase 8 when parts arrive.
- **Cloud speech-to-text (2026-11-29).** The owner dropped the idea of the
  board calling an API directly: the board talks only to our server, no API
  key in firmware, and later LLM processing of the raw text happens on the
  server before text reaches the board (not built). Built: providers `sarvam`
  (REST, saaras:v4, en-IN) and `elevenlabs` (batch, scribe_v3) beside
  `whisper_local`; shared phrase splitting (`stt/segmented.py`, `stt/cloud.py`);
  `python -m app --provider NAME`; `tools/compare_providers.py`. 70 tests pass
  against a fake service; local Whisper re-tested end to end. Not committed.
- **Sarvam works for real** (2026-11-29, owner added the key). On the phone-mic
  clips `input.m4a` and `input2.m4a`, streamed at real speed, phrases of
  `input2` arrived at 6.5, 13.8, 16.1, 20.5 s with Sarvam against 7.4, 14.7,
  17.1, 21.5 s with local Whisper (one run each). Wording differs slightly
  ("I am" vs "I'm", "3rd" vs "third"); the owner has not said which is right.
  ElevenLabs: no key, never called.
  - From the board (owner, 2026-11-29): "already working better" with Sarvam
    even on the MAX4466. After the suggestion of `APP_VAD_MIN_SILENCE_MS=900`
    they reported "works". Not yet saved in `.env`. Offered, not built: Sarvam
    `keyterms` for words such as mic, ESP32, Kehkey.
- Wiring diagrams: `docs/wiring-current.png` (everything as wired, keep it up to
  date when wiring changes), plus the mic and display diagrams. The earlier
  button diagram was removed because it showed a ground rail that was not used.
- Bluetooth headset as the mic (asked 2026-11-29): not practical here. It
  needs Bluetooth Classic HFP, which NimBLE lacks; Bluedroid costs much more
  RAM; the ESP32-S3 has no Classic Bluetooth.
- Phase 7 waits for the mic (confirm the model). Ground plan then: black wire
  from ESP GND to the blue rail, and mic GND, L/R, button and display ground
  from the rail; 3V3 jumper column for display VCC and mic VDD.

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
