import unittest
from unittest.mock import patch
import desktop_acp as acp


class ThreadTest(unittest.TestCase):
    def test_resume_and_isolation(self):
        with patch.object(acp, "emit") as out, patch.dict(acp.os.environ, {"T3CODE_THREAD_ID":"a"}):
            def new():
                acp.handle({"id":1,"method":"session/new"})
                return out.call_args.kwargs["result"]["sessionId"]
            a = new()
            self.assertEqual(a,new())
            acp.os.environ["T3CODE_THREAD_ID"]="b"
            self.assertNotEqual(a,new())
            acp.known.clear()
            acp.handle({"id":2,"method":"session/resume","params":{"sessionId":a}})
            self.assertIn(a,acp.known)
            with patch.object(acp.server,"sessions",return_value={a:{}}), patch.object(acp.server,"run_request",return_value="ok") as run:
                acp.turn(3,a,[{"type":"text","text":"hello"}],acp.threading.Event())
                self.assertEqual(run.call_args.args[:3],("continue",a,"hello"))
                self.assertEqual(out.call_args.kwargs["result"]["stopReason"],"end_turn")


if __name__ == "__main__":
    unittest.main()
