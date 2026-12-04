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
3V3 reaches a spare column through a jumper under the board, and the blue rail
is the shared ground. Pins are defined in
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
([wiring](#wiring)). Once the board is running, its **BOOT** button works the
[menu](#menu).

**Menu → Mode** chooses how to talk; the choice is remembered.

| Mode | Talk button | When text is typed |
| --- | --- | --- |
| Hold to talk | Hold and speak, release to finish | Each phrase, at the next pause |
| Dictation | Press once, speak, press again | The whole text, after the second press |

A dictation stops by itself after 3 minutes (`kMaxDictationMs`). Typing a long
block takes a while: about 37 characters a second. If the connection to the
server is lost during a dictation, its text is lost with it.

Because nothing is typed until the end, the server transcribes a dictation in
stretches of up to 28 s (`APP_DICTATION_STRETCH_MS`), cut at the clearest pause,
not at every pause. On the test recordings this lost and invented far fewer
words, for about a second more wait after stopping (Whisper on the graphics
card). A paid service is then also charged for the pauses. `0` cuts at pauses as
hold to talk does.

`kMode` in `firmware/include/app_config.h` selects the earlier behaviours:
`StreamFile` (press and release streams `data/sample.wav`) or `UploadFile`
(press and release uploads `data/sample.mp3`).

### Status display

Optional SSD1306-compatible 128x64 I2C OLED: SDA to **GPIO32**, SCL to
**GPIO13**, VCC to 3V3, GND to GND ([diagram](docs/wiring-oled.png)). The state
(READY, LISTEN, WAIT, TYPING, NO WIFI, NO HOST, NOSERVER) and the latest
problem are always visible. Between them two screens alternate every 5 s:

1. Wi-Fi name, IP address, Bluetooth name, paired device.
2. Speech-to-text service, the computer running the server, and the cost since
   the board started.

The cost is the server's estimate from list prices (`APP_SARVAM_PRICE_PER_HOUR`
in rupees, `APP_ELEVENLABS_PRICE_PER_HOUR` in dollars), each phrase rounded up
to a whole second, before taxes. It restarts from zero whenever the board does.
Check the service's own dashboard for the real bill.

`kDisplayEnabled` and `kDisplayPageMs` are in
`firmware/include/app_config.h`.

### Menu

Needs the display. It will not open during a recording.

| Button | Menu closed | Menu open |
| --- | --- | --- |
| BOOT, short press | Opens the menu | Chooses the item; in a view, goes back |
| BOOT, hold (0.8 s) | Nothing | Goes back one level |
| Talk | Records | Moves to the next item or page |

Items: **Info** (the two status screens, turned by hand),
[**Bluetooth**](#saved-bluetooth-devices),
[**Service**](#choosing-the-speech-to-text-service),
[**Mode**](#button-behaviour), [**Cleanup**](#cleaning-up-dictated-text) and
**Exit**. The menu closes after
15 s without input, except in pairing mode. Do not press **EN**: it restarts the
board.

### Saved Bluetooth devices

The board remembers **three** devices. Only the chosen one can connect, and text
is typed only into it.

| Bluetooth menu line | What it does |
| --- | --- |
| A device name (`*` = chosen) | Switches to that device |
| Pair new | Pairing mode for 2 minutes: add `Kehkey` in the new device's Bluetooth settings |
| Forget | Removes a saved device, after asking. Also remove `Kehkey` on that device |

- With no saved device at all, pairing mode is on by itself.
- `Kehkey` is offered in a device's "add device" list only in pairing mode.
- With three saved, forget one before pairing another.
- The board cannot make a device connect. The chosen one has to be nearby with
  Bluetooth on; some may need a tap on `Kehkey` in their Bluetooth settings.
- Each of the three places has its own Bluetooth address, so a device sees only
  the place it was paired with. A forgotten place gets a new address.
- A pairing made before this feature is kept: that device takes the first place
  when it next connects. If several were paired, the first to connect is kept;
  remove `Kehkey` on the others and pair them from the menu.

### Microphone

In use: a MAX4466 analog module: VCC to 3V3, GND to GND, OUT to GPIO34
([diagram](docs/wiring-max4466.png)). It picks up the ESP32's radio
interference, which a firmware filter only partly removes, so speak **2-3 cm**
from it, with the gain knob at its minimum (fully anticlockwise on the tested
module).

An INMP441 digital (I2S) mic is also supported (`MIC_IS_DIGITAL 1` in
`firmware/include/app_config.h`; [diagram](docs/wiring-inmp441.png), but with SD
on GPIO33). It has not yet worked on this board: the tested module was probably
damaged by cleaning spray. Never spray a MEMS microphone.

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

If pairing misbehaves: forget the device in the menu and remove Kehkey on it,
then pair again. As a last resort remove it on every device, run
`pio run -t erase`, then upload and pair again. (Erase also removes uploaded
files.)

## Choosing the speech-to-text service

| Provider | Where it runs | Needs |
| --- | --- | --- |
| `whisper_local` (default) | This computer | Nothing |
| `whisper_gpu` | This computer's graphics card | [Installing once](#whisper-on-the-graphics-card), Windows |
| `sarvam` | [Sarvam AI](https://docs.sarvam.ai) | `APP_SARVAM_API_KEY` |
| `elevenlabs` | [ElevenLabs](https://elevenlabs.io) Scribe | `APP_ELEVENLABS_API_KEY` |

Put keys in `server/.env` (never in the firmware or git). Then either set
`APP_STT_PROVIDER` there, or choose at start:

```powershell
cd C:\kehkey\server
.venv\Scripts\python.exe -m app --provider sarvam
```

### Whisper on the graphics card

Whisper `large-v3` on an AMD, Intel or NVIDIA card, through
[whisper.cpp](https://github.com/ggml-org/whisper.cpp) with Vulkan. Private and
free. Install once (downloads about 3.1 GB into `engines/`, checked against
recorded checksums):

```powershell
cd C:\kehkey\server
.venv\Scripts\python.exe tools\setup_whisper_gpu.py
```

The server then offers it as **Whisper GPU**, starting `whisper-server` with
itself (on this computer only, port 8178) and stopping it when it stops. It
holds about 4 GB of graphics memory while the server runs; leave `whisper_gpu`
out of `APP_STT_CHOICES` to free that. On the test PC (Radeon RX 9060 XT, 12
short recordings) text arrived under 0.5 s after stopping. The program is a
community build (Lemonade), as whisper.cpp publishes none for Windows with
Vulkan.

### From the device

**Menu → Service** lists the services the server offers (`APP_STT_CHOICES`,
default `sarvam,whisper_local,whisper_gpu`; a cloud service without its key, or
one not installed, is left out).
Pick one: the device remembers it and names it with every recording. The list is
fetched when the menu opens. API keys stay on the server.

Until something is picked on the device, `APP_STT_PROVIDER` (or `--provider`) is
used. If the chosen service is no longer offered, the screen says
`service missing` and nothing is sent to another one.

The device needs no change when the server's default changes. With a cloud service, your speech is sent to that
company and may use paid credits. Speech is still split at pauses on this
computer, and silence is not sent.

Compare services on the same recordings (this sends them to each service that
has a key):

```powershell
cd C:\kehkey\server
.venv\Scripts\python.exe tools\compare_providers.py ..\firmware\input.m4a ..\firmware\input2.m4a
```

## Cleaning up dictated text

Optional, and only in **Dictation** mode: the server cleans the whole text before
it is typed (filler words, self-corrections, repeats, spoken punctuation and
email addresses). It runs on local models in [Ollama](https://ollama.com),
arranged with LangGraph, so the text stays on your computer. Install once, then
start the server as usual:

```powershell
cd C:\kehkey\server
uv pip sync --python .venv\Scripts\python.exe requirements.txt
ollama pull qwen3:8b
.venv\Scripts\python.exe tools\setup_s1_mini.py
.venv\Scripts\python.exe -m app --provider sarvam
```

**Choose on the device: Menu → Cleanup → Off, Light or Smart.** The choice is
remembered, sent with each dictation, and shown on the screen (`dictate: smart`).
Until one is chosen, `APP_REFINE_LEVEL` (or `--refine`) is used, `off` by
default. `APP_REFINE_CHOICES` limits what is offered. A level's models are loaded
when a dictation first uses it, while you speak, and unloaded when the server
stops. The screen says `restart server` or `cleanup missing` if the server cannot
do what was chosen.

| Model | What it is | On the test PC (Radeon RX 9060 XT) |
| --- | --- | --- |
| `S1-mini` | ["S1-mini" by "Superwhisper"](https://huggingface.co/superwhisper/s1-mini-GGUF), 0.5 GB, made only for cleaning transcripts; English | Typical 0.07 s; a 3 minute dictation 3.3 s |
| `qwen3:8b` | General model, given one prompted job at a time | Typical 0.2 s; a 3 minute dictation takes about 12 s, over the 10 s limit |
| `qwen3:14b` | Larger general model | Typical 0.3 s; 3 minutes takes about 20 s |

Each model edit is checked by code and dropped if it adds words, loses a "not"
or an email address, or (S1-mini) shows a number that was not said or loses a
currency. If a model fails or takes too long, you get your text with only the
code rules applied. The checks cannot prove the meaning is unchanged: read what
is typed. Known fault: repeats you meant ("very very") can be removed.

**Lists** (S1-mini only): items you clearly enumerate ("first ..., second ...",
or numbers) go on lines of their own, and the text may gain paragraph breaks. A
plain "milk and eggs" stays a sentence. The board types a new line as
**Shift+Enter**, so a chat message is not sent; apps show plain lines, not their
own bullet formatting, and a **terminal may run the line**. This needs firmware
with `kTypeNewLines` (older firmware gets no line breaks). Turn it off with
`APP_REFINE_LISTS=false`, or change the key with `kNewLineWithShift`.

| Setting (`server/.env`) | Default | Notes |
| --- | --- | --- |
| `APP_REFINE_LEVEL` | `off` | Used until the device chooses (or `--refine`) |
| `APP_REFINE_CHOICES` | `off,light,smart` | Levels the device may choose |
| `APP_REFINE_MODEL` | `S1-mini` | The light level's model, or one such as `qwen3:8b` (`--refine-model`) |
| `APP_REFINE_S1_STYLING` | `semi-formal` | `formal` writes contractions out; the casual ones drop capitals |
| `APP_REFINE_LISTS` | `true` | Lists on separate lines (see above) |
| `APP_REFINE_RECORD` | `false` | `true` keeps each dictation before and after in `server/testdata/refine.jsonl` |

Your own phrases, such as "insert my email", go in `server/dictionary.json`
(never committed); copy `dictionary.example.json`.

### The smart level: format and reword by kind

**Smart** also corrects grammar, rewords lightly and lays out the text according
to what it is. It uses `qwen3:8b` through LangGraph, with the light level above
as its second pass:

```
classify ─> rewrite ─> code check ─> review ─> layout ─> typed
(email,                    │            │         ^   (emails and lists:
message,                   └─ refused ──┴─> light level's    line breaks only)
list, note;                                 single pass
subject)                                    (S1-mini)
```

A refused rewrite is not tried again: a different model does one pass, and the
same layout step formats it. That pass tidies but does not correct grammar.

- **It changes your wording.** Its checks are looser than the light level's: they
  catch added or lost numbers, addresses, "not" and large additions or omissions,
  and the layout step only places line breaks, but a subtly changed meaning can
  pass. Read before sending.
- The reviewer is the same small model and often wrong, so code only accepts a
  complaint that quotes words really missing from, or present in, the rewrite.
- **Slower:** on the test PC typically 2 s after you stop, up to 6 s for 21 short
  dictations (4-5 s when the models still had to load). After 20 s (a 3 minute
  dictation) it types what it has, without layout, or the light result.
- About 12 of 16 GB of graphics memory with Whisper GPU and S1-mini.

| Setting | Default | Notes |
| --- | --- | --- |
| `APP_REFINE_SMART_MODEL` | `qwen3:8b` | Classifies, rewrites and lays out |
| `APP_REFINE_REVIEW` | `true` | `false` skips the review (faster) |
| `APP_REFINE_REVIEW_MODEL` | the smart model | A different model as reviewer |
| `APP_REFINE_SMART_TIMEOUT_S` | `20` | The device gives up at 30 s |

### Which steps ran, and how long they took

Each dictation with cleanup adds a `Steps:` line to the server window and an
entry to `server/testdata/graph.jsonl` (never committed): every LangGraph node
that ran, its time and its decision. With `APP_REFINE_RECORD=true` each node's
input and model output are kept too, to improve its prompt from; otherwise no
dictated words are written. `APP_REFINE_TRACE=false` turns the file off.

```powershell
cd C:\kehkey\server
.venv\Scripts\python.exe tools\graph_report.py
.venv\Scripts\python.exe tools\graph_report.py --runs 5
.venv\Scripts\python.exe tools\graph_report.py --node classify
.venv\Scripts\python.exe tools\graph_report.py --since 2026-11-29T20:00
```

The first sums up: time per node, refusals and why, nodes that ran and changed
nothing, how texts were classified, paths taken, and any **wrong route** (a node
that should have run and did not, or the reverse).

Try texts without the board:

```powershell
cd C:\kehkey\server
.venv\Scripts\python.exe tools\refine_try.py "hi john comma we is late thanks asha"
.venv\Scripts\python.exe tools\refine_try.py --record
```

### Scoring the light level

To score the models, or try one sentence:

```powershell
cd C:\kehkey\server
.venv\Scripts\python.exe tools\refine_eval.py --models qwen3:8b S1-mini
.venv\Scripts\python.exe tools\refine_eval.py --file tests\refine_holdout.json --models S1-mini
.venv\Scripts\python.exe tools\refine_eval.py --models S1-mini --text "um send it on Monday, no, Tuesday"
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
