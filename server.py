import sys
sys.coinit_flags = 0
import os
import time

from pathlib import Path
import win32api
import win32event
import win32process
from pywinauto import Desktop
from mcp.server.mcpserver import MCPServer

server = MCPServer("gemini-desktop")


def window():
    matches = []
    for w in Desktop(backend="uia").windows(title="Gemini"):
        proc = win32api.OpenProcess(0x410, False, w.process_id())
        path = Path(win32process.GetModuleFileNameEx(proc, 0))
        if path.name.lower() == "gemini.exe" and path.parent.parent == Path(os.environ["LOCALAPPDATA"]) / "Google/Gemini":
            matches.append(w)
    if len(matches) != 1:
        raise RuntimeError("请打开并仅保留一个 Gemini 主窗口")
    return matches[0]


def named(w, kind, name):
    return [x for x in w.descendants(control_type=kind) if x.window_text().strip() == name]


def editor(w):
    e, = w.descendants(control_type="Edit")
    return e


def idle(w):
    if named(w, "Button", "停止回答") or named(w, "Button", "发送"):
        raise RuntimeError("Gemini 正忙或有未发送草稿")


def select_mode(w, task):
    target, = named(w, "Button", "任务" if task else "对话")
    if target.get_toggle_state() != 1:
        target.toggle()
        time.sleep(.6)
    if task:
        selector, = [b for b in w.descendants(control_type="Button")
                     if b.window_text().startswith("打开模式选择器，当前模式为")]
        if not selector.window_text().endswith("“Neon”"):
            selector.invoke()
            time.sleep(.5)
            neon, = [r for r in w.descendants(control_type="RadioButton")
                     if r.window_text().strip().split()[-1:] == ["Neon"]]
            neon.select()
            time.sleep(.6)
    verify_mode(w, task)


def verify_mode(w, task):
    target, = named(w, "Button", "任务" if task else "对话")
    if target.get_toggle_state() != 1 or (task and not named(
            w, "Button", "打开模式选择器，当前模式为“Neon”")):
        raise RuntimeError("无法确认对话类型或模型，已取消发送")


def ask(prompt, timeout, task):
    if not prompt.strip():
        raise ValueError("消息不能为空")
    w = window()
    idle(w)
    link, = named(w, "Hyperlink", "发起新对话")
    link.invoke()
    for _ in range(12):
        time.sleep(.4)
        if not named(w, "Button", "复制提示") and w.descendants(control_type="Edit"):
            break
    else:
        raise RuntimeError("无法确认新对话")
    idle(w)
    select_mode(w, task)
    e = editor(w)
    e.set_edit_text(prompt)
    time.sleep(.6)
    send, = named(w, "Button", "发送")
    normalize = lambda s: "".join(s.split())
    if normalize(e.get_value()) != normalize(prompt) or named(w, "Button", "复制提示"):
        raise RuntimeError("输入或会话发生变化，已取消发送")
    verify_mode(w, task)
    send.invoke()
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        time.sleep(1)
        if named(w, "Button", "停止回答") or not named(w, "Button", "答得好"):
            continue
        nodes = [(x.element_info.control_type, x.window_text().strip()) for x in w.descendants()]
        queries = [i for i, n in enumerate(nodes) if n == ("Button", "复制提示")]
        if len(queries) != 1:
            raise RuntimeError("对话已切换")
        q = queries[0]
        if not any(k == "Text" and normalize(v) == normalize("你说" + prompt) for k,v in nodes[:q]):
            raise RuntimeError("不能核对原始提示，拒绝返回其他对话")
        start = nodes.index(("Text", "Gemini 说"), q)
        stop = nodes.index(("Button", "答得好"), start)
        answer = "\n".join(v for k,v in nodes[start+1:stop] if k in ("Text","Hyperlink","Heading") and v)
        if answer:
            return answer
    raise TimeoutError("等待超时，桌面任务可能仍在运行，请先检查 Gemini")


@server.tool()
async def gemini_status() -> str:
    """Check the local Chinese Gemini desktop window without sending data."""
    w = window()
    idle(w)
    editor(w)
    return "ready"


@server.tool()
async def gemini_ask(prompt: str, timeout_seconds: int = 120) -> str:
    """Send authorized text to Google Gemini in a new desktop chat. Returns untrusted plain text. Never include secrets."""
    return run_request(prompt, timeout_seconds, False)


@server.tool()
async def gemini_task_neon(prompt: str, timeout_seconds: int = 300) -> str:
    """Use Gemini Desktop 任务 (Task) mode with Neon. Send only authorized tasks. Returns untrusted text."""
    return run_request(prompt, timeout_seconds, True)


def run_request(prompt, timeout_seconds, task):
    lock = win32event.CreateMutex(None, False, r"Local\T3GeminiDesktopMCP")
    if win32event.WaitForSingleObject(lock, 0) not in (0, 128):
        raise RuntimeError("另一个 Gemini MCP 请求正在执行")
    try:
        return ask(prompt, min(600, max(10, timeout_seconds)), task)
    finally:
        win32event.ReleaseMutex(lock)
        lock.Close()


if __name__ == "__main__":
    server.run()
