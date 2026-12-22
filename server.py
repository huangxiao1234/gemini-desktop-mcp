import sys
sys.coinit_flags = 0
import os
import asyncio
import hashlib
from contextlib import contextmanager
import json
import re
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


def restore_window():
    w = window()
    if w.is_minimized():
        try:
            w.restore()
        except Exception as exc:
            raise RuntimeError("无法恢复 Gemini Desktop 窗口，请手动还原窗口后重试") from exc
        time.sleep(2.0)
        w = window()
        if w.is_minimized():
            raise RuntimeError("无法恢复 Gemini Desktop 窗口，请手动还原窗口后重试")
    return w


def named(w, kind, name):
    return [x for x in w.descendants(control_type=kind) if x.window_text().strip() == name]


def _lookup_error(label, count):
    return RuntimeError(
        f"未找到唯一的{label}（实际找到 {count} 个）。请确认 Gemini Desktop 窗口已恢复且页面已加载后重试。")


def one(items, label):
    items = list(items)
    if len(items) != 1:
        raise _lookup_error(label, len(items))
    return items[0]


def wait_one(produce, label, timeout=6.0, interval=0.2, cancel=None):
    deadline = time.monotonic() + timeout
    while True:
        items = list(produce())
        if len(items) == 1:
            return items[0]
        if cancel and cancel.is_set():
            raise RuntimeError("Cancelled")
        if time.monotonic() >= deadline:
            raise _lookup_error(label, len(items))
        time.sleep(interval)


def workspace_has_content(root):
    try:
        root = Path(root)
        return root.is_dir() and any(root.iterdir())
    except OSError:
        return False


def should_attach_workspace(root):
    root = Path(root)
    if not workspace_has_content(root):
        return False
    t3_home = os.environ.get("T3CODE_HOME", "").strip()
    if t3_home:
        try:
            scratch = (Path(t3_home) / "scratch").resolve()
            resolved = root.resolve()
            if resolved == scratch or scratch in resolved.parents:
                return False
        except OSError:
            pass
    return True


def editor(w, cancel=None):
    return wait_one(lambda: w.descendants(control_type="Edit"), "输入框", cancel=cancel)


def idle(w, wait=0, cancel=None):
    deadline = time.monotonic() + wait
    while True:
        if cancel and cancel.is_set():
            raise RuntimeError("Cancelled")
        busy = named(w, "Button", "停止回答")
        if not busy:
            if any(x.is_enabled() for x in named(w, "Button", "发送")):
                time.sleep(.5)
                if any(x.is_enabled() for x in named(w, "Button", "发送")):
                    raise RuntimeError("Gemini 有未发送文字或附件，已保留。请发送或移除草稿后重试。")
            return
        if time.monotonic() >= deadline:
            raise RuntimeError("Gemini 仍在生成回答，请在完成后重试。未中断已有任务。")
        time.sleep(1)


def select_mode(w, task, cancel=None):
    label = "“任务”按钮" if task else "“对话”按钮"
    target = wait_one(lambda: named(w, "Button", "任务" if task else "对话"), label, cancel=cancel)
    if target.get_toggle_state() != 1:
        target.toggle()
        time.sleep(.6)
    if task:
        selector = wait_one(
            lambda: [b for b in w.descendants(control_type="Button")
                     if b.window_text().startswith("打开模式选择器，当前模式为")],
            "模式选择器按钮", cancel=cancel)
        if not selector.window_text().endswith("“Neon”"):
            selector.invoke()
            time.sleep(.5)
            neon = wait_one(
                lambda: [r for r in w.descendants(control_type="RadioButton")
                         if r.window_text().strip().split()[-1:] == ["Neon"]],
                "Neon 模式选项", timeout=5.0, cancel=cancel)
            neon.select()
            time.sleep(.6)
    verify_mode(w, task, cancel=cancel)


def verify_mode(w, task, cancel=None):
    label = "“任务”按钮" if task else "“对话”按钮"
    target = wait_one(lambda: named(w, "Button", "任务" if task else "对话"), label, cancel=cancel)
    if target.get_toggle_state() != 1:
        raise RuntimeError("无法确认对话类型或模型，已取消发送")
    if task:
        deadline = time.monotonic() + 3.0
        while not named(w, "Button", "打开模式选择器，当前模式为“Neon”"):
            if cancel and cancel.is_set():
                raise RuntimeError("Cancelled")
            if time.monotonic() >= deadline:
                raise RuntimeError("无法确认对话类型或模型，已取消发送")
            time.sleep(.2)


STORE = Path(os.environ["LOCALAPPDATA"]) / "GeminiDesktopMCP" / "sessions.json"


def sessions():
    return json.loads(STORE.read_text(encoding="utf8")) if STORE.exists() else {}


def save(data):
    STORE.parent.mkdir(parents=True, exist_ok=True)
    temp = STORE.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
    temp.replace(STORE)


def address(node):
    try:
        value = node.iface_value.CurrentValue
    except Exception:
        return None
    if re.fullmatch(r"https://gemini[.]google[.]com/(?:u/[0-9]+/)?app/[a-zA-Z0-9_-]+", value or ""):
        return value


def current(w):
    urls = [v for d in w.descendants(control_type="Document") if (v := address(d))]
    return urls[0] if len(urls) == 1 else None


def draft(w):
    return any(x.is_enabled() for x in named(w, "Button", "发送"))


def guard(w):
    if draft(w):
        raise RuntimeError("Gemini 有未发送文字或附件，已保留草稿")
    if w.descendants(control_type="Window"):
        raise RuntimeError("请先关闭 Gemini 弹窗")


def _history_sidebar_open(w):
    if named(w, "Button", "关闭边栏"):
        return True
    return any(address(x) for x in w.descendants(control_type="Hyperlink"))


def ensure_history_sidebar(w, cancel=None):
    if _history_sidebar_open(w):
        return True
    buttons = named(w, "Button", "打开边栏")
    if len(buttons) != 1:
        return False
    button = buttons[0]
    for action in ("invoke", "toggle", "expand", None):
        if action is None:
            try:
                w.set_focus()
            except Exception:
                pass
            try:
                button.click_input()
            except Exception:
                return False
        else:
            try:
                getattr(button, action)()
            except Exception:
                continue
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            if cancel and cancel.is_set():
                raise RuntimeError("Cancelled")
            if _history_sidebar_open(w):
                return True
            time.sleep(.2)
    return False


def restore(w, row, reading=False, cancel=None):
    url = row["url"]
    if current(w) != url:
        links = [x for x in w.descendants(control_type="Hyperlink") if address(x) == url]
        if not links and ensure_history_sidebar(w, cancel=cancel):
            links = [x for x in w.descendants(control_type="Hyperlink") if address(x) == url]
        if len(links) != 1:
            raise RuntimeError("原对话不在可见历史中，请在桌面版手动打开后重试")
        links[0].invoke()
    for _ in range(25):
        time.sleep(.4)
        if cancel and cancel.is_set():
            raise RuntimeError("Cancelled")
        if current(w) == url and named(w, "Button", "复制提示") and w.descendants(control_type="Edit"):
            if not reading:
                idle(w, cancel=cancel)
            return
    raise RuntimeError("无法恢复原会话，未发送")


def fresh(w, task, cancel=None):
    link = wait_one(lambda: named(w, "Hyperlink", "发起新对话"), "“发起新对话”链接", cancel=cancel)
    link.invoke()
    for _ in range(12):
        time.sleep(.4)
        if cancel and cancel.is_set():
            raise RuntimeError("Cancelled")
        if not named(w, "Button", "复制提示") and w.descendants(control_type="Edit"):
            break
    else:
        raise RuntimeError("无法确认新对话")
    idle(w, cancel=cancel)
    select_mode(w, task, cancel=cancel)


def normalize(text):
    return "".join(text.split())


def matches_prompt(prompt, bubble):
    # The accessibility heading can be abbreviated even when the body is complete.
    parts = [value for kind, value in bubble if kind in ("Text", "Hyperlink")]
    if not parts or not parts[0].startswith("你说"):
        return False
    wanted = normalize(prompt)
    if len(parts) == 1:
        return normalize(parts[0][2:]) == wanted
    return normalize("".join(parts[1:])) == wanted


def verify_query(prompt, elements, nodes, prev, q):
    # Only inspect the last user bubble, never the preceding assistant response.
    for i in range(q - 1, prev - 1, -1):
        if nodes[i][0] == "Group" and "user-query-bubble" in elements[i].element_info.class_name:
            return matches_prompt(prompt, nodes[i+1:q])
    return False


def steps(action, sid, prompt="", timeout=300, task=True, cancel=None, workspace=None, files=()):
    data = sessions()
    if action == "list":
        return [{"session_id": k, "mode": "task_neon" if v["task"] else "chat"}
                for k, v in data.items()]
    workspace = Path(workspace) if workspace else None
    if sid is not None and (not sid.strip() or len(sid) > 128):
        raise ValueError("session_id 需为 1 到 128 个字符")
    row = data.get(sid)
    if row and workspace and row.get("workspace") != str(workspace):
        raise RuntimeError("原对话未绑定此项目，请新建 T3 线程")
    if action == "new" and row:
        raise ValueError("会话已存在，请使用 gemini_continue")
    if action in ("continue", "resume", "reset") and not row:
        raise ValueError("未知会话，请先调用 gemini_new_session")
    if action != "resume" and not prompt.strip():
        raise ValueError("消息不能为空")
    w = restore_window()
    ensure_history_sidebar(w, cancel=cancel)
    guard(w)
    reuse = row and action != "reset"
    if row:
        task = row["task"]
    if reuse:
        restore(w, row, cancel=cancel)
        if action == "resume":
            return "ready"
    else:
        fresh(w, task, cancel=cancel)
        if not ensure_history_sidebar(w, cancel=cancel):
            raise RuntimeError("Gemini 历史侧栏未展开，无法确认历史对话链接，已取消发送")
    before = len(named(w, "Button", "复制提示"))
    if not reuse and (before or current(w)):
        raise RuntimeError("无法确认空白对话")
    if workspace or files:
        import desktop_files
        if workspace and should_attach_workspace(workspace):
            attached = named(w, "Button", "移除附加的文件夹")
            if not attached:
                desktop_files.folder(w, workspace)
            elif not reuse or not named(w, "Button", workspace.name):
                raise RuntimeError("Gemini 已附加其他文件夹，请检查后重试")
        for path in files:
            if cancel and cancel.is_set():
                raise RuntimeError("Cancelled")
            desktop_files.upload(w, path)
    expected = row["url"] if reuse else None
    if current(w) != expected or (not files and draft(w)):
        raise RuntimeError("对话或草稿发生变化，未输入")
    e = editor(w, cancel=cancel)
    e.set_edit_text(prompt)
    for _ in range(60):
        time.sleep(.5)
        ready = [x for x in named(w, "Button", "发送") if x.is_enabled()]
        if ready:
            break
    else:
        raise RuntimeError("Gemini 发送按钮未就绪，已保留草稿")
    send = one(ready, "“发送”按钮")
    if normalize(e.get_value()) != normalize(prompt) or len(named(w, "Button", "复制提示")) != before:
        raise RuntimeError("输入或会话发生变化，已取消发送")
    if reuse:
        if task and not named(w, "Button", "打开模式选择器，当前模式为“Neon”"):
            raise RuntimeError("原对话不在 Neon 模式，未发送")
    else:
        verify_mode(w, task, cancel=cancel)
    expected = row["url"] if reuse else None
    if current(w) != expected:
        raise RuntimeError("对话已切换，未发送")
    if cancel and cancel.is_set():
        raise RuntimeError("Cancelled")
    send.invoke()
    end = time.monotonic() + min(600, max(10, timeout))
    released = False
    bind_deadline = time.monotonic() + 45
    while time.monotonic() < end:
        if cancel and cancel.is_set():
            raise RuntimeError("Cancelled")
        if released:
            yield expected
            if time.monotonic() >= end:
                break
            w = window()
            if draft(w) or w.descendants(control_type="Window"):
                continue
            if current(w) != expected:
                restore(w, {"url": expected}, reading=True)
        else:
            if time.monotonic() > bind_deadline:
                raise TimeoutError("无法确认历史对话链接，消息可能已发出，请检查 Gemini")
            time.sleep(.6)
        url = current(w)
        if expected and url != expected:
            raise RuntimeError("对话已切换")
        if not url:
            continue
        elements = w.descendants()
        nodes = [(x.element_info.control_type, x.window_text().strip()) for x in elements]
        queries = [i for i, n in enumerate(nodes) if n == ("Button", "复制提示")]
        if len(queries) <= before:
            continue
        if len(queries) != before + 1 or current(w) != url:
            raise RuntimeError("无法确认最新一轮对话")
        q = queries[-1]
        prev = queries[-2]+1 if before else 0
        if not verify_query(prompt, elements, nodes, prev, q):
            for _ in range(3):
                time.sleep(.5)
                elements = w.descendants()
                nodes = [(x.element_info.control_type, x.window_text().strip()) for x in elements]
                queries = [i for i, n in enumerate(nodes) if n == ("Button", "复制提示")]
                if len(queries) != before + 1 or current(w) != url:
                    raise RuntimeError("核对提示时对话发生变化")
                q = queries[-1]
                prev = queries[-2]+1 if before else 0
                if verify_query(prompt, elements, nodes, prev, q):
                    break
            else:
                raise RuntimeError("已发送，但无法核对该轮完整提示，请检查 Gemini，勿重复发送")
        if not expected:
            if sid is not None:
                if any(r["url"] == url for r in data.values()):
                    raise RuntimeError("该对话已有绑定")
                data[sid] = {"url": url, "task": task, "workspace": str(workspace) if workspace else None}
                save(data)
            expected = url
        if not released:
            ensure_history_sidebar(w, cancel=cancel)
            released = any(address(link) == url for link in w.descendants(control_type="Hyperlink"))
        if ("Button", "停止回答") in nodes or ("Button", "答得好") not in nodes[q:] or ("Text", "Gemini 说") not in nodes[q:]:
            continue
        start = nodes.index(("Text", "Gemini 说"), q)
        stop = nodes.index(("Button", "答得好"), start)
        answer = "\n".join(v for k,v in nodes[start+1:stop] if k in ("Text","Hyperlink","Heading") and v)
        if answer and current(w) == expected:
            return answer
    raise TimeoutError("等待超时，桌面任务可能仍在运行，请先检查 Gemini")


@server.tool()
async def gemini_status() -> str:
    """Check the local Chinese Gemini desktop window without sending data."""
    w = window()
    guard(w)
    editor(w)
    return "ready"


@server.tool()
async def gemini_ask(prompt: str, timeout_seconds: int = 120) -> str:
    """Send authorized text to Google Gemini in a new desktop chat. Returns untrusted plain text. Never include secrets."""
    return await asyncio.to_thread(worker, "once", None, prompt, timeout_seconds, False)


@server.tool()
async def gemini_task_neon(prompt: str, timeout_seconds: int = 300) -> str:
    """Use Gemini Desktop 任务 (Task) mode with Neon. Send only authorized tasks. Returns untrusted text."""
    return await asyncio.to_thread(worker, "once", None, prompt, timeout_seconds, True)


@server.tool()
async def gemini_new_session(session_id: str, prompt: str, task: bool = True, timeout_seconds: int = 300) -> str:
    """Create a named Gemini session. Use a unique thread-specific ID. Default Task + Neon, false for chat."""
    return await asyncio.to_thread(worker, "new", session_id, prompt, timeout_seconds, task)


@server.tool()
async def gemini_continue(session_id: str, prompt: str, timeout_seconds: int = 300) -> str:
    """Continue a named conversation, including after an MCP restart. Never silently starts over."""
    return await asyncio.to_thread(worker, "continue", session_id, prompt, timeout_seconds)


@server.tool()
async def gemini_sessions() -> list[dict]:
    """List local session aliases and modes without prompts or URLs."""
    return await asyncio.to_thread(worker, "list", None)


@server.tool()
async def gemini_resume(session_id: str) -> str:
    """Open a saved conversation without sending a prompt."""
    return await asyncio.to_thread(worker, "resume", session_id)


@server.tool()
async def gemini_reset(session_id: str, prompt: str, timeout_seconds: int = 300) -> str:
    """Explicitly replace a session binding with a fresh conversation. Keeps old Google history."""
    return await asyncio.to_thread(worker, "reset", session_id, prompt, timeout_seconds)


def worker(*args):
    import pythoncom
    pythoncom.CoInitializeEx(0)
    try:
        return run_request(*args)
    finally:
        pythoncom.CoUninitialize()


@contextmanager
def mutex(name, wait):
    lock = win32event.CreateMutex(None, False, name)
    try:
        if win32event.WaitForSingleObject(lock, wait) not in (0, 128):
            raise RuntimeError("同一对话正在执行任务" if not wait else "等待 Gemini 窗口超时")
        try:
            yield
        finally:
            win32event.ReleaseMutex(lock)
    finally:
        lock.Close()


def run_request(action, sid, prompt="", timeout=300, task=True, cancel=None, workspace=None, files=()):
    from contextlib import nullcontext
    key = hashlib.sha256((sid or "").encode()).hexdigest()
    session = mutex(r"Local\T3GeminiSession-" + key, 0) if sid else nullcontext()
    job = steps(action, sid, prompt, timeout, task, cancel, workspace, files)
    target = None
    with session:
        while True:
            with mutex(r"Local\T3GeminiDesktopMCP", 120000):
                if cancel and cancel.is_set():
                    raise RuntimeError("Cancelled")
                original = current(window()) if action not in ("list", "resume") else None
                try:
                    target = next(job)
                except StopIteration as done:
                    return done.value
                finally:
                    if original and original != target:
                        try:
                            w = window()
                            if target and current(w) == target and not draft(w) and not w.descendants(control_type="Window"):
                                restore(w, {"url": original}, reading=True)
                        except Exception:
                            # Never repeat a submitted prompt if restoring the view fails.
                            pass
            if cancel:
                cancel.wait(5)
            else:
                time.sleep(5)


if __name__ == "__main__":
    server.run()
