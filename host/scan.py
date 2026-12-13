# SPDX-License-Identifier: GPL-3.0-or-later
"""
Enumerate connected scanners, pick one, choose PPI, optionally enable
multi-exposure (ME) and infrared (IR) where the model offers them (ME on the
8200i SE, 8100 V2 and 8300i SE except at 7200 dpi, and on the 7600i v2; IR on
the 8200i SE, 8300i SE and 7600i v2, and on the 7600i v1 at 3600/7200 dpi),
scan the default full frame, and write 16-bit TIFF files to a folder.

Install or refresh this host project's dependencies with ``uv sync --upgrade``::

    uv sync --upgrade
    uv run python FilmWinder3000\\host\\scan.py --out .\\frames --preview --preview-resolution 900 --count 36 --resolution 3600 --motor-port COM7
    uv run python FilmWinder3000\\host\\scan.py --motor-command ping --motor-port COM7
    uv run python FilmWinder3000\\host\\scan.py --motor-command status --motor-port COM7
    uv run python FilmWinder3000\\host\\scan.py --motor-command configure --motor-distance 39.5 --motor-direction forward --motor-port COM7
    uv run python FilmWinder3000\\host\\scan.py --motor-command advance --motor-distance 39.5 --motor-direction reverse --motor-port COM7
"""

from __future__ import annotations

import argparse
import math
import os
import subprocess
import sys
import time
from pathlib import Path

from pyopticfilm import Scanner
from pyopticfilm.device.select import model_for_device, model_is_scan_ready
from pyopticfilm.image import save_gray16_tiff
from pyopticfilm.usb.device import find_devices

MOTOR_COMMAND_TIMEOUT_S = 30.0
MIN_MOTOR_DISTANCE_MM = 1.0
MAX_MOTOR_DISTANCE_MM = 100.0
DEFAULT_MOTOR_DISTANCE_MM = 38.0


def _serial_api():
    try:
        import serial
        import serial.tools.list_ports
    except ImportError as exc:
        raise RuntimeError("Film-winder control requires pyserial; install it with `pip install pyserial`.") from exc
    return serial, serial.tools.list_ports


def find_muC(requested_port: str | None = None) -> str | None:
    if requested_port:
        return requested_port

    try:
        _, list_ports = _serial_api()
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return None
    ports = list(list_ports.comports())
    if not ports:
        print("No serial ports found.")
        return None
    for port in ports:
        print(f"Found serial port: {port.device}, description: {port.description}")
    if len(ports) == 1:
        return ports[0].device
    return ports[_prompt_choice("Select film-winder serial port", len(ports))].device


def _send_muC_command(
    muC,
    command: str,
    *,
    timeout_s: float,
) -> str:
    muC.reset_input_buffer()
    muC.write(f"{command}\n".encode("ascii"))
    muC.flush()

    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        raw_response = muC.readline()
        if not raw_response:
            continue
        response = raw_response.decode("ascii").strip()
        if response.startswith("ERROR"):
            raise RuntimeError(f"Film winder rejected {command}: {response}")
        return response
    raise TimeoutError(f"Film winder did not acknowledge {command} within {timeout_s:g} seconds.")


def connect_muC(port: str, baudrate: int = 9600, retries: int = 3):
    serial, _ = _serial_api()
    for attempt in range(retries):
        ser = None
        try:
            ser = serial.Serial(port, baudrate, timeout=1, write_timeout=2)
            time.sleep(2)
            response = _send_muC_command(ser, "PING", timeout_s=5)
            if response != "PONG":
                raise RuntimeError(f"Unexpected PING response: {response!r}")
            print(f"Connected to film winder on {port}")
            return ser
        except (serial.SerialException, OSError, RuntimeError, TimeoutError) as exc:
            if ser is not None:
                ser.close()
            print(f"Winder connection attempt {attempt + 1} failed: {exc}")
            if attempt + 1 < retries:
                time.sleep(1)
    raise ConnectionError(f"Could not connect to film winder on {port}")


def _send_muC_ok(muC, command: str) -> None:
    response = _send_muC_command(muC, command, timeout_s=MOTOR_COMMAND_TIMEOUT_S)
    if response != "OK":
        raise RuntimeError(f"Unexpected response to {command}: {response!r}")


def _configure_motor(muC, distance_mm: float, direction: str) -> None:
    _send_muC_ok(muC, f"SET_DISTANCE {distance_mm:.3f}")
    _send_muC_ok(muC, f"SET_DIRECTION {direction.upper()}")
    print(f"Winder configured: {distance_mm:g} mm, {direction}")


def _motor_status(muC) -> str:
    response = _send_muC_command(muC, "STATUS", timeout_s=5)
    if not response.startswith("STATUS "):
        raise RuntimeError(f"Unexpected STATUS response: {response!r}")
    return response


def trigger_advance(muC, *, description: str = "Advancing film") -> None:
    print(f"{description}...")
    _send_muC_ok(muC, "ADVANCE")
    print("Film advanced successfully.")


def _positive_int(value: str) -> int:
    try:
        result = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a whole number") from exc
    if result < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return result


def _motor_distance(value: str) -> float:
    try:
        distance = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a number in millimetres") from exc
    if not math.isfinite(distance) or not (MIN_MOTOR_DISTANCE_MM <= distance <= MAX_MOTOR_DISTANCE_MM):
        raise argparse.ArgumentTypeError(f"must be between {MIN_MOTOR_DISTANCE_MM:g} and {MAX_MOTOR_DISTANCE_MM:g} mm")
    return distance


def _prompt_choice(prompt: str, count: int) -> int:
    while True:
        raw = input(f"{prompt} [1-{count}]: ").strip()
        if not raw.isdigit():
            print("Enter a number.")
            continue
        choice = int(raw)
        if 1 <= choice <= count:
            return choice - 1
        print(f"Choose between 1 and {count}.")


def _prompt_yes_no(prompt: str, *, default: bool = False) -> bool:
    hint = "Y/n" if default else "y/N"
    while True:
        raw = input(f"{prompt} [{hint}]: ").strip().lower()
        if not raw:
            return default
        if raw in {"y", "yes"}:
            return True
        if raw in {"n", "no"}:
            return False
        print("Answer y or n.")


def _prompt_ppi(supported: tuple[int, ...]) -> int:
    ordered = tuple(sorted(supported))
    print("Supported PPI:", ", ".join(str(d) for d in ordered))
    while True:
        raw = input("PPI: ").strip()
        if not raw.isdigit():
            print("Enter a whole number.")
            continue
        dpi = int(raw)
        if dpi in supported:
            return dpi
        print(f"PPI {dpi} is not supported. Pick one from the list above.")


def _prompt_count() -> int:
    while True:
        raw = input("Number of frames to scan (likely ~36): ").strip()
        if not raw.isdigit():
            print("Enter a positive whole number.")
            continue
        frames = int(raw)
        if frames > 0:
            return frames
        print("Enter at least 1 frame.")


def _progress(fraction: float) -> None:
    pct = min(100, max(0, int(fraction * 100)))
    print(f"\rScanning… {pct:3d}%", end="", flush=True)
    if pct >= 100:
        print()


def _scan_preview(scanner, resolution: int, path: Path) -> Path:
    image = scanner.scan(
        resolution=resolution,
        mode="color",
        infrared=False,
        progress=_progress,
    )
    return image.save_tiff(path)


def _display_preview_images(paths: tuple[Path, ...]) -> None:
    for path in paths:
        try:
            if sys.platform == "win32":
                os.startfile(str(path))  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path)])
        except OSError as exc:
            raise RuntimeError(f"Could not open preview image {path}: {exc}") from exc


def _return_to_preview_start(muC, direction: str) -> None:
    opposite = "reverse" if direction == "forward" else "forward"
    _send_muC_ok(muC, f"SET_DIRECTION {opposite.upper()}")
    trigger_advance(muC, description="Returning film to preview start")
    _send_muC_ok(muC, f"SET_DIRECTION {direction.upper()}")


def _run_preview(scanner, muC, *, out: Path, resolution: int, direction: str) -> bool:
    print(
        f"Previewing two consecutive frames at {resolution} dpi. "
        "The film must be at the first frame before the preview."
    )
    first = _scan_preview(scanner, resolution, out / ".preview_start.tif")
    trigger_advance(muC)
    try:
        second = _scan_preview(scanner, resolution, out / ".preview_advanced.tif")
        _display_preview_images((first, second))
        accepted = _prompt_yes_no(
            "Are the frame borders consistent, and should scanning continue?",
            default=False,
        )
    finally:
        _return_to_preview_start(muC, direction)

    if not accepted:
        print(
            "Preview rejected. Film returned to the starting frame; "
            "adjust --motor-distance or --motor-direction and retry."
        )
        return False
    print("Preview accepted. Film returned to the starting frame.")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "-o",
        "--out",
        type=Path,
        default=None,
        help="Output folder (prompted when omitted)",
    )
    parser.add_argument(
        "-c",
        "--count",
        type=_positive_int,
        default=None,
        help="Number of frames to scan (prompted when omitted)",
    )
    parser.add_argument(
        "-r",
        "--resolution",
        type=_positive_int,
        default=None,
        help="Scan resolution (prompted when omitted)",
    )
    parser.add_argument(
        "--calibrate-once",
        action="store_true",
        help="Force calibration before the scan loop and reuse its cached result",
    )
    parser.add_argument(
        "--motor-port",
        help="Film-winder serial port (for example COM7); otherwise select from detected ports",
    )
    parser.add_argument(
        "--motor-distance",
        type=_motor_distance,
        default=DEFAULT_MOTOR_DISTANCE_MM,
        metavar="MM",
        help="Film advance per frame in millimetres (1-100; default: 38)",
    )
    parser.add_argument(
        "--motor-direction",
        choices=("forward", "reverse"),
        default="forward",
        help="Direction to advance between frames (default: forward)",
    )
    parser.add_argument(
        "--motor-command",
        choices=("ping", "status", "configure", "advance"),
        help="Run one film-winder command and exit without scanning",
    )
    parser.add_argument(
        "--preview",
        action="store_true",
        help="Show two consecutive low-resolution frames and confirm alignment before scanning",
    )
    parser.add_argument(
        "--preview-resolution",
        type=_positive_int,
        default=None,
        metavar="DPI",
        help="Preview resolution (default: 900 dpi, or the model's lowest supported DPI)",
    )
    args = parser.parse_args()

    if args.motor_command:
        port = find_muC(args.motor_port)
        if port is None:
            print("Specify the winder port with --motor-port.", file=sys.stderr)
            return 1
        try:
            muC = connect_muC(port)
            try:
                if args.motor_command == "ping":
                    print("Film winder responded to PING.")
                elif args.motor_command == "status":
                    print(_motor_status(muC))
                else:
                    _configure_motor(muC, args.motor_distance, args.motor_direction)
                    if args.motor_command == "advance":
                        trigger_advance(muC)
            finally:
                muC.close()
        except (ConnectionError, OSError, RuntimeError, TimeoutError) as exc:
            print(f"Film-winder command failed: {exc}", file=sys.stderr)
            return 1
        return 0

    devices = find_devices()
    if not devices:
        print("No Plustek OpticFilm scanners found.", file=sys.stderr)
        print("Check USB connection and WinUSB/libusb binding.", file=sys.stderr)
        return 1

    print("Connected scanners:")
    for i, info in enumerate(devices, start=1):
        model = model_for_device(info.product_id, info.bcd_device)
        tag = "scan-ready" if model_is_scan_ready(model) else "probe-only"
        print(f"  {i}. {model.model}  {info.device_id}  [{tag}]")

    index = _prompt_choice("Select scanner", len(devices))
    picked = devices[index]
    model = model_for_device(picked.product_id, picked.bcd_device)

    if not model_is_scan_ready(model):
        print(
            f"{model.model} is not scan-ready in this release; "
            "only the OpticFilm 8200i SE, OpticFilm 8100 (V2), "
            "OpticFilm 8300i SE, and OpticFilm 7600i v1 and v2 can scan.",
            file=sys.stderr,
        )
        return 1

    if args.resolution is not None:
        dpi = args.resolution
    else:
        dpi = _prompt_ppi(model.resolutions_dpi)
    if dpi not in model.resolutions_dpi:
        print(
            f"{dpi} dpi is not supported by {model.model}; choose from {', '.join(map(str, model.resolutions_dpi))}.",
            file=sys.stderr,
        )
        return 1
    preview_dpi = args.preview_resolution
    if preview_dpi is None:
        preview_dpi = 900 if 900 in model.resolutions_dpi else min(model.resolutions_dpi)
    if args.preview and preview_dpi not in model.resolutions_dpi:
        print(
            f"Preview resolution {preview_dpi} dpi is not supported by {model.model}; "
            f"choose from {', '.join(map(str, model.resolutions_dpi))}.",
            file=sys.stderr,
        )
        return 1

    multi_exposure = False
    infrared = False
    me_dpis = getattr(model, "multi_exposure_resolutions_dpi", None)
    if me_dpis is not None:
        if dpi in me_dpis:
            multi_exposure = _prompt_yes_no("Enable multi-exposure (ME)?")
        else:
            print(f"Multi-exposure is not available at {dpi} dpi.")
    if getattr(model, "supports_infrared", False):
        # Models without the attribute (GL128) take IR at every resolution.
        if dpi in getattr(model, "infrared_resolutions_dpi", model.resolutions_dpi):
            infrared = _prompt_yes_no("Enable infrared dust plane (IR)?")
        else:
            print(f"Infrared is not available at {dpi} dpi.")

    if args.out is not None:
        out = args.out
    else:
        raw = input("Output folder [scan_out]: ").strip()
        out = Path(raw or "scan_out")
    out.mkdir(parents=True, exist_ok=True)

    if args.count is not None:
        frames = args.count
    else:
        frames = _prompt_count()

    motor_port = find_muC(args.motor_port)
    if motor_port is None:
        print(
            "Film-winder serial port not found; connect it or specify --motor-port.",
            file=sys.stderr,
        )
        return 1

    with Scanner.open(picked.device_id) as scanner:
        print(f"Opened {scanner.model.model}")
        scanner.warmup()

        if args.calibrate_once:
            print(f"Calibrating once at {dpi} dpi...")
            try:
                scanner.calibrate(resolution=dpi, mode="color", force=True)
                if infrared and getattr(scanner.model, "asic", "") != "GL128":
                    scanner.calibrate(resolution=dpi, mode="infrared", force=True)
                elif infrared:
                    print(
                        "GL128 infrared calibration runs for each IR scan; only the colour calibration will be reused."
                    )
            except NotImplementedError as exc:
                print(
                    f"Cannot calibrate {scanner.model.model} before scanning: {exc}",
                    file=sys.stderr,
                )
                return 1

        try:
            muC = connect_muC(motor_port)
        except (ConnectionError, OSError, RuntimeError, TimeoutError) as exc:
            print(str(exc), file=sys.stderr)
            return 1

        try:
            _configure_motor(muC, args.motor_distance, args.motor_direction)
            if args.preview and not _run_preview(
                scanner,
                muC,
                out=out,
                resolution=preview_dpi,
                direction=args.motor_direction,
            ):
                return 0

            for i in range(frames):
                print(f"\nScanning frame {i + 1} of {frames}")
                image = scanner.scan(
                    resolution=dpi,
                    mode="color",
                    multi_exposure=multi_exposure,
                    infrared=infrared,
                    progress=_progress,
                )

                colour_path = image.save_tiff(out / f"frame_{i + 1}.tif")
                print(f"Colour {image.rgb.shape} → {colour_path}")

                if image.ir is not None:
                    ir_path = save_gray16_tiff(
                        image.ir,
                        colour_path.with_name(f"{colour_path.stem}_ir.tif"),
                        dpi=image.dpi,
                    )
                    print(f"IR plane {image.ir.shape} → {ir_path}")

                if i + 1 < frames:
                    try:
                        trigger_advance(muC)
                    except (OSError, RuntimeError, TimeoutError) as exc:
                        print(f"Could not advance the film after frame {i + 1}: {exc}", file=sys.stderr)
                        return 1
        except (OSError, RuntimeError, TimeoutError) as exc:
            print(f"Film-winder or preview operation failed: {exc}", file=sys.stderr)
            return 1
        finally:
            muC.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
