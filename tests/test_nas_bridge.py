from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

from grant_agent.nas_bridge import NasBridge


class NasBridgeTests(unittest.TestCase):
    def test_message_attachments_are_deduplicated_and_received_with_checksum_proof(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            local = root / "local"
            nas = root / "nas"
            local.mkdir()
            nas.mkdir()
            attachment = local / "proof.json"
            attachment.write_bytes((b"neyvia-proof\n" * 4096) + b"done")
            expected_hash = hashlib.sha256(attachment.read_bytes()).hexdigest()
            bridge = NasBridge(local, nas)

            first = bridge.send_message(
                sender="workstation",
                recipient="nas-worker",
                message="Verify this artifact.",
                attachments=[attachment],
            )
            second = bridge.send_message(
                sender="workstation",
                recipient="nas-worker",
                message="Reuse the same artifact.",
                attachments=[attachment],
            )

            self.assertEqual(first["transferredBytes"], attachment.stat().st_size)
            self.assertEqual(second["transferredBytes"], 0)
            self.assertEqual(second["reusedBytes"], attachment.stat().st_size)
            self.assertEqual(first["attachments"][0]["sha256"], expected_hash)
            self.assertTrue(Path(first["inboxPath"]).is_file())

            received = bridge.receive_messages(
                recipient="nas-worker",
                output_dir=local / "received",
                acknowledge=True,
            )
            self.assertEqual(len(received["messages"]), 2)
            materialized = Path(received["messages"][0]["receivedAttachments"][0]["path"])
            self.assertEqual(hashlib.sha256(materialized.read_bytes()).hexdigest(), expected_hash)
            self.assertTrue(Path(received["messages"][0]["ackPath"]).is_file())
            self.assertEqual(materialized.suffix, ".json")

    def test_interrupted_blob_copy_resumes_from_partial_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            local = root / "local"
            nas = root / "nas"
            local.mkdir()
            nas.mkdir()
            source = local / "large.bin"
            source.write_bytes(b"0123456789abcdef" * 65536)
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            bridge = NasBridge(local, nas)
            blob = bridge._blob_path(digest)
            blob.parent.mkdir(parents=True, exist_ok=True)
            partial = blob.with_suffix(".partial")
            partial.write_bytes(source.read_bytes()[:131072])

            result = bridge.send_file(source)

            self.assertEqual(result["sha256"], digest)
            self.assertEqual(result["transfer"]["resumed_from_bytes"], 131072)
            self.assertEqual(result["transfer"]["bytes_transferred"], source.stat().st_size - 131072)
            self.assertFalse(partial.exists())
            self.assertEqual(hashlib.sha256(blob.read_bytes()).hexdigest(), digest)


if __name__ == "__main__":
    unittest.main()

