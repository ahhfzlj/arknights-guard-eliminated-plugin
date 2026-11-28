from __future__ import annotations

import ast
from pathlib import Path

FORBIDDEN_ATTR_CALLS = {
    "post_click",
    "post_swipe",
    "post_touch",
    "post_touch_down",
    "post_touch_move",
    "post_touch_up",
    "post_key",
    "post_click_key",
    "post_press_key",
    "post_key_down",
    "post_key_up",
    "post_input_text",
    "post_relative_move",
    "post_scroll",
    "post_shell",
    "post_start_app",
    "post_stop_app",
    "SetWindowsHookEx",
    "SetWindowsHookExA",
    "SetWindowsHookExW",
    "ReadProcessMemory",
    "WriteProcessMemory",
    "OpenProcess",
    "SendInput",
    "mouse_event",
    "keybd_event",
}

FORBIDDEN_IMPORTS = {"keyboard", "pynput", "pyautogui", "pydirectinput"}


def _iter_source_files() -> list[Path]:
    root = Path(__file__).resolve().parent.parent
    files = list((root / "src").rglob("*.py"))
    main_py = root / "main.py"
    if main_py.exists():
        files.append(main_py)
    return files


def test_no_forbidden_input_hook_or_memory_apis():
    files = _iter_source_files()
    assert len(files) >= 1
    violations: list[str] = []

    for path in files:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    if top in FORBIDDEN_IMPORTS:
                        violations.append(f"{path}:{node.lineno} forbidden import {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    top = node.module.split(".")[0]
                    if top in FORBIDDEN_IMPORTS:
                        violations.append(f"{path}:{node.lineno} forbidden from-import {node.module}")
            elif isinstance(node, ast.Attribute):
                if node.attr in FORBIDDEN_ATTR_CALLS:
                    violations.append(f"{path}:{node.lineno} forbidden attribute {node.attr}")
            elif isinstance(node, ast.Name):
                if node.id in FORBIDDEN_ATTR_CALLS:
                    violations.append(f"{path}:{node.lineno} forbidden name {node.id}")

    assert not violations, "Read-only safety violations detected:\n" + "\n".join(violations)
