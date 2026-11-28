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

### Button behaviour (phase 3)

Press and release **BOOT** once: the board streams `data/sample.wav` to the
server at real-time speed and types each phrase, followed by a space, as its
transcript arrives. Nothing needs to be held; holding to talk comes with the
microphone in phase 4. A press during a stream is ignored.

Setting `kStreamAudio = false` in `firmware/include/app_config.h` gives the
phase 2 behaviour instead: upload `data/sample.mp3` in one request.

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

## Server settings

Set in `server/.env`. All options are in `server/app/config.py`.

| Setting | Default | Notes |
| --- | --- | --- |
| `APP_WHISPER_MODEL` | `small.en` | `base.en` is about 3x faster, less accurate |
| `APP_STT_PROVIDER` | `whisper_local` | New providers go in `server/app/stt/` |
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
