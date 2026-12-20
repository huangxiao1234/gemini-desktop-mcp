"""Local ACP provider for Gemini Desktop. All protocol traffic is JSON Lines."""
import hashlib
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
model = {"currentModelId": "neon", "availableModels": [{"modelId": "neon", "name": "Neon (Task)"}]}


def emit(**fields):
    with output_lock:
        print(json.dumps({"jsonrpc": "2.0", **fields}, ensure_ascii=False), flush=True)


def fail(rid, message, code=-32602):
    emit(id=rid, error={"code": code, "message": message})


def turn(rid, sid, text, cancel):
    import pythoncom
    pythoncom.CoInitializeEx(0)
    try:
        action = "continue" if sid in server.sessions() else "new"
        answer = server.run_request(action, sid, text, 600, True, cancel)
        if not cancel.is_set():
            emit(method="session/update", params={"sessionId": sid, "update": {
                "sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": answer}}})
        emit(id=rid, result={"stopReason": "cancelled" if cancel.is_set() else "end_turn"})
    except Exception as exc:
        if cancel.is_set():
            emit(id=rid, result={"stopReason": "cancelled"})
        else:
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
                  "agentCapabilities": {"sessionCapabilities": {"resume": {}}}, "authMethods": []}
    elif method == "session/new":
        thread = os.getenv("T3CODE_THREAD_ID", "").strip()
        key = hashlib.sha256(thread.encode()).hexdigest()[:32] if thread else uuid.uuid4().hex
        sid = "acp-" + key
        known.add(sid)
        result = {"sessionId": sid, "models": model}
    elif method == "session/resume":
        if not re.fullmatch(r"acp-[a-f0-9]{32}", sid or ""):
            return fail(rid, "Invalid Gemini Desktop session")
        known.add(sid)
        result = {"models": model}
    elif sid not in known:
        return fail(rid, "Unknown session")
    elif method == "session/set_model" and params.get("modelId") in ("neon", "default"):
        result = {}
    elif method == "session/prompt":
        blocks = params.get("prompt", [])
        if any(b.get("type") != "text" for b in blocks):
            return fail(rid, "Gemini Desktop accepts text only")
        if active:
            return fail(rid, "Gemini Desktop is busy")
        text = "\n".join(b["text"] for b in blocks)
        active[sid] = threading.Event()
        threading.Thread(target=turn, args=(rid, sid, text, active[sid]), daemon=True).start()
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
