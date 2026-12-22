import os
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import desktop_acp as acp
import server


class GuardTest(unittest.TestCase):
    def test_one(self):
        self.assertEqual(server.one(["x"], "按钮"), "x")
        for items in ([], ["a", "b"]):
            with self.assertRaisesRegex(RuntimeError, "未找到唯一的按钮"):
                server.one(items, "按钮")

    def test_wait_one_retries_until_single(self):
        seq = iter([[], ["x"]])
        with patch.object(server.time, "sleep") as sleep:
            self.assertEqual(server.wait_one(lambda: next(seq), "按钮", timeout=1), "x")
            sleep.assert_called_once_with(0.2)

    def test_wait_one_timeout_and_cancel(self):
        with patch.object(server.time, "sleep"):
            with self.assertRaisesRegex(RuntimeError, "未找到唯一的按钮"):
                server.wait_one(list, "按钮", timeout=0)
        cancel = threading.Event()
        cancel.set()
        with self.assertRaisesRegex(RuntimeError, "Cancelled"):
            server.wait_one(list, "按钮", cancel=cancel)

    def test_workspace_has_content(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            self.assertFalse(server.workspace_has_content(root))
            (root / "a.txt").write_text("x", encoding="utf8")
            self.assertTrue(server.workspace_has_content(root))
            self.assertFalse(server.workspace_has_content(root / "missing"))

    def test_should_attach_workspace_skips_t3_scratch(self):
        with TemporaryDirectory() as temp:
            base = Path(temp)
            project = base / "project"
            project.mkdir()
            (project / "a.txt").write_text("x", encoding="utf8")
            scratch = base / "scratch" / "thread-slug"
            scratch.mkdir(parents=True)
            (scratch / "a.txt").write_text("x", encoding="utf8")
            with patch.dict(os.environ, {"T3CODE_HOME": str(base)}):
                self.assertTrue(server.should_attach_workspace(project))
                self.assertFalse(server.should_attach_workspace(scratch))
                self.assertFalse(server.should_attach_workspace(base / "empty"))


class AcpRetryTest(unittest.TestCase):
    def test_retries_transient_new_session_error(self):
        calls = []

        def run(*args):
            calls.append(args[0])
            if len(calls) == 1:
                raise RuntimeError("未找到唯一的“发起新对话”链接（实际找到 0 个）。")
            return "ok"

        with patch.object(acp, "emit") as out, patch.object(acp, "roots", {}), \
                patch.object(acp.server, "sessions", return_value={}), \
                patch.object(acp.server, "run_request", side_effect=run), \
                patch.object(acp.time, "sleep") as sleep:
            acp.turn(1, "acp-test", [{"type": "text", "text": "hi"}], threading.Event())
        self.assertEqual(calls, ["new", "new"])
        sleep.assert_called_once_with(2.0)
        self.assertEqual(out.call_args.kwargs["result"]["stopReason"], "end_turn")

    def test_does_not_retry_folder_error(self):
        with patch.object(acp, "emit") as out, patch.object(acp, "roots", {}), \
                patch.object(acp.server, "sessions", return_value={}), \
                patch.object(acp.server, "run_request",
                             side_effect=RuntimeError("Gemini 尚未添加当前项目")) as run, \
                patch.object(acp.time, "sleep") as sleep, \
                patch.object(acp.traceback, "print_exc"):
            acp.turn(2, "acp-test", [{"type": "text", "text": "hi"}], threading.Event())
        self.assertEqual(run.call_count, 1)
        sleep.assert_not_called()
        self.assertIn("error", out.call_args.kwargs)


class _SidebarButton:
    def __init__(self, state):
        self.state = state

    def invoke(self):
        raise RuntimeError("no invoke")

    def toggle(self):
        raise RuntimeError("no toggle")

    def expand(self):
        raise RuntimeError("no expand")

    def click_input(self):
        self.state["open"] = True


class _SidebarWindow:
    def __init__(self):
        self.focused = False

    def set_focus(self):
        self.focused = True

    def descendants(self, **kwargs):
        return []


class SidebarTest(unittest.TestCase):
    def test_ensure_history_sidebar_opens_via_click(self):
        state = {"open": False}
        button = _SidebarButton(state)
        window = _SidebarWindow()

        def fake_named(w, kind, name):
            if name == "关闭边栏":
                return [object()] if state["open"] else []
            if name == "打开边栏":
                return [] if state["open"] else [button]
            return []

        with patch.object(server, "named", side_effect=fake_named), \
                patch.object(server, "address", return_value=None), \
                patch.object(server.time, "sleep"):
            self.assertTrue(server.ensure_history_sidebar(window))
        self.assertTrue(state["open"])
        self.assertTrue(window.focused)


if __name__ == "__main__":
    unittest.main()
