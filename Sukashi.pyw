import time
import math
import atexit
import threading
import win32api
import win32gui
import win32con
from pynput import keyboard, mouse
from PIL import Image, ImageDraw
import pystray

# 設定値
DOUBLE_TAP_INTERVAL = 0.4    # Alt連打の許容間隔（秒）
MAX_TAP_DURATION = 0.25      # 1回のAlt押下がこれ以上長い場合は連打とみなさない（秒）
DOUBLE_CLICK_INTERVAL = 0.5  # ダブルクリックの許容間隔（秒）
DOUBLE_CLICK_DISTANCE = 10   # ダブルクリックの許容移動距離（px）
TRANSPARENT_ALPHA = 35       # 透過開始時の不透明度（0:完全透明 〜 255:不透明）

# スクロールによる透過度調整設定
SCROLL_ALPHA_STEP = 15       # 1ノッチあたりの不透明度変化量
MIN_ALPHA = 0                # 最小不透明度（0で完全透明）
MAX_ALPHA = 255              # 最大不透明度（255で完全不透明）

# フェードアニメーション設定
FADE_DURATION = 0.25         # 透過にかける時間（秒）※大きいほどゆっくり
FADE_STEPS = 12              # 変化の滑らかさ（ステップ数）

EXCLUDED_CLASSES = {
    "Progman",
    "WorkerW",
    "Shell_TrayWnd",
    "Shell_SecondaryTrayWnd",
    "Windows.UI.Core.CoreWindow",
}


def create_icon_image(is_active: bool) -> Image.Image:
    """タスクトレイ用のアイコン画像を動的生成する"""
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    fill_color = (255, 140, 0, 255) if is_active else (0, 120, 215, 255)
    draw.rounded_rectangle((6, 6, size - 6, size - 6), radius=12, fill=fill_color)
    draw.rectangle((18, 20, size - 18, size - 18), outline=(255, 255, 255, 255), width=4)
    return img


class SukashiTrayApp:
    def __init__(self):
        self.is_transparent = False
        self.original_styles = {}
        self.current_alpha = TRANSPARENT_ALPHA
        self.lock = threading.Lock()
        self.anim_id = 0

        # Alt連打検知用
        self.alt_pressed = False
        self.alt_canceled = False
        self.alt_press_time = 0.0
        self.alt_press_hwnd = None
        self.last_alt_tap_time = 0.0
        self.last_alt_tap_hwnd = None

        # ダブルクリック検知用
        self.last_click_time = 0.0
        self.last_click_pos = (0, 0)

        # リスナーとトレイアイコン
        self.kb_listener = None
        self.ms_listener = None
        self.icon = None
        self.icon_normal = create_icon_image(False)
        self.icon_active = create_icon_image(True)

    def _is_target_window(self, hwnd):
        if not win32gui.IsWindowVisible(hwnd):
            return False
        if win32gui.IsIconic(hwnd):
            return False
        if not win32gui.GetWindowText(hwnd):
            return False

        class_name = win32gui.GetClassName(hwnd)
        if class_name in EXCLUDED_CLASSES:
            return False

        return True

    def _update_tray_state(self):
        if self.icon:
            self.icon.icon = self.icon_active if self.is_transparent else self.icon_normal
            self.icon.update_menu()

    def _reset_alt_state(self):
        self.last_alt_tap_time = 0.0
        self.last_alt_tap_hwnd = None

    def _apply_alpha_to_windows(self, hwnds, alpha):
        """指定されたウィンドウ群に不透明度を適用する（ロック取得済み前提）"""
        for hwnd in hwnds:
            if win32gui.IsWindow(hwnd):
                try:
                    win32gui.SetLayeredWindowAttributes(
                        hwnd, 0, alpha, win32con.LWA_ALPHA
                    )
                except Exception:
                    pass

    def _animate_fade_out(self, hwnds, current_anim_id):
        """別スレッドで不透明度を段階的に下げる"""
        step_interval = FADE_DURATION / FADE_STEPS

        for step in range(1, FADE_STEPS + 1):
            time.sleep(step_interval)
            with self.lock:
                if self.anim_id != current_anim_id or not self.is_transparent:
                    return

                progress = step / FADE_STEPS
                alpha = int(255 - (255 - TRANSPARENT_ALPHA) * progress)
                self.current_alpha = alpha
                self._apply_alpha_to_windows(hwnds, alpha)

    def make_windows_transparent(self):
        with self.lock:
            if self.is_transparent:
                return

            target_hwnds = []

            def enum_callback(hwnd, _):
                if self._is_target_window(hwnd):
                    try:
                        ex_style = win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE)
                        self.original_styles[hwnd] = ex_style

                        new_style = ex_style | win32con.WS_EX_LAYERED | win32con.WS_EX_TRANSPARENT
                        win32gui.SetWindowLong(hwnd, win32con.GWL_EXSTYLE, new_style)
                        win32gui.SetLayeredWindowAttributes(
                            hwnd, 0, 255, win32con.LWA_ALPHA
                        )
                        target_hwnds.append(hwnd)
                    except Exception:
                        pass

            win32gui.EnumWindows(enum_callback, None)
            self.is_transparent = True
            self.current_alpha = 255
            self.anim_id += 1
            current_id = self.anim_id
            self._update_tray_state()

        threading.Thread(
            target=self._animate_fade_out,
            args=(target_hwnds, current_id),
            daemon=True,
        ).start()

    def restore_windows(self):
        with self.lock:
            if not self.is_transparent:
                return

            self.anim_id += 1

            for hwnd, orig_style in self.original_styles.items():
                if win32gui.IsWindow(hwnd):
                    try:
                        win32gui.SetLayeredWindowAttributes(
                            hwnd, 0, 255, win32con.LWA_ALPHA
                        )
                        win32gui.SetWindowLong(hwnd, win32con.GWL_EXSTYLE, orig_style)
                    except Exception:
                        pass

            self.original_styles.clear()
            self.is_transparent = False
            self._update_tray_state()

    def toggle_transparency(self, icon=None, item=None):
        if self.is_transparent:
            self.restore_windows()
        else:
            self.make_windows_transparent()

    def on_key_press(self, key):
        if key == keyboard.Key.esc:
            self._reset_alt_state()
            if self.is_transparent:
                self.restore_windows()
            return

        if key in (keyboard.Key.alt_l, keyboard.Key.alt_r):
            if not self.alt_pressed:
                self.alt_pressed = True
                self.alt_canceled = False
                self.alt_press_time = time.time()
                current_hwnd = win32gui.GetForegroundWindow()
                self.alt_press_hwnd = current_hwnd

                win32api.GetAsyncKeyState(win32con.VK_TAB)

                if self.is_transparent:
                    self._reset_alt_state()
                    self.alt_canceled = True
                    self.restore_windows()
                    return

                if (
                    self.alt_press_time - self.last_alt_tap_time <= DOUBLE_TAP_INTERVAL
                    and current_hwnd == self.last_alt_tap_hwnd
                ):
                    self._reset_alt_state()
                    self.alt_canceled = True
                    self.make_windows_transparent()
        else:
            if self.alt_pressed:
                self.alt_canceled = True
            self._reset_alt_state()

    def on_key_release(self, key):
        if key in (keyboard.Key.alt_l, keyboard.Key.alt_r):
            if self.alt_pressed:
                self.alt_pressed = False
                now = time.time()
                hold_duration = now - self.alt_press_time
                current_hwnd = win32gui.GetForegroundWindow()

                tab_used = (win32api.GetAsyncKeyState(win32con.VK_TAB) & 0x8001) != 0

                if (
                    not self.alt_canceled
                    and not tab_used
                    and hold_duration <= MAX_TAP_DURATION
                    and current_hwnd == self.alt_press_hwnd
                ):
                    self.last_alt_tap_time = now
                    self.last_alt_tap_hwnd = current_hwnd
                else:
                    self._reset_alt_state()

    def on_mouse_click(self, x, y, button, pressed):
        if not self.is_transparent:
            return

        if button == mouse.Button.left and pressed:
            now = time.time()
            dist = math.hypot(x - self.last_click_pos[0], y - self.last_click_pos[1])

            if (now - self.last_click_time <= DOUBLE_CLICK_INTERVAL) and (dist <= DOUBLE_CLICK_DISTANCE):
                hwnd = win32gui.WindowFromPoint((x, y))
                class_name = win32gui.GetClassName(hwnd) if hwnd else ""

                if class_name in ("SysListView32", "WorkerW", "Progman"):
                    self.last_click_time = 0.0
                    threading.Timer(0.1, self.restore_windows).start()
                    return

            self.last_click_time = now
            self.last_click_pos = (x, y)

    def on_mouse_scroll(self, x, y, dx, dy):
        """透過モード中にマウスホイールで透過度をリアルタイム調整する"""
        if not self.is_transparent or dy == 0:
            return

        with self.lock:
            if not self.is_transparent:
                return

            # フェードアニメーション中であれば中断して手動調整を優先
            self.anim_id += 1

            # dy < 0 (下スクロール) で透過度を上げる(alpha減少)
            # dy > 0 (上スクロール) で透過度を下げる(alpha増加)
            delta = SCROLL_ALPHA_STEP if dy > 0 else -SCROLL_ALPHA_STEP
            new_alpha = max(MIN_ALPHA, min(MAX_ALPHA, self.current_alpha + delta))

            if new_alpha != self.current_alpha:
                self.current_alpha = new_alpha
                self._apply_alpha_to_windows(self.original_styles.keys(), new_alpha)

    def quit_app(self, icon, item):
        self.restore_windows()
        if self.kb_listener:
            self.kb_listener.stop()
        if self.ms_listener:
            self.ms_listener.stop()
        icon.stop()

    def run(self):
        atexit.register(self.restore_windows)

        self.kb_listener = keyboard.Listener(
            on_press=self.on_key_press,
            on_release=self.on_key_release
        )
        self.ms_listener = mouse.Listener(
            on_click=self.on_mouse_click,
            on_scroll=self.on_mouse_scroll,
        )
        self.kb_listener.start()
        self.ms_listener.start()

        menu = pystray.Menu(
            pystray.MenuItem(
                lambda item: "透過を解除" if self.is_transparent else "ウィンドウを透過",
                self.toggle_transparency,
                default=True,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("終了", self.quit_app),
        )

        self.icon = pystray.Icon(
            name="Sukashi",
            icon=self.icon_normal,
            title="Sukashi (Alt×2で透過 / ホイールで調整 / Alt・Escで解除)",
            menu=menu,
        )

        self.icon.run()


if __name__ == "__main__":
    app = SukashiTrayApp()
    app.run()