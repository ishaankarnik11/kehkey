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

Current phase: **phase 7 on hold (replacement digital mic), using the old mic**. Phases 5 (external
button) and 6 (display) are complete. Phase 8 (battery) is deferred. Cloud speech-to-text is working with Sarvam (all 2026-11-29; see the
Phase notes below). **Phase 4 is closed** by the owner (2026-11-29, "there is nothing to do
in phase 4"), with the limitation that the MAX4466 needs very close speech.
**Phase 10 (dictation mode) confirmed on the board**; the menu, saved devices, service choice, dictation and cost display were committed on branch `stt-choice` and merged into `main` on 2026-11-29. Now: Phase 11, the LLM refiner for dictation (branch `refiner`, not committed). **Phase 3 is complete**: confirmed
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

### Requested 2026-11-29: menu first, then more modes
- Need: a menu system with more inputs; a Bluetooth pairing mode; a way to
  choose a host other than the last one; more than one listening mode.
- Owner has spare buttons, a potentiometer (no clicks) and an IR sensor with
  remote. **Owner chose BOOT plus the fitted talk button**, no new wiring
  (two external buttons, D14 and D33, remain an option later; INMP441 `SD`
  would then move from D33 to D35).
- **Menu step A** (branch `menu`, made on top of the uncommitted
  `display-cost` work; **not committed, not tested on the board**): BOOT short
  press opens/selects, hold 0.8 s goes back, talk button moves while open;
  15 s timeout; items Info, Bluetooth (placeholder), Exit. `menu/Menu` and
  `input/PressGesture` are plain C++ and passed tests run on this PC (zig).
  Firmware builds (static RAM 62,540; flash about 1.30 MB). Watch on the board
  for the menu opening by itself when a serial monitor opens or closes (BOOT
  shares GPIO0 with the USB auto-reset circuit).
- The owner reached the Bluetooth placeholder on the board (2026-11-29), so
  the menu opens and moves there; the full step A checks were not reported.
- **Menu step B** (same branch, **compiles, not tested on the board**): three
  saved devices (owner's choice). `ble/HostList` (plain C++, tested on this PC)
  and `ble/HostManager`. **Each slot has its own Bluetooth address** (slot 1
  the built-in one until forgotten), so only the chosen host connects; others
  are refused and their bonds deleted. Pairing only from the menu (2 min), or
  by itself when nothing is saved. An earlier bond takes slot 1 when that host
  first reconnects. Build flags: 4 bonds, 16 CCCDs (confirmed in the binary).
  Static RAM about 63,300. Verify on the board: upgrade keeps the PC; pairing a
  second host at a random address (Windows, Android, iPhone); switching back
  and forth; reconnecting phones that use private addresses; forget; restart;
  heap.
- Step B board test (2026-11-29, owner): after switching from the tablet back
  to the computer, the computer kept connecting and disconnecting. **Cause found
  in the code and library:** for a reconnecting host the library reports
  encryption before `onConnect`, and `onConnect` cleared that, so the host was
  never accepted. Also, advertising could be restarted while a link was being
  set up. Both fixed (compiles, **not yet on the board**). **Unexplained:** with
  no connection, advertising was restarted every second (the library said it
  was not running); logging added, plus `CONFIG_NIMBLE_CPP_LOG_LEVEL=2`
  (temporary, remove after). `read_serial.py --no-reset` output had garbled and
  repeated blocks in this session; prefer `pio device monitor`.
- Board log of that fix (build 07:55:51, `device-monitor-261129-075832.log`):
  no more once-a-second restarts; only the tablet saved (slot 2), the PC no
  longer saved (cause not known). Owner saw two "Kehkey" entries in Windows
  "Add a device": the board was discoverable on a saved slot's address too.
  Now discoverable only in pairing mode (compiles, **not on the board**; verify
  saved hosts still reconnect).
- **Open fault** (log `device-monitor-261129-080331.log`): PC pairs into slot 3
  and types; after switching to the tablet and back, the PC connects and drops
  (reason 0x213) about every 3 s, before encryption. The tablet reconnects (one
  failed attempt first). Suspected, unproven: the board refuses the PC's key
  request (NimBLE sends no event when it does) because of state held in memory,
  or the stored key is gone. Next test: choose the PC, press EN, watch.
  - Result: after EN the PC was **missing from the saved list** (not forgotten
    from the menu), so its stored key was gone and the slot was pruned. In the
    library, running out of room for any pairing record (including "address
    records") silently deletes the oldest pairing; it also seems to skip writing
    updated records to flash. Neither is proven to be the cause.
  - Change (builds, **not on the board**): bond capacity 8; logs "store" lines
    (stored addresses and record counts on every change, whether a key exists
    for each new link, and storage-full events). Next: remove Kehkey on the PC,
    pair, switch to the tablet and back, read the log.
  - **Root cause found** (log `device-monitor-261129-081515.log` and library):
    after each new pairing, "no room for a record of type 8" (CSFC), then only
    that device's key remained. `MYNEWT_VAL_BLE_STORE_MAX_CSFCS` defaults to
    `CONFIG_BT_NIMBLE_MAX_CONNECTIONS` (ours: 1), and overflow unpairs another
    device. Fixed with `-DMYNEWT_VAL_BLE_STORE_MAX_CSFCS=8` (confirmed in the
    binary). When adding NimBLE limits, check every store capacity against the
    number of saved devices.
  - **Switching confirmed on the board** (owner, 2026-11-29, "switching devices
    is working now"; build 08:21:16, log `device-monitor-261129-082413.log`):
    PC and tablet both keep their keys; 5 switches, each encrypted again in
    about 1-2 s; no storage warnings. **Lowest heap 33,384** (was about 45,000
    before the screen and saved devices; matters for TLS later). Not yet
    reported: devices still listed after EN, a third device, pairing mode
    timeout. Still to remove before commit or soon after: the temporary
    `CONFIG_NIMBLE_CPP_LOG_LEVEL` flag (the "store" log lines may stay).
- **Distant phase:** a separate dictation mode with "push and release" capture
  (understood as press to start, press again to stop; to be confirmed),
  possibly using Sarvam Dictate (`/v2/dictate`, cleaned text plus vocabulary;
  ₹0.50 per minute, silence included; never tried).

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
      (public). On 2026-11-29 the owner had `phase-4`, and later `stt-choice`,
      merged into `main`, so `main` holds Phases 0-6, the cloud providers, the
      cost display, menu, saved devices, Phases 9-10 and the unused INMP441
      code. Branches `phase-3`, `phase-4` and `stt-choice` are on GitHub too.
      Start new work on a new branch from `main`.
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
- Service and cost on the screen (branch `display-cost`, 2026-11-29, **not
  committed, not tested on the board**): server sends `service`, `currency` and
  `usage` messages (API.md); `CostMeter` totals them since the board started;
  the screen alternates two pages every 5 s (the owner first said 2 s, then
  asked for 5 s). 76 server tests pass; firmware
  builds (static RAM 62,484). The owner's server must be restarted to use it.
- Wiring diagrams: `docs/wiring-current.png` (everything as wired, keep it up to
  date when wiring changes), plus the mic and display diagrams. The earlier
  button diagram was removed because it showed a ground rail that was not used.
- Bluetooth headset as the mic (asked 2026-11-29): not practical here. It
  needs Bluetooth Classic HFP, which NimBLE lacks; Bluedroid costs much more
  RAM; the ESP32-S3 has no Classic Bluetooth.
- **Mic arrived 2026-11-29**; owner reported "wired" (module name not
  confirmed). Pins: SCK D26, WS D25, **SD D35**, L/R GND, VDD 3V3 (D33 free).
  `docs/wiring-current.png` now shows this.
- **Phase 7 code** (`audio/I2sMic`, 32-bit stereo I2S at 16 kHz, picks the
  slot with signal, `kMicGain` 8): builds (static RAM 63,580), **not yet on the
  board**. `AnalogMic` and `SpikeFilter` are unused but kept. Check on the
  board: slot levels, background, 16,000 samples per second, speech level and
  clipping, dictation at a normal distance, lowest heap.
- First board check (log `device-monitor-261129-094000.log`, build 09:36:07):
  I2S runs (16,007 samples per second) but **both slots 100% zeros**: nothing
  arrives on SD. Cause not yet known (wiring, soldering, power or code).
  Lowest heap 47,764 before any recording or pairing.
- After the owner redid the wiring (WS had been on D34): slot 0 has data, slot
  1 zero, 16,007 samples per second, but the saved audio
  (`server/testdata/streams/`, 09:46-09:47) is **flat noise at -30 dB with
  downward spikes and no visible speech** (about 40 dB louder than an INMP441
  should be); nothing transcribed. Next: tap/blow/close-speech test and photos
  of the mic to confirm the model (an SPH0645, for one, needs different I2S
  timing).
  - Tap and close-speech test: no response in any frequency band. Owner says
    the mic header is soldered. With the SD wire removed from D35: all zeros,
    so the noise arrives through that wire. Next: mic GND (and L/R) straight to
    the ESP32 GND column, VDD to the 3V3 column, SD reconnected; compare the
    background (a working mic here should be below about -50 dB).
  - Mic GND and L/R moved straight to the ESP32 GND column (log
    `device-monitor-261129-100719.log`): background -75 dB, but the saved audio
    is exactly 0 between positive spikes (89% zeros away from spikes), so no
    sound is arriving; the earlier "reacts to sound" was wrong. Added temporary
    raw per-slot logging (`I2sMic::reportRaw`); remove it once the mic works.
  - Raw logging (log `device-monitor-261129-101152.log`): slot 0 mostly tiny
    values (words such as 0x00000200, 0xFFFFFE00; a working mic should show
    hundreds), spikes up to about 150,000 (24-bit units) mostly while
    recording; slot 1 zero, sometimes with its last bit set (possible one-bit
    misalignment, unproven). Suspects: mic or its power, then I2S settings.
    Still needed: photos (model, joints, sound port), voltage at the mic, or a
    second mic. `AnalogMic` (MAX4466 on D34) remains a fallback.
  - Owner showed the shop listing: round INMP441 module (RoboCraze). `I2sMic`
    settings checked against datasheet DS-INMP441-00 rev 1.1 (CERN copy): I2S
    24-bit, 64 clocks per frame, SCK 1.024 MHz (0.5-3.2), L/R low = left, 3V3,
    wake-up zeros 2^18 clocks: **all match**. Bottom-port mic (sound hole on the
    side away from the metal can). A working one has about -87 dBFS noise; ours
    mostly reads far below that.
  - After the owner redid all wiring again: same mic data, and **the display is
    no longer found** (it was in every earlier log that day, so the wiring
    changed: check its power, ground, D32, D13). Built, not uploaded: a
    temporary start-up `I2sMic::selfTest` (I2S and MSB formats, data line held
    up and down; a mic driving the line gives the same data both ways), with
    **SD moved to D33** (it has pull resistors; D35 does not). Update the wiring
    pictures once settled.
  - Mic and its wiring removed by the owner; display still blank (10:49).
    Self test with nothing on D33 followed the pull resistor, as it should.
    Added StatusScreen::diagnose (line pull-ups, swapped wires); built.
  - Self test with the mic reconnected (log `device-monitor-261129-105456.log`,
    SD on D33): the mic drives slot 0 and releases slot 1, so wiring is good.
    The ESP32 driver's `STAND_I2S` mode read **one bit late** (bit 8 always 0,
    values doubled); now `STAND_MSB`. Even so, the start-up data decays smoothly
    with almost no noise, far below a healthy mic: **faulty mic likely, not
    proven**. Self test removed.
  - The screen was not found at power-on (only after a later reset): it is now
    probed for 1.5 s and retried every 5 s. Both changes **not yet on the
    board**.
  - With `STAND_MSB` on the board (build 10:57:07, log
    `device-monitor-261129-110229.log`): bit 8 now toggles, but **still no
    speech** (18.8 s recording, spikes and stretches of digital silence).
    Recommendation to the owner: replace the INMP441; the MAX4466 is the
    fallback. In the same recording the network stalled (longest send 6.3 s,
    8.5 s of audio lost). Open: the owner saw the screen stay on STARTING after
    replugging; after a reset by the monitor the board ran normally.
  - **Board does not start when plugged into the PC** (2026-11-29 11:06): screen
    off, no Bluetooth, no ping; opening COM3 (even `read_serial.py --no-reset`)
    restarted it and it ran normally. Cause not known. Suspect: DTR/RTS handling
    on the PC (CP210x driver "with Serial Enumeration") or a power-on problem.
    Next: press EN after plugging in; power it from a charger.
  - On the PC: no screen on plug-in or after EN. **On a charger it starts**, so
    power is fine. The COM3 driver (silabser 6.7.6) has the `serenum` upper
    filter (Serial Enumeration package), the likely culprit, unconfirmed. Asked
    the owner to turn the serial enumerator off in Device Manager, or install
    the driver without Serial Enumeration, and retest.
  - **Likely cause (owner, 2026-11-29 about 11:30): the INMP441 was sprayed
    with contact cleaner** after soldering, both before first use and today.
    The datasheet forbids water in the port and blow-off cleaning. After today's
    resoldering and spray: both slots all zeros. Expect to need a new mic; keep
    the sound hole covered while soldering and never spray it. With the new one,
    re-check the I2S format (`STAND_MSB` was chosen from this possibly damaged
    mic), then remove `I2sMic::reportRaw` and the temporary NimBLE log flag.
- **Back on the MAX4466 for now** (owner, 2026-11-29): `MIC_IS_DIGITAL 0` in
  `app_config.h` (1 selects `I2sMic` when a new INMP441 arrives). OUT D34; gain
  knob fully anticlockwise (owner). `docs/wiring-current.png` updated. Builds
  (static RAM 64,692), **not yet on the board**; also carries the screen
  start-up retry. Expect close speech (2-3 cm) only.
  - First board test back on the MAX4466 (log `device-monitor-261129-151820.log`):
    rest 1822, **background -15 dB** (was -24 to -28), speech clips, no text
    (server detected no speech). Offline, local Whisper still hears words, so
    voice is present under strong low-frequency noise (67 Hz, the BLE interval)
    and broadband noise; high-pass filtering alone did not make the detector
    fire. Asked the owner to try the gain knob at the other end and compare the
    start-up check.
  - **Working again on the MAX4466** (owner, 2026-11-29 15:59, "working"; log
    `device-monitor-261129-155545.log`): a broken or misplaced OUT jumper was
    found (D34 to 3V3 test: 185 before, 4094 with a new wire). Rest 1872,
    background -28 dB; 5 and 3 phrases typed over 27.7 s and 20.2 s, nothing
    lost, lowest heap 36,148, screen found. Owner dictated that it is **not
    usable: they have to shout**. Check the start-up "rest level" (about 1900)
    first when the mic misbehaves. Replacement INMP441 still needed.
  - 2026-11-29 about 16:00: owner wants to try the INMP441 again, MAX4466 left
    connected on D34. Set `MIC_IS_DIGITAL 1` and built (SCK D26, WS D25, SD
    D33). Set it back to 0 to return to the old mic.
  - INMP441 retry on the board (log `device-monitor-261129-162143.log`): the
    start-up settling appears, then **raw values only -3 to 1** (a working mic
    shows hundreds), background -90 dB. Still dead.
  - Owner asked to check the internet. Published examples use 32-bit,
    ONLY_LEFT, STAND_I2S, sample >> 8 (randomnerdtutorials, on an S3); forum
    reports of silence are mostly unresolved, soldering the usual suspect. Added
    a temporary standalone test: `pio run -e mictest -t upload`
    (`firmware/tools/mictest`), four settings in turn, no radio or screen.
    Remove it and the `mictest` env once the mic question is settled.
  - **Standalone test result** (log `device-monitor-261129-162747.log`): "left"
    reads zeros; "right" reads the mic's slot (ESP32 driver naming), where the
    values are an **exactly repeating pattern within -6..2**, identical between
    passes, unchanged by speech, in both formats. **The INMP441 is dead**; code
    and ESP32 model ruled out as far as this test can. Use `mictest` on the
    replacement first: expect a "noise" figure of tens or more, rising with
    speech. Back to `MIC_IS_DIGITAL 0` (built, awaiting upload).
- Phase 7 plan. Ground plan: black wire
  from ESP GND to the blue rail, and mic GND, L/R, button and display ground
  from the rail; 3V3 jumper column for display VCC and mic VDD.

### Phase 9: speech-to-text service chosen on the board (2026-11-29)
Branch `stt-choice` (made from `menu` with everything still uncommitted).
**Built, not on the board.** Requested: pick Sarvam or local Whisper in the
board's settings; API keys stay on the server.
- Server: `stt/choices.py`; `APP_STT_CHOICES` (default
  `sarvam,whisper_local`); `/info` lists `stt.choices`; both transcribe
  endpoints take `?provider=<id>`; `unknown_provider` if not offered; `ready`
  names the provider. All offered services load at start. 78 tests pass; checked
  end to end on this PC (default Sarvam, asked for local Whisper; Sarvam not
  called).
- Board: menu item Service; `stt/ServiceList` (plain C++, tested on this PC),
  `stt/ServiceStore` (flash). The list is refreshed when the menu opens (blocks
  up to about 10 s if the server is silent). A chosen service is never silently
  replaced: a server that ignores or lacks it gives `service missing`.
  Static RAM 64,908; `MIC_IS_DIGITAL 0`.
- The owner's server must be restarted for this.

### Next phase: LLM refiner layer (brainstorm only, 2026-11-29; no code yet)
Owner wants raw transcripts cleaned into what was meant (spoken email
addresses, numbered lists with Enter, "comma" as ",", and similar). Local
Ollama first, an API later.
- This PC: Ollama 0.40.19, `qwen3:8b` and `qwen3:14b`, both fully on the GPU.
  One quick run, draft prompt: typical 0.25 s / 0.40 s per sentence (first load
  6.6 / 9.6 s). Both fine on spoken punctuation, a literal "comma", and a
  self-correction; neither numbered a list; run-together email failed in both;
  **`qwen3:14b` obeyed "write a poem"** (guards are required).
- Proposed, awaiting the owner: server-side refiner interface (rules + LLM +
  checks, fall back to the unrefined text), refine the whole recording on
  release as a mode next to live typing, Shift+Enter for new lines, a private
  git-ignored dictionary, and an example set to measure before choosing.

- Owner proposed several focused prompts in LangGraph; searched 2026-11-29.
  LangGraph docs: chaining and routing can help, at the cost of extra calls;
  the framework itself claims no accuracy gain. Found S1-mini (Superwhisper,
  0.6B, from Qwen3-0.6B, 462 MB GGUF, runs in Ollama, English, custom licence)
  made for dictation cleanup: a candidate, untested. Suggested a three-way
  comparison on the owner's examples (one better prompt, a LangGraph graph with
  a code router, S1-mini); awaiting approval and examples.

### Phase 10: dictation mode (2026-11-29, same branch `stt-choice`)
Owner: press, release, speak, press; one block of text; the LLM will work only
in this mode and gets the full text; levels later. **Built, not on the board.**
- Board: menu Mode (Hold to talk / Dictation, `modes/ModeStore` keeps it); in
  dictation the second press stops; limit 3 minutes; screen "press: stop m:ss".
  A server without dictation gives "restart server". Static RAM 64,908.
- Server: stream `?mode=dictation` holds all phrases and sends the whole text at
  the end, in pieces of about 500 characters (`APP_DICTATION_PIECE_CHARS`);
  text so far is sent before an error. **The refiner plugs into `send_held` in
  `api/v1.py`.** 86 tests pass; end to end on this PC with local Whisper (one
  block 0.9 s after stop).
- Known: typing is about 37 characters a second; a lost connection loses the
  dictation. Phase 9 (service choice) is also still untested on the board.

- **Confirmed on the board** (owner, 2026-11-29, "both modes are working as
  expected"; log `device-monitor-261129-170014.log`, MAX4466): 3 dictations of
  about 24 s each typed as one block (295, 233, 268 characters in 6.4-8.0 s of
  typing), within about a second of stopping; hold to talk typed 3 phrases; no
  failures, 0 ms audio lost, lowest heap 35,764. Phase 9 in the same log:
  service remembered across a restart, switched Whisper to Sarvam in the menu,
  used by dictation (the owner did not comment on it separately). Not reported:
  3-minute limit, `service missing`, `restart server`.

### Commit of 2026-11-29 (branch `stt-choice`)
One commit with everything after Phase 6: cost display, menu, saved devices,
INMP441 support (unused, `MIC_IS_DIGITAL 0`), `mictest`, service choice and
dictation. The "temporary" `CONFIG_NIMBLE_CPP_LOG_LEVEL=2` flag was removed: it
had **no effect**, since with these headers the library's log level already
follows `CORE_DEBUG_LEVEL` (2), so its errors and warnings were never hidden.
Branches `display-cost` and `menu` hold no commits of their own. Still
temporary: `I2sMic::reportRaw` (digital build only). "Not committed" remarks
above are history.

### Phase 11: LLM refiner (2026-11-29, branch `refiner`, not committed)
Owner chose LangGraph ("use LangGraph"), then asked for S1-mini as a model
option, asked whether prompts were being refined or mistakes just patched in
code, and offered phone recordings. **Server only; not tried from the board.**
- Owner's rule to follow (agreed): prompt first when the model misunderstands
  the job; code only for things with one right answer, or for safety. Tune on
  `tests/refine_examples.json`, judge on examples not used for tuning.
- `server/app/refine/`: rules (dictionary, email and web addresses, um/uh),
  two graphs, checks (no added words, numbers must have been said, currency and
  addresses and "not" kept), fallback to the rules. Off by default
  (`APP_REFINE_LEVEL`); `--refine light --refine-model S1-mini`.
- qwen path: code gates two prompted steps (corrections, punctuation).
- "S1-mini" by "Superwhisper" (licence needs that exact name): added with
  `tools/setup_s1_mini.py`. Its system prompt is fixed. Must be sent "raw" to
  Ollama 0.40.19 (its template path returns nothing usable). It wrote "quarter
  past nine" as 9:00 (now refused) and euro and pound signs, which the keyboard
  clean-up deleted (now written EUR, GBP, Rs).
- Scores (`tools/refine_eval.py`; all examples written by Claude, typed text):
  first set of 34: qwen3:8b 31 -> 34 after one prompt revision, qwen3:14b
  29 -> 33, S1-mini 30. `refine_holdout.json` (25): qwen3:8b 21 -> 22,
  qwen3:14b 17 -> 23, S1-mini 22. The holdout failures had been seen once
  before the revision, so it is not fully blind.
- 3 minute dictation: S1-mini 3.3 s; qwen3:8b about 12 s and 14b 20 s, over
  the 10 s limit, so only the rules apply.
- End to end with a synthetic voice and local Whisper: S1-mini fully correct;
  qwen3:8b missed a "Monday, no sorry, Tuesday" that it had caught when only
  the email part of the text differed. Idea, not built: give qwen a sentence or
  two at a time (steadier, and fits the time limit).
- `langgraph==1.2.24` added (online tracing forced off). Run
  `uv pip sync` after pulling.
- Owner's 12 phone recordings (`server/testdata/voice/`, git-ignored; not
  exactly the script) sent once to Sarvam with permission. **Ask before sending
  recordings to a cloud service.** Dictations are recorded to
  `testdata/refine.jsonl` when `APP_REFINE_RECORD=true`.
- **Tried from the board** (owner, 2026-11-29, S1-mini + Sarvam): "output is good
  enough with s1 mini", but expected bullet points. Seen: S1-mini silently
  drops words ("no more"; once a misheard "GSD"). A stricter deletion check was
  offered, not built.
- **Lists (built; 179 tests, firmware compiles; not on the board):** S1-mini
  `[Structure: lists]`, only when the board sends `newlines=1` (dictation).
  Board types Shift+Enter (`kTypeNewLines`, `kNewLineWithShift`). Only clearly
  enumerated items become lists; Google Docs shows plain lines.
- **GPU speech engines tried** (`engines/`, git-ignored, checksums matched):
  RX 9060 XT 16 GB through Vulkan. parakeet.cpp v0.6.1 + tdt-0.6b-v3 q8_0;
  whisper.cpp 1.8.4 (lemonade-sdk build) + large-v3. Not yet providers in the
  server. On the 12 recordings, split at pauses, wait after stop typical/worst:
  large-v3 GPU under 0.1/0.44 s (0.36 s a phrase); Parakeet 0.00/0.02 s
  (0.06 s a phrase); small.en CPU 0.54/1.08 s; large-v3-turbo CPU 5.1/12.2 s;
  Sarvam under 0.1/0.38 s. By eye, large-v3 and Sarvam were best (name,
  "Notepad"); Parakeet wrote "rahoul" and "key notepad".
- GPU memory: Ollama keeps a model 30 minutes. `qwen3:14b` (9 GB) left loaded by
  tests filled the card; unload with `ollama stop`. Do not load it again unless
  asked. S1-mini alone: 2.5 GB in use.
- **Whisper GPU service** (owner asked for it; `stt/whisper_gpu.py`,
  `tools/setup_whisper_gpu.py`, 187 tests): in `APP_STT_CHOICES` by default,
  server starts and stops `whisper-server` (port 8178), tied to it by a Windows
  job (`stt/childprocess.py`; a forced kill had left it running). Real server on
  this PC, 12 recordings + S1-mini: typed 0.14 s after stop (worst 0.32 s);
  6.5 of 16 GB graphics memory with both; both ways of stopping leave nothing
  running. **Not yet chosen on the board.** Not offered on the MacBook.
- Parakeet files in `engines/parakeet` are unused (about 1 GB; ask before
  deleting).
- Owner, 2026-11-29: "s1-mini is giving good output", asked about qwen3:8b.
  Both run on 21 real board dictations (13 differed): S1-mini better on
  punctuation, corrections and lists (typical 0.27 s) but dropped words twice
  ("no more", "Ben?") and split one sentence wrongly. qwen3:8b changed little,
  dropped nothing, has no lists, 0.9-1.4 s when a step runs, about 5.6 GB more
  graphics memory. Advised staying with S1-mini; stricter deletion check offered.
- **`smart` level** (owner's design, 2026-11-29: classify kind and subject,
  format and lightly reword by kind, fix non-native grammar, a review step that
  sends mistakes back to "a different model", formatter as its own node).
  `refine/smart*.py`: classify -> rewrite -> code check -> review -> layout;
  two attempts, then the light result; layout must keep every word.
  240 tests. **Not tried from the board.**
  - qwen3:8b as reviewer wrongly rejected good rewrites; fixed by making it
    quote the words and confirming them in code. "Thinking" takes 6-21 s.
  - Same-model second attempts rarely fix a kept "actually sorry". Different
    review and retry models are settings; **which model is not decided** (14b
    does not fit beside Whisper GPU).
  - 12 sample texts (`tests/refine_smart_texts.json`, tuned on them) all used;
    21 real dictations: 17 smart, 3 fell back; typical 3.0 s, slowest 7.7 s.
    3 minutes: hits the 20 s limit, typed rewritten without layout.
  - Seen faults: "instead of waiting. Till tomorrow, please send" became "send
    the message by tomorrow"; added "This is" before a name.
  - About 12 of 16 GB graphics memory with Whisper GPU and S1-mini. The server
    now unloads its Ollama models when it stops.
- **Second model (owner's choice):** a refused rewrite now goes to one S1-mini
  pass, then the formatter; no second qwen attempt, retry setting removed. If the
  formatter is refused on that path, S1-mini does its own lists. S1-mini does not
  correct grammar. Same 21 dictations: 16 rewrite, 4 second pass; typical 2.3 s,
  slowest 5.7 s.
- **Cleanup chosen on the board** (owner asked): menu Cleanup (Off, Light,
  Smart), saved in flash, sent as `?refine=`; screen `dictate: smart`.
  `refine/choices.py`, `APP_REFINE_CHOICES`; models load when a dictation starts.
  `APP_REFINE_MODEL` now defaults to `S1-mini`. 245 tests, board menu tests pass
  on this PC, firmware builds; real server checked with a synthetic voice.
  **Not uploaded or tried on the board.**
- **Step log** (owner asked: to know the right nodes run, time per node, and to
  improve them): `refine/trace.py`, `testdata/graph.jsonl`,
  `tools/graph_report.py` (also checks routes). Texts kept only with
  `APP_REFINE_RECORD=true`. 263 tests.
  - First replay, 30 of the owner's dictations, smart, models loaded: typical
    3.8 s, slowest 7.9 s; node typical: classify 0.47, rewrite 1.39, review
    0.43, layout 1.47, S1-mini 0.31 s. No wrong routes.
  - To improve (offered, not done): classifier says "list" too often (layout ran
    16 times: 6 changed nothing, 4 refused, mostly notes); 4 of 5 review
    refusals were "nonsense", the unverifiable claim.
- **Owner, 2026-11-29 20:14: "output is not good, meaning is getting
  changed"** (smart, Whisper GPU, MAX4466). Found; nothing changed yet:
  - Speech-to-text first. The saved board audio transcribed **whole** by
    large-v3 was far better than the phrase-by-phrase text typed, on all 5
    checked (words lost or invented at the splits; "6 to 7 kilos" became "67").
  - Sound: since 16:44 background about -11 dB and 1.5-11% of samples clipped,
    against -31 dB and none at 15:56 (so also while the owner judged output good
    at 18:10-18:16). Gain knob or wiring to check.
  - Graph audit, 36 dictations replayed: formatter produced nothing in 11 of 17
    runs (4 refused for adding "the", 7 unchanged, 3 of those real lists);
    4 of 5 "nonsense" refusals were about words already in the dictation;
    reviewer confirmed no additions though rewrites invented some; classifier
    calls greeting-led mails "note" and says "list" wrongly; rewrite keeps
    "actually sorry" and over-rewrites garbled text.
- **Built after the owner said yes (276 tests; not yet tried from the board;
  server only):** (1) dictation transcribed in stretches up to 28 s
  (`APP_DICTATION_STRETCH_MS`, cut at the clearest pause); (2) layout takes only
  line breaks and marks from the formatter (`apply_layout`); (3) reviewer claims
  about dictated or corrected-away words ignored; (4) classifier and formatter
  prompt examples (rewrite prompt not changed).
  - 16 board recordings (11.4 min), large-v3 GPU: 109 pieces became 33; text
    clearly better on those compared by eye (not against what was said); last
    stretch 0.8 s typical, 1.13 s slowest. Long stretches sometimes lose
    capitals and punctuation mid-way (cleanup restores them).
  - Same 36 dictations: rewrite used 26 -> 31, second pass 9 -> 4, reviewer
    refusals 6 -> 2, formatter useful 6 of 17 -> 14 of 18, thrown away 4 -> 0;
    time typical 3.5 s both, slowest 7.9 -> 9.4 s.
- **Board test after the restart** (owner, 20:46-20:55, smart, Whisper GPU,
  4 dictations of 36-130 s): long stretches work and text was much better.
  2.9-10.4 s. Mic still -12 dB, 3-6% clipped. Failures, none fixed yet:
  rewrite kept "no sorry" again, and the S1-mini second pass then removed the
  reason given with it; both passes falsely refused a short note ("gms" to
  "grams", "2" to "two"), so nothing was cleaned; rewrite turned "NVMe" into
  "NV, Me" and added words; reviewer replied with its own prompt example; a
  spoken address was typed misspelt though spelled out; S1-mini runs first even
  when unused (0.5-1.9 s).
- **New INMP441 works (2026-12-05, owner: "working!!!!")**, log
  `device-monitor-261205-050352.log`: a dictation of 36 s typed with no shouting,
  level -20 dB average, no clipping, 0 ms lost, lowest heap 27,380. The first
  mictest showed zeros everywhere because **GPIO33 gave no input even with 3V3
  on it**; the data line is now **D34** (`kMicSd = 34`, input only). `MIC_IS_DIGITAL 1`.
  Board moved to a new home router (name and address kept out of the repo; a
  typo in the server address in `secrets.h` was fixed). `reportRaw` still to remove; update the wiring picture.
  Mic gain no longer an issue.
- Open: those.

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
