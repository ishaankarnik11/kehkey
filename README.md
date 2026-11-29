# Kehkey

Proof of concept: an ESP32 Bluetooth push-to-talk voice keyboard. Hold a
button, speak, and the text is typed into whatever field is focused on the
paired device. Speech-to-text runs on your own computer with Whisper.

```
ESP32 --Wi-Fi--> server on your computer --> Whisper
ESP32 <--text--- server
ESP32 --BLE keyboard--> paired device
```

- `server/`: Python, FastAPI, faster-whisper. API contract: [server/API.md](server/API.md)
- `firmware/`: PlatformIO, Arduino framework, NimBLE
- [CLAUDE.md](CLAUDE.md): project brief, machine notes and progress

## Which computer am I on?

From the project folder, on Windows or macOS:

```
uv run --no-project server/app/machine.py
```

The server prints the same block when it starts. To choose the name yourself,
set `APP_MACHINE_NAME` in `server/.env`.

Each computer keeps its own `server/.env`, `server/.venv` and
`firmware/include/secrets.h` (none are in git). From phase 2 the board needs
the current computer's IP and token in `secrets.h`, so re-flash after
switching.

## Setup: Windows (PowerShell)

Install once, then open a new terminal:

```powershell
winget install --id astral-sh.uv -e
winget install --id Gyan.FFmpeg.Essentials -e
uv tool install --python 3.11 --with pip platformio
```

Server:

```powershell
cd C:\kehkey\server
uv venv --seed --python 3.11 .venv
uv pip sync --python .venv\Scripts\python.exe requirements.txt
.venv\Scripts\python.exe -m app init
.venv\Scripts\python.exe -m app
```

The first start downloads the Whisper model (about 500 MB for `small.en`).

## Setup: macOS (zsh)

Not yet tested on a Mac. Assumes Homebrew and the project in `~/kehkey`.

```sh
brew install uv ffmpeg
uv tool install --python 3.11 --with pip platformio
cd ~/kehkey/server
uv venv --seed --python 3.11 .venv
uv pip sync --python .venv/bin/python requirements.txt
.venv/bin/python -m app init
.venv/bin/python -m app
```

## Test the server

Windows commands; on macOS use `.venv/bin/python` and `/`.

```powershell
cd C:\kehkey\server
.venv\Scripts\python.exe tools\make_test_audio.py
.venv\Scripts\python.exe -m pytest -q
```

With the server running in another terminal:

```powershell
cd C:\kehkey\server
.venv\Scripts\python.exe tools\test_client.py info
.venv\Scripts\python.exe tools\test_client.py file testdata\single.mp3
.venv\Scripts\python.exe tools\test_client.py stream testdata\phrases.wav
```

### With your own recording

Save a 3-5 second clip as `firmware\input.m4a`, then:

```powershell
cd C:\kehkey\firmware
mkdir -Force data
ffmpeg -y -i input.m4a -ar 16000 -ac 1 -c:a libmp3lame -b:a 32k data/sample.mp3
ffmpeg -y -i input.m4a -ar 16000 -ac 1 -c:a pcm_s16le data/sample.wav
cd C:\kehkey\server
.venv\Scripts\python.exe tools\test_client.py file ..\firmware\data\sample.mp3
.venv\Scripts\python.exe tools\test_client.py stream ..\firmware\data\sample.wav
```

## Wiring

![Current wiring: microphone, display and button](docs/wiring-current.png)

| Part pin | ESP32 |
| --- | --- |
| Mic (MAX4466) OUT | GPIO34 |
| Mic VCC | 3V3 |
| Mic GND | GND |
| OLED SDA | GPIO32 |
| OLED SCL | GPIO13 |
| OLED VCC | 3V3 |
| OLED GND | GND |
| Button, one leg | GPIO27 |
| Button, diagonal leg | GND |

On a single breadboard the board leaves free holes on one side only. There,
3V3 reaches a spare column through a jumper under the board, and the mic's GND
column is the shared ground. Pins are defined in
`firmware/include/board_pins.h`. Single-part diagrams:
[microphone](docs/wiring-max4466.png), [display](docs/wiring-oled.png).

## Firmware

```powershell
cd C:\kehkey\firmware
pio run
pio run -t upload
pio run -t uploadfs
pio device monitor
```

`uploadfs` copies `firmware/data/` to the board. It is only needed when those
files or the partition table change. PlatformIO finds the serial port itself. Close the monitor (Ctrl+C) before
uploading again.

If the upload fails with `Wrong boot mode detected`, hold **BOOT** when
`Connecting...` appears and release it once writing starts. (On Windows the
board needs the Silicon Labs CP210x driver.)

### Settings on the board

```powershell
cd C:\kehkey\firmware
Copy-Item include\secrets.example.h include\secrets.h
notepad include\secrets.h
```

Fill in the Wi-Fi name and password, the server address and the token
(`Select-String APP_TOKEN C:\kehkey\server\.env`).

If the PC hosts the network itself (Windows **Mobile hotspot**, 2.4 GHz, which
also avoids hotspots that keep their clients apart), this writes `secrets.h`
for you:

```powershell
powershell -ExecutionPolicy Bypass -File C:\kehkey\firmware\tools\write_secrets.ps1
```

### Button behaviour

The talk button is an external push button between **GPIO27** and GND
([wiring](#wiring)). BOOT is only used for uploading.

Hold the button and speak: audio is streamed while it is held, and each phrase
is typed at the next pause. Release it to finish.

`kMode` in `firmware/include/app_config.h` selects the earlier behaviours:
`StreamFile` (press and release streams `data/sample.wav`) or `UploadFile`
(press and release uploads `data/sample.mp3`).

### Status display

Optional SSD1306-compatible 128x64 I2C OLED: SDA to **GPIO32**, SCL to
**GPIO13**, VCC to 3V3, GND to GND ([diagram](docs/wiring-oled.png)). It shows
the state (READY, LISTEN, WAIT, TYPING, NO WIFI, NO HOST, NOSERVER), the Wi-Fi
name and IP address, the Bluetooth name, the paired device, the computer
transcribing, and the latest problem. Set `kDisplayEnabled` in
`firmware/include/app_config.h` to turn it off.

### Microphone

A MAX4466 analog module: VCC to 3V3, GND to GND, OUT to GPIO34
([diagram](docs/wiring-max4466.png)). It picks up the ESP32's radio
interference, which a firmware filter only partly removes, so speak **2-3 cm**
from it, with the gain knob at its minimum (fully anticlockwise on the tested
module). A digital I2S mic (INMP441) is the planned replacement.

To keep a copy of what the mic sends (stays on your computer), start the server
with the environment variable `APP_SAVE_STREAM_AUDIO=true`; files go to
`server/testdata/streams/`.

Start the server without `--host 127.0.0.1` so the board can reach it.

To use another recording, convert it and upload the files again. To preview how
it will be split into phrases:

```powershell
cd C:\kehkey\server
.venv\Scripts\python.exe tools\check_recording.py ..\firmware\input2.m4a
cd C:\kehkey\firmware
ffmpeg -y -i input2.m4a -ar 16000 -ac 1 -c:a pcm_s16le data/sample.wav
pio run -t uploadfs
```

The board has room for about 25 seconds of WAV audio.

Never hold BOOT while resetting or plugging in: that starts the bootloader.

If pairing misbehaves: remove Kehkey on the host, run `pio run -t erase`, then
upload and pair again. (Erase also removes uploaded files.)

## Choosing the speech-to-text service

| Provider | Where it runs | Needs |
| --- | --- | --- |
| `whisper_local` (default) | This computer | Nothing |
| `sarvam` | [Sarvam AI](https://docs.sarvam.ai) | `APP_SARVAM_API_KEY` |
| `elevenlabs` | [ElevenLabs](https://elevenlabs.io) Scribe | `APP_ELEVENLABS_API_KEY` |

Put keys in `server/.env` (never in the firmware or git). Then either set
`APP_STT_PROVIDER` there, or choose at start:

```powershell
cd C:\kehkey\server
.venv\Scripts\python.exe -m app --provider sarvam
```

The device needs no change. With a cloud service, your speech is sent to that
company and may use paid credits. Speech is still split at pauses on this
computer, and silence is not sent.

Compare services on the same recordings (this sends them to each service that
has a key):

```powershell
cd C:\kehkey\server
.venv\Scripts\python.exe tools\compare_providers.py ..\firmware\input.m4a ..\firmware\input2.m4a
```

## Server settings

Set in `server/.env`. All options are in `server/app/config.py`.

| Setting | Default | Notes |
| --- | --- | --- |
| `APP_WHISPER_MODEL` | `small.en` | `base.en` is about 3x faster, less accurate |
| `APP_STT_PROVIDER` | `whisper_local` | See above. New providers go in `server/app/stt/` |
| `APP_VAD_MIN_SILENCE_MS` | `600` | Pause that ends a phrase when streaming |

## Firewall and IP address (needed from phase 2)

The server prints its LAN IP at start. On Windows, allow the port once from an
**Administrator** PowerShell (local subnet only; includes Public networks
because phone hotspots are usually classed that way):

```powershell
New-NetFirewallRule -DisplayName "STT server (TCP 8000)" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8000 -RemoteAddress LocalSubnet -Profile Private,Public
```

If Windows asks whether to allow Python, do not click Cancel: that creates a
block rule that overrides the rule above.
