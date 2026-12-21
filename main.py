import asyncio
import fcntl
import json
import os
from pathlib import Path
import selectors
import struct
import tempfile
import time

try:
    import decky
except ImportError:
    decky = None

BACKLIGHT_DIR = Path("/sys/class/backlight/ae94000.dsi.0")
STATE_FILE = Path(os.environ.get("DECKY_PLUGIN_SETTINGS_DIR", "/tmp")) / "decky-screen-off.json"

INPUT_EVENT_STRUCT = struct.Struct("qqHHi")  # 24 bytes on 64-bit Linux
EV_KEY = 0x01
EV_ABS = 0x03
BTN_TOUCH = 0x14A
ABS_HAT0X = 16
ABS_HAT0Y = 17
ABS_MT_POSITION_X_BIT = 1 << 53

# _IOR('E', 0x40 + abs, struct input_absinfo[6 * int32])
EVIOCGABS_BASE = (2 << 30) | (24 << 16) | (ord("E") << 8) | 0x40

EXCLUDED_NAMES = {
    "qcom-hv-haptics",
    "steamos-manager",
    "InputPlumber Mouse",
}


def _find_backlight_dir() -> Path:
    if BACKLIGHT_DIR.exists():
        return BACKLIGHT_DIR
    base = Path("/sys/class/backlight")
    if base.exists():
        for entry in sorted(base.iterdir()):
            if (entry / "brightness").exists():
                return entry
    return BACKLIGHT_DIR


def _read_int(path: Path, default: int = 0) -> int:
    try:
        return int(path.read_text().strip())
    except Exception:
        return default


def _write_text(path: Path, text: str) -> None:
    path.write_text(text)


def _is_touchscreen(name: str, abs_mask: int) -> bool:
    if abs_mask & ABS_MT_POSITION_X_BIT:
        return True
    lowered = name.lower()
    return "ft5x06" in lowered or "touch" in lowered


def _open_input_devices(wake_on_touch: bool):
    """Open all relevant gamepad/button/keyboard input devices in non-blocking mode."""
    devices = []
    sys_input = Path("/sys/class/input")
    if not sys_input.exists():
        return devices

    for entry in sorted(sys_input.glob("event*")):
        dev_path = Path("/dev/input") / entry.name
        if not dev_path.exists():
            continue
        name_path = entry / "device" / "name"
        ev_path = entry / "device" / "capabilities" / "ev"
        abs_path = entry / "device" / "capabilities" / "abs"
        try:
            name = name_path.read_text().strip() if name_path.exists() else entry.name
            ev_mask = int(ev_path.read_text().strip(), 16) if ev_path.exists() else 0
            abs_mask = int(abs_path.read_text().strip(), 16) if abs_path.exists() else 0
        except Exception:
            continue

        if name in EXCLUDED_NAMES or "Jack" in name:
            continue
        if not (ev_mask & ((1 << EV_KEY) | (1 << EV_ABS))):
            continue
        if not wake_on_touch and _is_touchscreen(name, abs_mask):
            continue

        try:
            fd = os.open(str(dev_path), os.O_RDONLY | os.O_NONBLOCK)
        except OSError:
            continue

        devices.append((fd, name, abs_mask))
    return devices


def _read_abs_baselines(fd: int, abs_mask: int) -> dict[int, tuple[int, int]]:
    """Query current axis positions and compute deadzone thresholds."""
    baselines: dict[int, tuple[int, int]] = {}
    for code in range(6):  # ABS_X..ABS_RZ
        if not (abs_mask & (1 << code)):
            continue
        try:
            buf = fcntl.ioctl(fd, EVIOCGABS_BASE + code, b"\x00" * 24)
            value, minimum, maximum, _fuzz, flat, _res = struct.unpack("6i", buf)
            span = max(1, maximum - minimum)
            threshold = max(1500, flat * 2, span // 8)
            baselines[code] = (value, threshold)
        except OSError:
            continue
    return baselines


def _drain_fd(fd: int) -> None:
    while True:
        try:
            data = os.read(fd, INPUT_EVENT_STRUCT.size * 64)
            if not data:
                break
        except BlockingIOError:
            break
        except OSError:
            break


def _wait_for_input_sync(cancel_r: int, wake_on_touch: bool, grace_sec: float = 0.4) -> bool:
    """Block in a thread until a joystick/button input wakes the screen or cancel_r is signaled.

    Returns True if woken by user input, False if cancelled.
    """
    sel = selectors.DefaultSelector()
    sel.register(cancel_r, selectors.EVENT_READ, data=None)

    # Grace period so releasing the button used to toggle the switch does not wake immediately.
    end_grace = time.monotonic() + grace_sec
    while True:
        remaining = end_grace - time.monotonic()
        if remaining <= 0:
            break
        events = sel.select(timeout=remaining)
        if events:
            sel.close()
            return False

    devices = _open_input_devices(wake_on_touch)
    baselines_by_fd: dict[int, dict[int, tuple[int, int]]] = {}
    try:
        for fd, _name, abs_mask in devices:
            _drain_fd(fd)
            baselines_by_fd[fd] = _read_abs_baselines(fd, abs_mask)
            sel.register(fd, selectors.EVENT_READ, data=fd)

        while True:
            for key, _mask in sel.select():
                if key.fileobj == cancel_r:
                    return False

                fd = key.data
                baselines = baselines_by_fd.get(fd, {})
                while True:
                    try:
                        chunk = os.read(fd, INPUT_EVENT_STRUCT.size * 32)
                    except BlockingIOError:
                        break
                    except OSError:
                        break
                    if not chunk:
                        break

                    count = len(chunk) // INPUT_EVENT_STRUCT.size
                    for i in range(count):
                        offset = i * INPUT_EVENT_STRUCT.size
                        _sec, _usec, ev_type, code, value = INPUT_EVENT_STRUCT.unpack_from(
                            chunk, offset
                        )
                        if ev_type == EV_KEY:
                            if not wake_on_touch and code == BTN_TOUCH:
                                continue
                            if value == 1:
                                return True
                        elif ev_type == EV_ABS:
                            if code in (ABS_HAT0X, ABS_HAT0Y):
                                if value != 0:
                                    return True
                            elif code in baselines:
                                base, threshold = baselines[code]
                                if abs(value - base) > threshold:
                                    return True
    finally:
        sel.close()
        for fd, _name, _abs_mask in devices:
            try:
                os.close(fd)
            except OSError:
                pass


class Plugin:
    def __init__(self) -> None:
        self._backlight = _find_backlight_dir()
        self._screen_off = False
        self._saved_brightness = 0
        self._wake_on_touch = False
        self._cancel_w: int | None = None
        self._monitor_task: asyncio.Task | None = None

    def _load_saved_state(self) -> None:
        if STATE_FILE.exists():
            try:
                data = json.loads(STATE_FILE.read_text())
                self._saved_brightness = int(data.get("saved_brightness", 0))
                self._wake_on_touch = bool(data.get("wake_on_touch", False))
            except Exception:
                pass

    def _persist_state(self) -> None:
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", dir=STATE_FILE.parent, delete=False
            ) as temp:
                json.dump({
                    "saved_brightness": self._saved_brightness,
                    "wake_on_touch": self._wake_on_touch,
                }, temp)
            os.replace(temp.name, STATE_FILE)
        except OSError:
            if decky is not None:
                decky.logger.exception("Could not save screen state")

    def _build_status(self) -> dict:
        brightness = _read_int(self._backlight / "brightness", 0)
        max_brightness = _read_int(self._backlight / "max_brightness", 4095)
        bl_power = _read_int(self._backlight / "bl_power", 0)
        actual_off = self._screen_off or (brightness == 0 and bl_power != 0)
        return {
            "screen_off": actual_off,
            "brightness": brightness,
            "max_brightness": max_brightness,
            "wake_on_touch": self._wake_on_touch,
        }

    def _emit_status(self) -> None:
        if decky is not None and hasattr(decky, "emit"):
            try:
                asyncio.create_task(decky.emit("screen_off_state", self._build_status()))
            except Exception:
                pass

    def _cancel_monitor(self) -> None:
        if self._cancel_w is not None:
            try:
                os.write(self._cancel_w, b"x")
            except OSError:
                pass
            try:
                os.close(self._cancel_w)
            except OSError:
                pass
            self._cancel_w = None

    def _turn_off_sync(self) -> None:
        current = _read_int(self._backlight / "brightness", 0)
        if current > 0:
            self._saved_brightness = current
            self._persist_state()
        _write_text(self._backlight / "brightness", "0")
        bl_power_path = self._backlight / "bl_power"
        if bl_power_path.exists():
            try:
                _write_text(bl_power_path, "4")
            except OSError:
                pass
        self._screen_off = True

    def _turn_on_sync(self) -> None:
        self._cancel_monitor()
        max_b = _read_int(self._backlight / "max_brightness", 4095)
        restore = self._saved_brightness if self._saved_brightness > 0 else max(1, max_b // 2)
        bl_power_path = self._backlight / "bl_power"
        if bl_power_path.exists():
            try:
                _write_text(bl_power_path, "0")
            except OSError:
                pass
        _write_text(self._backlight / "brightness", str(restore))
        self._screen_off = False

    async def _run_monitor(self) -> None:
        self._cancel_monitor()
        cancel_r, cancel_w = os.pipe()
        self._cancel_w = cancel_w
        try:
            woken = await asyncio.to_thread(
                _wait_for_input_sync, cancel_r, self._wake_on_touch
            )
            if woken and self._screen_off:
                self._turn_on_sync()
                self._emit_status()
        finally:
            try:
                os.close(cancel_r)
            except OSError:
                pass
            if self._cancel_w == cancel_w:
                try:
                    os.close(cancel_w)
                except OSError:
                    pass
                self._cancel_w = None

    async def _main(self) -> None:
        self._load_saved_state()
        # If the screen was left off from a prior crash/restart, restore it on boot/load.
        brightness = _read_int(self._backlight / "brightness", 1)
        bl_power = _read_int(self._backlight / "bl_power", 0)
        if brightness == 0 and bl_power != 0 and self._saved_brightness > 0:
            self._turn_on_sync()

    async def _unload(self) -> None:
        self._cancel_monitor()
        if self._monitor_task is not None and not self._monitor_task.done():
            self._monitor_task.cancel()
            try:
                await self._monitor_task
            except asyncio.CancelledError:
                pass
        if self._screen_off:
            self._turn_on_sync()

    async def get_status(self) -> dict:
        return self._build_status()

    async def set_screen_off(self, off: bool) -> dict:
        if off:
            if not self._screen_off:
                self._turn_off_sync()
            if self._monitor_task is None or self._monitor_task.done():
                self._monitor_task = asyncio.create_task(self._run_monitor())
        else:
            self._turn_on_sync()
        return self._build_status()

    async def set_wake_on_touch(self, enabled: bool) -> dict:
        self._wake_on_touch = bool(enabled)
        self._persist_state()
        return self._build_status()
