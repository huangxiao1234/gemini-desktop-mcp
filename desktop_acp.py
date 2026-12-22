"""Local ACP provider for Gemini Desktop. All protocol traffic is JSON Lines."""
import hashlib
import tempfile
import time
import traceback
from pathlib import Path
import desktop_files
import json
import os
import re
import sys
import threading
import uuid

import server

output_lock = threading.Lock()
active = {}
known = set()
roots = {}
model = {"currentModelId": "neon", "availableModels": [{"modelId": "neon", "name": "Neon (Task)"}]}


def emit(**fields):
    with output_lock:
        print(json.dumps({"jsonrpc": "2.0", **fields}, ensure_ascii=False), flush=True)


def fail(rid, message, code=-32602):
    emit(id=rid, error={"code": code, "message": message})


TRANSIENT_NEW_SESSION_ERRORS = (
    "无法确认新对话",
    "无法确认空白对话",
    "对话或草稿发生变化，未输入",
    "未找到唯一的",
    "历史侧栏未展开",
)


def _transient_new_session_error(exc):
    message = str(exc)
    return any(marker in message for marker in TRANSIENT_NEW_SESSION_ERRORS)


def turn(rid, sid, blocks, cancel):
    import pythoncom
    pythoncom.CoInitializeEx(0)
    try:
        action = "continue" if sid in server.sessions() else "new"
        with tempfile.TemporaryDirectory(prefix="t3-gemini-") as temp:
            root = roots.get(sid)
            text, files = desktop_files.unpack(blocks, root, Path(temp))
            for attempt in range(2):
                try:
                    answer = server.run_request(action, sid, text, 600, True, cancel, root, files)
                    break
                except RuntimeError as exc:
                    if (attempt == 0 and action == "new" and not cancel.is_set()
                            and sid not in server.sessions() and _transient_new_session_error(exc)):
                        time.sleep(2.0)
                        continue
                    raise
        if not cancel.is_set():
            emit(method="session/update", params={"sessionId": sid, "update": {
                "sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": answer}}})
        emit(id=rid, result={"stopReason": "cancelled" if cancel.is_set() else "end_turn"})
    except Exception as exc:
        if cancel.is_set():
            emit(id=rid, result={"stopReason": "cancelled"})
        else:
            try:
                traceback.print_exc(file=sys.stderr)
            except Exception:
                pass
            fail(rid, str(exc), -32603)
    finally:
        active.pop(sid, None)
        pythoncom.CoUninitialize()


def handle(msg):
    method, params = msg.get("method"), msg.get("params") or {}
    sid = params.get("sessionId")
    if "id" not in msg:
        if method == "session/cancel" and sid in active:
            active[sid].set()
        return
    rid = msg["id"]
    if method == "initialize":
        result = {"protocolVersion": 1, "agentInfo": {"name": "gemini-desktop", "version": "1.0.0"},
                  "agentCapabilities": {"promptCapabilities": {"image": True, "embeddedContext": True}, "sessionCapabilities": {"resume": {}}}, "authMethods": []}
    elif method == "session/new":
        thread = os.getenv("T3CODE_THREAD_ID", "").strip()
        key = hashlib.sha256(thread.encode()).hexdigest()[:32] if thread else uuid.uuid4().hex
        sid = "acp-" + key
        cwd = params.get("cwd")
        roots[sid] = Path(cwd).resolve(strict=True) if cwd else None
        known.add(sid)
        result = {"sessionId": sid, "models": model}
    elif method == "session/resume":
        if not re.fullmatch(r"acp-[a-f0-9]{32}", sid or ""):
            return fail(rid, "Invalid Gemini Desktop session")
        cwd = params.get("cwd")
        roots[sid] = Path(cwd).resolve(strict=True) if cwd else None
        known.add(sid)
        result = {"models": model}
    elif sid not in known:
        return fail(rid, "Unknown session")
    elif method == "session/set_model" and params.get("modelId") in ("neon", "default"):
        result = {}
    elif method == "session/prompt":
        blocks = params.get("prompt", [])
        if sid in active:
            return fail(rid, "This Gemini conversation is busy")
        active[sid] = threading.Event()
        threading.Thread(target=turn, args=(rid, sid, blocks, active[sid]), daemon=True).start()
        return
    else:
        return fail(rid, "Unsupported ACP method", -32601)
    emit(id=rid, result=result)


if __name__ == "__main__":
    sys.stdin.reconfigure(encoding="utf8")
    sys.stdout.reconfigure(encoding="utf8")
    for line in sys.stdin:
        try:
            handle(json.loads(line))
        except Exception as exc:
            fail(None, str(exc), -32603)
