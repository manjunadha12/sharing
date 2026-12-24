"""Permission-guarded OS mouse, keyboard, and clipboard controller (Student side only).

Never bypasses UAC or Windows protected desktop restrictions.
Includes emergency stop check and strict consent guard before dispatching ANY OS event.
"""

from __future__ import annotations

import logging
import subprocess
import sys
from typing import Callable

logger = logging.getLogger("studio.input")

try:
    import pyperclip
except Exception:
    pyperclip = None


class RemoteInputController:
    def __init__(self, is_allowed: Callable[[], bool], monitor_rect_provider: Callable[[int], tuple[int, int, int, int]]) -> None:
        self._is_allowed = is_allowed
        self._monitor_rect = monitor_rect_provider
        self._mouse = None
        self._keyboard = None
        self._key_map = {}
        self._btn_map = {}
        self._init_controllers()

    def _init_controllers(self) -> None:
        try:
            from pynput.keyboard import Controller as KbCtrl, Key
            from pynput.mouse import Button, Controller as MouseCtrl

            self._mouse = MouseCtrl()
            self._keyboard = KbCtrl()
            self._btn_map = {
                "left": Button.left,
                "right": Button.right,
                "middle": Button.middle,
            }
            self._key_map = {
                "Return": Key.enter,
                "Enter": Key.enter,
                "Backspace": Key.backspace,
                "Tab": Key.tab,
                "Space": Key.space,
                "Escape": Key.esc,
                "Delete": Key.delete,
                "Home": Key.home,
                "End": Key.end,
                "PageUp": Key.page_up,
                "PageDown": Key.page_down,
                "Left": Key.left,
                "Right": Key.right,
                "Up": Key.up,
                "Down": Key.down,
                "Shift": Key.shift,
                "Control": Key.ctrl,
                "Alt": Key.alt,
                "Meta": Key.cmd,
                "F1": Key.f1,
                "F2": Key.f2,
                "F3": Key.f3,
                "F4": Key.f4,
                "F5": Key.f5,
                "F6": Key.f6,
                "F7": Key.f7,
                "F8": Key.f8,
                "F9": Key.f9,
                "F10": Key.f10,
                "F11": Key.f11,
                "F12": Key.f12,
            }
        except Exception as exc:
            logger.warning("pynput unavailable (%s); falling back to pyautogui if available.", exc)

    def _to_abs(self, nx: float, ny: float, monitor_index: int = 1) -> tuple[int, int]:
        left, top, width, height = self._monitor_rect(monitor_index)
        nx = max(0.0, min(1.0, float(nx)))
        ny = max(0.0, min(1.0, float(ny)))
        return int(left + nx * max(1, width - 1)), int(top + ny * max(1, height - 1))

    def handle_event(self, event: dict) -> bool:
        """Apply an incoming remote input event ONLY if student explicitly allows control right now."""
        if not self._is_allowed():
            logger.debug("Ignored input event because remote control is disabled or paused.")
            return False

        action = event.get("action", "")
        monitor_idx = int(event.get("monitor", 1))

        try:
            if self._mouse is None or self._keyboard is None:
                return self._handle_pyautogui(event, monitor_idx)

            if action == "move":
                x, y = self._to_abs(event.get("x", 0), event.get("y", 0), monitor_idx)
                self._mouse.position = (x, y)
            elif action == "press":
                x, y = self._to_abs(event.get("x", 0), event.get("y", 0), monitor_idx)
                self._mouse.position = (x, y)
                btn = self._btn_map.get(event.get("button", "left"), self._btn_map["left"])
                self._mouse.press(btn)
            elif action == "release":
                x, y = self._to_abs(event.get("x", 0), event.get("y", 0), monitor_idx)
                self._mouse.position = (x, y)
                btn = self._btn_map.get(event.get("button", "left"), self._btn_map["left"])
                self._mouse.release(btn)
            elif action == "click":
                x, y = self._to_abs(event.get("x", 0), event.get("y", 0), monitor_idx)
                self._mouse.position = (x, y)
                btn = self._btn_map.get(event.get("button", "left"), self._btn_map["left"])
                self._mouse.click(btn, int(event.get("count", 1)))
            elif action == "scroll":
                dx = float(event.get("dx", 0))
                dy = float(event.get("dy", 0))
                self._mouse.scroll(dx, dy)
            elif action == "key_press":
                self._apply_key(event, press=True)
            elif action == "key_release":
                self._apply_key(event, press=False)
            elif action == "text":
                txt = str(event.get("text", ""))
                if txt:
                    self._keyboard.type(txt)
            elif action == "clipboard_paste":
                txt = str(event.get("text", ""))
                if pyperclip is not None:
                    pyperclip.copy(txt)
                from pynput.keyboard import Key
                with self._keyboard.pressed(Key.ctrl):
                    self._keyboard.press("v")
                    self._keyboard.release("v")
            elif action == "hotkey":
                combo = event.get("keys", [])
                self._send_hotkey(combo)
            elif action == "open_vscode":
                # Convenient safe launcher for teaching
                cmd = "code" if sys.platform != "win32" else "code.cmd"
                try:
                    subprocess.Popen([cmd], shell=False)
                except Exception:
                    subprocess.Popen(["code"], shell=(sys.platform == "win32"))
            return True
        except Exception as exc:
            logger.warning("Failed to dispatch input event %s: %s", action, exc)
            return False

    def _apply_key(self, event: dict, press: bool) -> None:
        key_name = event.get("key", "")
        target = self._key_map.get(key_name)
        if target is None:
            text = event.get("text", "")
            if text and len(text) == 1:
                target = text
            elif len(key_name) == 1:
                target = key_name
        if target is None:
            return
        mods = event.get("modifiers", [])
        if press:
            held = [self._key_map[m] for m in mods if m in self._key_map]
            for m in held:
                self._keyboard.press(m)
            try:
                self._keyboard.press(target)
                self._keyboard.release(target)
            finally:
                for m in reversed(held):
                    self._keyboard.release(m)

    def _send_hotkey(self, combo: list[str]) -> None:
        resolved = [self._key_map.get(k, k.lower() if len(k) == 1 else k) for k in combo]
        for k in resolved[:-1]:
            self._keyboard.press(k)
        try:
            last = resolved[-1]
            self._keyboard.press(last)
            self._keyboard.release(last)
        finally:
            for k in reversed(resolved[:-1]):
                self._keyboard.release(k)

    def _handle_pyautogui(self, event: dict, monitor_idx: int) -> bool:
        import pyautogui
        pyautogui.FAILSAFE = False
        action = event.get("action", "")
        if action == "move":
            x, y = self._to_abs(event.get("x", 0), event.get("y", 0), monitor_idx)
            pyautogui.moveTo(x, y)
        elif action == "click":
            x, y = self._to_abs(event.get("x", 0), event.get("y", 0), monitor_idx)
            pyautogui.click(x, y, clicks=int(event.get("count", 1)), button=event.get("button", "left"))
        elif action == "press":
            x, y = self._to_abs(event.get("x", 0), event.get("y", 0), monitor_idx)
            pyautogui.mouseDown(x, y, button=event.get("button", "left"))
        elif action == "release":
            x, y = self._to_abs(event.get("x", 0), event.get("y", 0), monitor_idx)
            pyautogui.mouseUp(x, y, button=event.get("button", "left"))
        elif action == "scroll":
            pyautogui.scroll(int(float(event.get("dy", 0)) * 120))
        elif action == "text":
            pyautogui.write(str(event.get("text", "")))
        return True
