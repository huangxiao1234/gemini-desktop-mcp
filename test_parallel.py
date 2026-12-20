import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch
import server


class ParallelTests(unittest.TestCase):
    def test_distinct_sessions_overlap_same_session_rejected(self):
        sent, resume = Event(), Event()

        def job(action, sid, *args):
            if sid == "first":
                yield "first-url"
            return sid

        def wait(_):
            sent.set()
            resume.wait(5)

        real_mutex = server.mutex
        def isolated(name, wait):
            return real_mutex(name + "-unit-test", wait)

        with patch.object(server, "mutex", isolated), patch.object(server, "steps", job), patch.object(server, "window"), \
                patch.object(server, "current", return_value=None), patch.object(server.time, "sleep", wait), \
                ThreadPoolExecutor(2) as pool:
            first = pool.submit(server.run_request, "new", "first")
            try:
                self.assertTrue(sent.wait(3))
                with self.assertRaises(RuntimeError):
                    server.run_request("continue", "first")
                self.assertEqual(server.run_request("new", "other"), "other")
            finally:
                resume.set()
            self.assertEqual(first.result(3), "first")

    def test_draft_prevents_switch(self):
        with patch.object(server, "draft", return_value=True):
            with self.assertRaisesRegex(RuntimeError, "草稿"):
                server.guard(None)
