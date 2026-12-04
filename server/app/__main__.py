"""Command line entry point, run from the server folder.

    python -m app                       start the server
    python -m app --provider sarvam     start it with another speech-to-text
    python -m app --refine light        also clean up dictated text
    python -m app --refine light --refine-model S1-mini      with another model
    python -m app init                  create .env with a random token
"""

import argparse
import logging
import secrets
import sys

import uvicorn

from .config import PLACEHOLDER_TOKEN, SERVER_DIR, get_settings
from .machine import format_banner
from .main import create_app
from .refine import LEVELS
from .stt.factory import PROVIDERS


def init_env() -> int:
    target = SERVER_DIR / ".env"
    if target.exists():
        print(f"{target} already exists. Nothing changed.")
        return 0
    template = (SERVER_DIR / ".env.example").read_text(encoding="utf-8")
    target.write_text(
        template.replace(PLACEHOLDER_TOKEN, secrets.token_urlsafe(24)),
        encoding="utf-8",
    )
    print(f"Created {target} with a new random token.")
    return 0


def serve(host: str | None, port: int | None, **overrides: str | None) -> int:
    settings = get_settings()
    settings = settings.model_copy(
        update={name: value for name, value in overrides.items() if value})
    host = host or settings.host
    port = port or settings.port
    try:
        app = create_app(settings)
    except (RuntimeError, ValueError) as error:
        print(f"Cannot start: {error}", file=sys.stderr)
        return 1

    machine = app.state.machine
    shown_host = machine.lan_ip if host == "0.0.0.0" and machine.lan_ip else host
    print("=" * 60)
    print(f"{settings.product_name} STT server")
    print(format_banner(machine))
    print(f"STT     : {app.state.providers.default.info()}")
    offered = ", ".join(p.name for p in app.state.providers.offered())
    print(f"Choices : {offered}")
    refiners = app.state.refiners
    print(f"Cleanup : {', '.join(refiners.levels())} (dictation only); until the device "
          f"chooses, {refiners.default.level}")
    for refiner in refiners.offered():
        if refiner.level != "off":
            print(f"          {refiner.describe()}")
    print(f"URL     : http://{shown_host}:{port}")
    if host == "0.0.0.0":
        print("The device must use this LAN IP and port in firmware/include/secrets.h")
    print("=" * 60, flush=True)

    uvicorn.run(app, host=host, port=port, log_config=None)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m app")
    parser.add_argument("command", nargs="?", choices=["serve", "init"], default="serve")
    parser.add_argument("--host", help="override APP_HOST")
    parser.add_argument("--port", type=int, help="override APP_PORT")
    parser.add_argument("--provider", choices=sorted(PROVIDERS), help="override APP_STT_PROVIDER")
    parser.add_argument("--refine", choices=LEVELS, help="override APP_REFINE_LEVEL")
    parser.add_argument("--refine-model", help="override APP_REFINE_MODEL, e.g. S1-mini")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # httpx logs every model-hub request at INFO.
    logging.getLogger("httpx").setLevel(logging.WARNING)

    if args.command == "init":
        return init_env()
    return serve(args.host, args.port, stt_provider=args.provider,
                 refine_level=args.refine, refine_model=args.refine_model)


if __name__ == "__main__":
    sys.exit(main())
