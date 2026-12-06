import time
import math
import atexit
import threading
import win32gui
import win32con
from pynput import keyboard, mouse
from PIL import Image, ImageDraw
import pystray

# 設定値
DOUBLE_TAP_INTERVAL = 0.4    # Alt連打の許容間隔（秒）
DOUBLE_CLICK_INTERVAL = 0.5  # ダブルクリックの許容間隔（秒）
DOUBLE_CLICK_DISTANCE = 10   # ダブルクリックの許容移動距離（px）
TRANSPARENT_ALPHA = 35       # 透過時の不透明度（0:完全透明 〜 255:不透明）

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


class DesktopPeekTrayApp:
    def __init__(self):
        self.is_transparent = False
        self.original_styles = {}
        self.lock = threading.Lock()
        self.anim_id = 0  # アニメーション中断判定用ID

        # Alt連打検知用
        self.alt_pressed = False
        self.last_alt_time = 0.0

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

    def _animate_fade_out(self, hwnds, current_anim_id):
        """別スレッドで不透明度を段階的に下げる"""
        step_interval = FADE_DURATION / FADE_STEPS

        for step in range(1, FADE_STEPS + 1):
            time.sleep(step_interval)
            with self.lock:
                # 途中で解除された場合は即座に中断
                if self.anim_id != current_anim_id or not self.is_transparent:
                    return

                progress = step / FADE_STEPS
                alpha = int(255 - (255 - TRANSPARENT_ALPHA) * progress)

                for hwnd in hwnds:
                    if win32gui.IsWindow(hwnd):
                        try:
                            win32gui.SetLayeredWindowAttributes(
                                hwnd, 0, alpha, win32con.LWA_ALPHA
                            )
                        except Exception:
                            pass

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
                        # 最初は不透明(255)のままスタイルだけ適用
                        win32gui.SetLayeredWindowAttributes(
                            hwnd, 0, 255, win32con.LWA_ALPHA
                        )
                        target_hwnds.append(hwnd)
                    except Exception:
                        pass

            win32gui.EnumWindows(enum_callback, None)
            self.is_transparent = True
            self.anim_id += 1
            current_id = self.anim_id
            self._update_tray_state()

        # フェード処理をバックグラウンドスレッドで開始
        threading.Thread(
            target=self._animate_fade_out,
            args=(target_hwnds, current_id),
            daemon=True,
        ).start()

    def restore_windows(self):
        with self.lock:
            if not self.is_transparent:
                return

            # 進行中のフェードアニメーションをキャンセル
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
            if self.is_transparent:
                self.last_alt_time = 0.0
                self.restore_windows()
            return

        if key in (keyboard.Key.alt_l, keyboard.Key.alt_r):
            if not self.alt_pressed:
                self.alt_pressed = True

                if self.is_transparent:
                    self.last_alt_time = 0.0
                    self.restore_windows()
                    return

                now = time.time()
                if now - self.last_alt_time <= DOUBLE_TAP_INTERVAL:
                    self.last_alt_time = 0.0
                    self.make_windows_transparent()
                else:
                    self.last_alt_time = now

    def on_key_release(self, key):
        if key in (keyboard.Key.alt_l, keyboard.Key.alt_r):
            self.alt_pressed = False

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
        self.ms_listener = mouse.Listener(on_click=self.on_mouse_click)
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
            name="DesktopPeek",
            icon=self.icon_normal,
            title="Desktop Peek (Alt×2で透過 / Alt・Escで解除)",
            menu=menu,
        )

        self.icon.run()


if __name__ == "__main__":
    app = DesktopPeekTrayApp()
    app.run()