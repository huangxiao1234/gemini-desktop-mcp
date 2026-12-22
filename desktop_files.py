import base64
import mimetypes
import re
import time
from pathlib import Path
from urllib.parse import urlsplit, unquote

import server


def unpack(blocks, root, temp):
    text, files = [], []
    for block in blocks:
        kind = block["type"]
        if kind == "text":
            text.append(block["text"])
            continue
        item = block["resource"] if kind == "resource" else block
        uri = urlsplit(item.get("uri", ""))
        name = Path(unquote(uri.path)).name
        if kind == "resource_link":
            if uri.scheme != "file" or uri.netloc or not root:
                raise ValueError("仅支持项目内的本地文件链接")
            path = Path(unquote(uri.path).lstrip("/"))
            if not path.is_absolute() or path.drive.startswith("\\"):
                raise ValueError("需要本地绝对路径")
            path = path.resolve(strict=True)
            if not path.is_relative_to(root) or not path.is_file():
                raise ValueError("附件必须在当前项目内")
        elif kind in ("image", "resource"):
            ext = mimetypes.guess_extension(item.get("mimeType", "")) or ".txt"
            if kind == "image" and ext not in (".png", ".jpg", ".jpeg", ".webp", ".gif"):
                raise ValueError("不支持的图片类型")
            path = temp / (str(len(files)) + "_" + (re.sub(r'[^\w.-]', '_', name) or "attachment"+ext))
            raw = item["text"].encode() if "text" in item else base64.b64decode(
                item["data" if kind == "image" else "blob"], validate=True)
            path.write_bytes(raw)
        else:
            raise ValueError("不支持的附件类型")
        files.append(path)
    return "\n".join(text) or ("请分析所附文件。" if files else ""), files


def folder(w, root):
    root = Path(root)
    button = server.wait_one(lambda: server.named(w, "Button", "文件夹"), "“文件夹”按钮", timeout=5.0)
    button.expand()
    time.sleep(.6)
    matches = [x for x in w.descendants(control_type="ListItem")
               if x.window_text().casefold() == f"{root.name} {root}".casefold()]
    if len(matches) != 1:
        button.collapse()
        raise RuntimeError("Gemini 尚未添加当前项目，请在任务的文件夹菜单添加此目录后重试：" + str(root))
    matches[0].select()
    time.sleep(.5)
    if not server.named(w, "Button", root.name) or not server.named(w, "Button", "移除附加的文件夹"):
        raise RuntimeError("未能确认项目文件夹")


def upload(w, path):
    path = Path(path)
    button = server.wait_one(lambda: server.named(w, "Button", "上传和工具"), "“上传和工具”按钮")
    button.expand()
    time.sleep(.4)
    entry = server.wait_one(
        lambda: [x for x in w.descendants(control_type="MenuItem")
                 if x.window_text().startswith("上传文件")],
        "“上传文件”菜单项", timeout=3.0)
    entry.invoke()
    dialogs = []
    for _ in range(25):
        time.sleep(.25)
        dialogs = server.named(w, "Window", "打开")
        if dialogs:
            break
    dialog = server.one(dialogs, "“打开”文件对话框")
    field = server.wait_one(
        lambda: [x for x in dialog.descendants(control_type="Edit")
                 if x.element_info.automation_id == "1148"],
        "文件名输入框", timeout=3.0)
    field.set_edit_text(str(path))
    if field.get_value() != str(path):
        raise RuntimeError("文件名校验失败")
    server.one(server.named(dialog, "Button", "打开(O)"), "“打开”按钮").invoke()
    for _ in range(30):
        time.sleep(.5)
        if any(x.window_text() in ("close "+path.stem, "close "+path.name) for x in w.descendants(control_type="Button")):
            return
    raise RuntimeError("无法确认附件上传，请检查 Gemini")
