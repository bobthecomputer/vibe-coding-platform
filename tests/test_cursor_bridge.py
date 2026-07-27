from __future__ import annotations

import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.cursor_bridge import _message_text


class CursorBridgeTests(unittest.TestCase):
    def test_message_text_extracts_cursor_content_arrays(self) -> None:
        payload = {
            "type": "assistant",
            "message": {
                "content": [
                    {"type": "text", "text": "Cursor"},
                    {"type": "text", "text": "reply"},
                ]
            },
        }

        self.assertEqual(_message_text(payload), "Cursor\nreply")

    def test_message_text_extracts_result_text(self) -> None:
        payload = {"type": "result", "result": "Done"}

        self.assertEqual(_message_text(payload), "Done")


if __name__ == "__main__":
    unittest.main()
