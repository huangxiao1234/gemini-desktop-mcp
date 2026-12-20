import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch, Mock
import server
from desktop_files import unpack


class FilesTest(unittest.TestCase):
    def test_links(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            f = root / "demo.txt"
            f.write_text("demo")
            blocks = [{"type":"resource_link", "uri":f.as_uri()}]
            self.assertEqual(unpack(blocks,root,root)[1], [f])
            with self.assertRaises(ValueError):
                unpack(blocks,root/"child",root)

    def test_draft(self):
        with patch.object(server, "named", side_effect=[[],[Mock()],[Mock()]]), patch.object(server.time,"sleep"):
            with self.assertRaisesRegex(RuntimeError,"草稿"):
                server.idle(None,10)

    def test_wait(self):
        with patch.object(server, "named", side_effect=[[Mock()],[],[]]), patch.object(server.time,"sleep") as sleep:
            server.idle(None,10)
            sleep.assert_called_once_with(1)


if __name__ == "__main__":
    unittest.main()
