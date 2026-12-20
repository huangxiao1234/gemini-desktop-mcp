import unittest
from types import SimpleNamespace
from server import matches_prompt, verify_query


class PromptTests(unittest.TestCase):
    def test_short_heading(self):
        self.assertTrue(matches_prompt("hello", [("Text", "你说 hello")]))

    def test_folded_body(self):
        parts = [("Text", "你说 第一…"), ("Text", "第一行"), ("Text", "第二行"),
                 ("Button", "展开")]
        self.assertTrue(matches_prompt("第一行\n第二行", parts))
        self.assertFalse(matches_prompt("第一行\n第二行不同", parts))
        self.assertFalse(matches_prompt("第一行", parts[:1]))

    def test_previous_turn_cannot_match(self):
        nodes = [("Text", "你说 hello"), ("Group", ""), ("Text", "你说 other")]
        items = [SimpleNamespace(element_info=SimpleNamespace(class_name="user-query-bubble"))]*3
        self.assertFalse(verify_query("hello", items, nodes, 0, 3))
