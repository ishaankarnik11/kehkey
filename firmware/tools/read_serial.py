"""Reset the board and record its serial output for a while.

Close any serial monitor first. Run with the server's virtual environment plus
pyserial, from the project folder:

    uv run --no-project --with pyserial firmware/tools/read_serial.py COM3 20
"""

import argparse
import sys
import time

import serial


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("port")
    parser.add_argument("seconds", type=float)
    parser.add_argument("--no-reset", action="store_true", help="listen without restarting the board")
    args = parser.parse_args()

    link = serial.Serial()
    link.port = args.port
    link.baudrate = 115200
    link.timeout = 0.2
    # DTR drives BOOT and RTS drives EN. Both off: the board runs normally.
    link.dtr = False
    link.rts = False
    try:
        link.open()
    except serial.SerialException as error:
        print(f"Cannot open {args.port}: {error}")
        return 1

    with link:
        link.reset_input_buffer()  # drop anything left from earlier
        if not args.no_reset:
            link.rts = True  # hold in reset
            time.sleep(0.1)
            link.rts = False
        end = time.monotonic() + args.seconds
        pending = b""
        while time.monotonic() < end:
            # Read only what has arrived. Reads that wait for a timeout returned
            # repeated data with the Windows CP210x driver.
            waiting = link.in_waiting
            if not waiting:
                time.sleep(0.01)
                continue
            *lines, pending = (pending + link.read(waiting)).split(b"\n")
            for line in lines:
                print(line.decode("utf-8", errors="replace").rstrip(), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
