import ctypes
import ctypes.wintypes as wt
import datetime
import json
import os
import sys
import threading
import time

import pystray
from pystray._win32 import Icon as Win32Icon
from PIL import Image, ImageDraw

APP_TITLE = "スクリーンツール"
MUTEX_NAME = "Local\\ScreenTool_TrayApp"
ICON_FILE = "icon.png"

POSITIONS = ("left", "right", "top", "bottom")

DEFAULT_CONFIG = {
    "screenshot_dir": "",
    "file_name_format": "Screenshot_%Y%m%d_%H%M%S_{ms}.png",
    "layouts": [
        {"name": "左右", "monitor2": "left"},
        {"name": "上下", "monitor2": "top"},
    ],
    "resolutions": [
        {"width": 1920, "height": 1200},
        {"width": 1280, "height": 720},
    ],
    "current_layout": "左右",
    "current_resolution": "1920x1200",
}

HOTKEY_POLL_SEC = 0.02   # キー監視間隔
WATCH_POLL_SEC = 1.0     # 設定ファイル・モニター数の監視間隔


# =====================================================================
# パス
# =====================================================================
def app_dir():
    # exe 化した場合は __file__ が一時展開フォルダーを指すため sys.executable を使う
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def bundle_dir():
    # exe に埋め込んだファイルの展開先
    return getattr(sys, "_MEIPASS", app_dir())


CONFIG_PATH = os.path.join(app_dir(), "config.json")


# =====================================================================
# Win32 API
# =====================================================================
user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")

VK_MENU = 0x12
VK_SNAPSHOT = 0x2C
SRCCOPY = 0x00CC0020
CAPTUREBLT = 0x40000000
DIB_RGB_COLORS = 0
BI_RGB = 0
ERROR_ALREADY_EXISTS = 183
CSIDL_MYPICTURES = 0x0027
DWMWA_EXTENDED_FRAME_BOUNDS = 9
WM_LBUTTONUP = 0x0202
WM_RBUTTONUP = 0x0205

DISPLAY_DEVICE_ATTACHED_TO_DESKTOP = 0x00000001
DISPLAY_DEVICE_PRIMARY_DEVICE = 0x00000004
ENUM_CURRENT_SETTINGS = -1
DM_POSITION = 0x00000020
DM_PELSWIDTH = 0x00080000
DM_PELSHEIGHT = 0x00100000
CDS_UPDATEREGISTRY = 0x00000001
CDS_NORESET = 0x10000000


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wt.DWORD),
        ("biWidth", wt.LONG),
        ("biHeight", wt.LONG),
        ("biPlanes", wt.WORD),
        ("biBitCount", wt.WORD),
        ("biCompression", wt.DWORD),
        ("biSizeImage", wt.DWORD),
        ("biXPelsPerMeter", wt.LONG),
        ("biYPelsPerMeter", wt.LONG),
        ("biClrUsed", wt.DWORD),
        ("biClrImportant", wt.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [
        ("bmiHeader", BITMAPINFOHEADER),
        ("bmiColors", wt.DWORD * 3),
    ]


class DISPLAY_DEVICEW(ctypes.Structure):
    _fields_ = [
        ("cb", wt.DWORD),
        ("DeviceName", wt.WCHAR * 32),
        ("DeviceString", wt.WCHAR * 128),
        ("StateFlags", wt.DWORD),
        ("DeviceID", wt.WCHAR * 128),
        ("DeviceKey", wt.WCHAR * 128),
    ]


class DEVMODEW(ctypes.Structure):
    # ディスプレイ用（プリンター用の共用体部分を表示用フィールドで定義）
    _fields_ = [
        ("dmDeviceName", wt.WCHAR * 32),
        ("dmSpecVersion", wt.WORD),
        ("dmDriverVersion", wt.WORD),
        ("dmSize", wt.WORD),
        ("dmDriverExtra", wt.WORD),
        ("dmFields", wt.DWORD),
        ("dmPositionX", wt.LONG),
        ("dmPositionY", wt.LONG),
        ("dmDisplayOrientation", wt.DWORD),
        ("dmDisplayFixedOutput", wt.DWORD),
        ("dmColor", ctypes.c_short),
        ("dmDuplex", ctypes.c_short),
        ("dmYResolution", ctypes.c_short),
        ("dmTTOption", ctypes.c_short),
        ("dmCollate", ctypes.c_short),
        ("dmFormName", wt.WCHAR * 32),
        ("dmLogPixels", wt.WORD),
        ("dmBitsPerPel", wt.DWORD),
        ("dmPelsWidth", wt.DWORD),
        ("dmPelsHeight", wt.DWORD),
        ("dmDisplayFlags", wt.DWORD),
        ("dmDisplayFrequency", wt.DWORD),
        ("dmICMMethod", wt.DWORD),
        ("dmICMIntent", wt.DWORD),
        ("dmMediaType", wt.DWORD),
        ("dmDitherType", wt.DWORD),
        ("dmReserved1", wt.DWORD),
        ("dmReserved2", wt.DWORD),
        ("dmPanningWidth", wt.DWORD),
        ("dmPanningHeight", wt.DWORD),
    ]


user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.GetForegroundWindow.restype = wt.HWND
user32.IsIconic.argtypes = [wt.HWND]
user32.IsIconic.restype = wt.BOOL
user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
user32.GetWindowRect.restype = wt.BOOL
user32.GetDC.argtypes = [wt.HWND]
user32.GetDC.restype = wt.HDC
user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
user32.EnumDisplayDevicesW.argtypes = [wt.LPCWSTR, wt.DWORD, ctypes.POINTER(DISPLAY_DEVICEW), wt.DWORD]
user32.EnumDisplayDevicesW.restype = wt.BOOL
user32.EnumDisplaySettingsW.argtypes = [wt.LPCWSTR, wt.DWORD, ctypes.POINTER(DEVMODEW)]
user32.EnumDisplaySettingsW.restype = wt.BOOL
user32.ChangeDisplaySettingsExW.argtypes = [wt.LPCWSTR, ctypes.POINTER(DEVMODEW), wt.HWND, wt.DWORD, ctypes.c_void_p]
user32.ChangeDisplaySettingsExW.restype = ctypes.c_long

gdi32.CreateCompatibleDC.argtypes = [wt.HDC]
gdi32.CreateCompatibleDC.restype = wt.HDC
gdi32.CreateCompatibleBitmap.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int]
gdi32.CreateCompatibleBitmap.restype = wt.HBITMAP
gdi32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
gdi32.SelectObject.restype = wt.HGDIOBJ
gdi32.BitBlt.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                         wt.HDC, ctypes.c_int, ctypes.c_int, wt.DWORD]
gdi32.BitBlt.restype = wt.BOOL
gdi32.GetDIBits.argtypes = [wt.HDC, wt.HBITMAP, wt.UINT, wt.UINT, ctypes.c_void_p,
                            ctypes.POINTER(BITMAPINFO), wt.UINT]
gdi32.GetDIBits.restype = ctypes.c_int
gdi32.DeleteObject.argtypes = [wt.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wt.HDC]

dwmapi.DwmGetWindowAttribute.argtypes = [wt.HWND, wt.DWORD, ctypes.c_void_p, wt.DWORD]
dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long

kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR]
kernel32.CreateMutexW.restype = wt.HANDLE


def set_dpi_aware():
    # 高DPI環境で座標と実ピクセルを一致させる
    try:
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):  # PER_MONITOR_AWARE_V2
            return
    except Exception:
        pass
    try:
        ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass


# =====================================================================
# 設定ファイル
# =====================================================================
def res_key(width, height):
    return f"{width}x{height}"


def parse_res_key(text):
    w, h = str(text).lower().replace("×", "x").replace(" ", "").split("x")
    return int(w), int(h)


def deep_copy(obj):
    return json.loads(json.dumps(obj))


class Config:
    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()
        self.data = deep_copy(DEFAULT_CONFIG)
        self.mtime = None
        self.load()

    def _normalize(self, raw):
        data = deep_copy(DEFAULT_CONFIG)
        if not isinstance(raw, dict):
            return data

        for key in ("screenshot_dir", "file_name_format"):
            if isinstance(raw.get(key), str):
                data[key] = raw[key]
        if not data["file_name_format"].strip():
            data["file_name_format"] = DEFAULT_CONFIG["file_name_format"]

        # 配置の一覧（不正な項目は無視）
        layouts = []
        raw_layouts = raw.get("layouts")
        for item in raw_layouts if isinstance(raw_layouts, list) else []:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name", "")).strip()
            pos = str(item.get("monitor2", "")).strip().lower()
            if not name or pos not in POSITIONS:
                continue
            if any(x["name"] == name for x in layouts):
                continue
            layouts.append({"name": name, "monitor2": pos})
        if layouts:
            data["layouts"] = layouts

        # 解像度の一覧（不正な項目は無視）
        resolutions = []
        raw_resolutions = raw.get("resolutions")
        for item in raw_resolutions if isinstance(raw_resolutions, list) else []:
            try:
                w, h = int(item["width"]), int(item["height"])
            except Exception:
                continue
            if w <= 0 or h <= 0:
                continue
            if any(x["width"] == w and x["height"] == h for x in resolutions):
                continue
            resolutions.append({"width": w, "height": h})
        if resolutions:
            data["resolutions"] = resolutions

        # 現在の配置
        names = [x["name"] for x in data["layouts"]]
        current_layout = raw.get("current_layout")
        data["current_layout"] = current_layout if current_layout in names else names[0]

        # 現在の解像度
        keys = [res_key(x["width"], x["height"]) for x in data["resolutions"]]
        try:
            current_res = res_key(*parse_res_key(raw.get("current_resolution")))
        except Exception:
            current_res = None
        data["current_resolution"] = current_res if current_res in keys else keys[0]
        return data

    def load(self):
        with self.lock:
            if not os.path.exists(self.path):
                self._write()
                return
            try:
                with open(self.path, "r", encoding="utf-8-sig") as f:
                    raw = json.load(f)
                self.data = self._normalize(raw)
            except Exception:
                pass
            self.mtime = self._get_mtime()

    def _write(self):
        try:
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)
        except Exception:
            pass
        self.mtime = self._get_mtime()

    def _get_mtime(self):
        try:
            return os.path.getmtime(self.path)
        except OSError:
            return None

    def is_modified(self):
        return self._get_mtime() != self.mtime

    def get(self, key):
        with self.lock:
            return deep_copy(self.data[key])

    def set(self, key, value):
        with self.lock:
            self.data[key] = value
            self._write()

    def current_monitor2_position(self):
        with self.lock:
            for item in self.data["layouts"]:
                if item["name"] == self.data["current_layout"]:
                    return item["monitor2"]
            return self.data["layouts"][0]["monitor2"]


def get_pictures_dir():
    buf = ctypes.create_unicode_buffer(260)
    shell32.SHGetFolderPathW(None, CSIDL_MYPICTURES, None, 0, buf)
    return buf.value or os.path.join(os.path.expanduser("~"), "Pictures")


def get_save_dir(config):
    path = config.get("screenshot_dir").strip()
    if not path:
        path = os.path.join(get_pictures_dir(), "Screenshots")
    path = os.path.expandvars(os.path.expanduser(path))
    os.makedirs(path, exist_ok=True)
    return path


def build_file_name(config):
    now = datetime.datetime.now()
    fmt = config.get("file_name_format").replace("{ms}", "%03d" % (now.microsecond // 1000))
    name = now.strftime(fmt)
    if not name.lower().endswith(".png"):
        name += ".png"
    return name


# =====================================================================
# 機能1: スクリーンショット
# =====================================================================
def get_window_rect(hwnd):
    # 見えない枠を除いた見た目どおりの範囲を取得
    rect = wt.RECT()
    hr = dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_EXTENDED_FRAME_BOUNDS,
                                      ctypes.byref(rect), ctypes.sizeof(rect))
    if hr == 0:
        return rect
    if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return rect
    return None


def capture_image(left, top, width, height):
    screen_dc = user32.GetDC(None)
    mem_dc = gdi32.CreateCompatibleDC(screen_dc)
    bmp = gdi32.CreateCompatibleBitmap(screen_dc, width, height)
    old = gdi32.SelectObject(mem_dc, bmp)
    try:
        gdi32.BitBlt(mem_dc, 0, 0, width, height, screen_dc, left, top, SRCCOPY | CAPTUREBLT)

        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = width
        bmi.bmiHeader.biHeight = -height  # トップダウン
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = BI_RGB

        buf = ctypes.create_string_buffer(width * height * 4)
        gdi32.GetDIBits(mem_dc, bmp, 0, height, buf, ctypes.byref(bmi), DIB_RGB_COLORS)
        return Image.frombuffer("RGB", (width, height), buf.raw, "raw", "BGRX", 0, 1)
    finally:
        gdi32.SelectObject(mem_dc, old)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mem_dc)
        user32.ReleaseDC(None, screen_dc)


def take_screenshot(config):
    hwnd = user32.GetForegroundWindow()
    if not hwnd or user32.IsIconic(hwnd):
        return
    rect = get_window_rect(hwnd)
    if rect is None:
        return
    width = rect.right - rect.left
    height = rect.bottom - rect.top
    if width <= 0 or height <= 0:
        return

    image = capture_image(rect.left, rect.top, width, height)
    path = os.path.join(get_save_dir(config), build_file_name(config))
    image.save(path, "PNG")


def hotkey_loop(config, stop_event):
    was_pressed = False
    while not stop_event.is_set():
        alt = (user32.GetAsyncKeyState(VK_MENU) & 0x8000) != 0
        prsc = (user32.GetAsyncKeyState(VK_SNAPSHOT) & 0x8000) != 0
        if alt and prsc:
            if not was_pressed:
                was_pressed = True
                try:
                    take_screenshot(config)
                except Exception:
                    pass
        else:
            was_pressed = False
        time.sleep(HOTKEY_POLL_SEC)


# =====================================================================
# 機能2・3: モニター配置と解像度
# =====================================================================
def get_monitors():
    """デスクトップに接続中のモニターを (デバイス名, プライマリか, DEVMODEW) で返す"""
    monitors = []
    i = 0
    while True:
        dd = DISPLAY_DEVICEW()
        dd.cb = ctypes.sizeof(dd)
        if not user32.EnumDisplayDevicesW(None, i, ctypes.byref(dd), 0):
            break
        i += 1
        if not dd.StateFlags & DISPLAY_DEVICE_ATTACHED_TO_DESKTOP:
            continue
        dm = DEVMODEW()
        dm.dmSize = ctypes.sizeof(dm)
        if not user32.EnumDisplaySettingsW(dd.DeviceName, ENUM_CURRENT_SETTINGS, ctypes.byref(dm)):
            continue
        primary = bool(dd.StateFlags & DISPLAY_DEVICE_PRIMARY_DEVICE)
        monitors.append((dd.DeviceName, primary, dm))
    return monitors


def is_mode_supported(device_name, width, height):
    i = 0
    while True:
        dm = DEVMODEW()
        dm.dmSize = ctypes.sizeof(dm)
        if not user32.EnumDisplaySettingsW(device_name, i, ctypes.byref(dm)):
            return False
        if dm.dmPelsWidth == width and dm.dmPelsHeight == height:
            return True
        i += 1


_display_lock = threading.Lock()


def apply_display_settings(config):
    """モニター1の解像度と、デュアルディスプレイ時のモニター2の位置を適用"""
    with _display_lock:
        monitors = get_monitors()
        primary = next((m for m in monitors if m[1]), None)
        if primary is None:
            return

        name1, _, dm1 = primary
        target_w, target_h = parse_res_key(config.get("current_resolution"))
        if not is_mode_supported(name1, target_w, target_h):
            # 対応していない解像度は変更しない
            target_w, target_h = dm1.dmPelsWidth, dm1.dmPelsHeight

        changes = []

        # モニター1: 解像度
        if (dm1.dmPelsWidth, dm1.dmPelsHeight) != (target_w, target_h):
            dm1.dmPelsWidth = target_w
            dm1.dmPelsHeight = target_h
            dm1.dmPositionX = 0
            dm1.dmPositionY = 0
            dm1.dmFields = DM_PELSWIDTH | DM_PELSHEIGHT | DM_POSITION
            changes.append((name1, dm1))

        # モニター2: 配置（2台のときのみ）
        if len(monitors) == 2:
            name2, _, dm2 = next(m for m in monitors if not m[1])
            w2, h2 = int(dm2.dmPelsWidth), int(dm2.dmPelsHeight)
            pos = config.current_monitor2_position()
            if pos == "left":
                x, y = -w2, 0
            elif pos == "right":
                x, y = int(target_w), 0
            elif pos == "top":
                x, y = 0, -h2
            else:  # bottom
                x, y = 0, int(target_h)
            if (dm2.dmPositionX, dm2.dmPositionY) != (x, y):
                dm2.dmPositionX = x
                dm2.dmPositionY = y
                dm2.dmFields = DM_POSITION
                changes.append((name2, dm2))

        if not changes:
            return

        for name, dm in changes:
            user32.ChangeDisplaySettingsExW(
                name, ctypes.byref(dm), None, CDS_UPDATEREGISTRY | CDS_NORESET, None)
        user32.ChangeDisplaySettingsExW(None, None, None, 0, None)


def safe_apply_display(config):
    try:
        apply_display_settings(config)
    except Exception:
        pass


def display_state(config):
    return (config.current_monitor2_position(), config.get("current_resolution"))


def watch_loop(config, icon, stop_event):
    """設定ファイルの変更とモニター数の変化を監視"""
    prev_count = len(get_monitors())
    while not stop_event.wait(WATCH_POLL_SEC):
        try:
            if config.is_modified():
                before = display_state(config)
                config.load()
                if display_state(config) != before:
                    safe_apply_display(config)
                refresh_menu(icon, config)

            count = len(get_monitors())
            if count != prev_count:
                if count == 2:
                    # デュアルディスプレイを検出したら配置を適用
                    time.sleep(2)  # 接続直後の安定待ち
                    safe_apply_display(config)
                prev_count = count
        except Exception:
            pass


# =====================================================================
# トレイアイコン
# =====================================================================
class TrayIcon(Win32Icon):
    """左クリックでも右クリックと同じメニューを表示する"""

    def _on_notify(self, wparam, lparam):
        if lparam == WM_LBUTTONUP:
            lparam = WM_RBUTTONUP
        return super()._on_notify(wparam, lparam)


def create_default_icon():
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((4, 10, 60, 54), radius=8, fill=(40, 120, 220, 255))
    d.rectangle((22, 4, 42, 12), fill=(40, 120, 220, 255))
    d.ellipse((20, 18, 44, 42), fill=(255, 255, 255, 255))
    d.ellipse((26, 24, 38, 36), fill=(40, 120, 220, 255))
    return img


def load_icon_image():
    # 1. exe / py と同じフォルダー  2. exe に埋め込んだファイル  3. デフォルト
    candidates = [os.path.join(app_dir(), ICON_FILE)]
    embedded = os.path.join(bundle_dir(), ICON_FILE)
    if embedded not in candidates:
        candidates.append(embedded)
    for path in candidates:
        if not os.path.exists(path):
            continue
        try:
            with Image.open(path) as img:
                return img.convert("RGBA")
        except Exception:
            pass
    return create_default_icon()


def build_menu(config):
    def do_nothing(icon, item):
        pass

    def set_layout(name):
        def handler(icon, item):
            config.set("current_layout", name)
            safe_apply_display(config)
            icon.update_menu()
        return handler

    def set_resolution(key):
        def handler(icon, item):
            config.set("current_resolution", key)
            safe_apply_display(config)
            icon.update_menu()
        return handler

    def open_save_dir(icon, item):
        try:
            os.startfile(get_save_dir(config))
        except Exception:
            pass

    def open_config(icon, item):
        try:
            os.startfile(CONFIG_PATH)
        except Exception:
            pass

    def exit_app(icon, item):
        icon.stop()

    layout_items = [
        pystray.MenuItem(
            x["name"], set_layout(x["name"]),
            checked=lambda item, n=x["name"]: config.get("current_layout") == n, radio=True)
        for x in config.get("layouts")
    ]
    resolution_items = []
    for x in config.get("resolutions"):
        key = res_key(x["width"], x["height"])
        resolution_items.append(pystray.MenuItem(
            f'{x["width"]}×{x["height"]}', set_resolution(key),
            checked=lambda item, k=key: config.get("current_resolution") == k, radio=True))

    return pystray.Menu(
        # 操作方法の表示用。選択しても何も起こらない
        pystray.MenuItem("ウィンドウ画像保存", pystray.Menu(
            pystray.MenuItem("Alt+PrintScreenです", do_nothing),
        )),
        pystray.MenuItem("モニター配置", pystray.Menu(*layout_items)),
        pystray.MenuItem("モニター1の解像度", pystray.Menu(*resolution_items)),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("画像保存フォルダーを開く", open_save_dir),
        pystray.MenuItem("設定ファイルを開く", open_config),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("終了", exit_app),
    )


def refresh_menu(icon, config):
    # 設定ファイルの選択肢が変わった場合に備えてメニューを作り直す
    icon.menu = build_menu(config)
    icon.update_menu()


# =====================================================================
# メイン
# =====================================================================
def main():
    # 多重起動防止
    mutex = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        sys.exit(0)

    set_dpi_aware()

    config = Config(CONFIG_PATH)

    # 起動時に設定を適用
    safe_apply_display(config)

    icon = TrayIcon("screen_tool", load_icon_image(), APP_TITLE, menu=build_menu(config))

    stop_event = threading.Event()
    threading.Thread(target=hotkey_loop, args=(config, stop_event), daemon=True).start()
    threading.Thread(target=watch_loop, args=(config, icon, stop_event), daemon=True).start()

    try:
        icon.run()
    finally:
        stop_event.set()
        del mutex


if __name__ == "__main__":
    main()
