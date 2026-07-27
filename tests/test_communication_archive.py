from __future__ import annotations

import mailbox
import tempfile
from email.message import EmailMessage
from pathlib import Path

from grant_agent.communication_archive import inspect_communication_archive
from grant_agent.ecosystem_fabric import NeyviaEcosystemFabric


def message(subject: str, body: str = "Hello from the archive") -> EmailMessage:
    value = EmailMessage()
    value["From"] = "sender@example.com"
    value["To"] = "recipient@example.com"
    value["Subject"] = subject
    value.set_content(body)
    return value


def test_eml_inspection_reads_real_headers_body_and_attachment_metadata() -> None:
    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory) / "message.eml"
        value = message("Real export")
        value.add_attachment(
            b"receipt",
            maintype="application",
            subtype="pdf",
            filename="receipt.pdf",
        )
        source.write_bytes(value.as_bytes())
        inspection = inspect_communication_archive(source)
        assert inspection["status"] == "ready"
        assert inspection["messageCount"] == 1
        assert inspection["messages"][0]["subject"] == "Real export"
        assert inspection["messages"][0]["bodyPreview"] == "Hello from the archive"
        assert inspection["messages"][0]["attachments"][0]["filename"] == "receipt.pdf"


def test_maildir_preview_is_bounded_and_reports_truncation() -> None:
    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory) / "maildir"
        archive = mailbox.Maildir(source, create=True)
        archive.add(message("One"))
        archive.add(message("Two"))
        archive.flush()
        inspection = inspect_communication_archive(source, limit=1)
        assert inspection["format"] == "maildir"
        assert inspection["messageCount"] == 1
        assert inspection["truncated"] is True
        assert len(inspection["sourceDigest"]) == 64


def test_durable_import_requires_explicit_user_action_and_real_parser() -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        service = NeyviaEcosystemFabric(
            root,
            database_path=root / "ecosystem.sqlite3",
        )
        account = service.register_communication_account(
            {
                "label": "Local mail",
                "route": "file-import",
                "state": "connected",
                "permissions": ["read"],
            }
        )
        source = root / "message.eml"
        source.write_bytes(message("Durable").as_bytes())
        receipt = service.import_communication_archive(
            {
                "accountId": account["accountId"],
                "sourcePath": str(source),
                "userInitiated": True,
            }
        )
        assert receipt["state"] == "imported-local"
        assert service.communication_snapshot()["imports"][0]["importId"] == receipt["importId"]

        unsupported = root / "archive.msg"
        unsupported.write_bytes(b"not silently parsed")
        inspection = service.inspect_communication_archive(
            {"sourcePath": str(unsupported), "userInitiated": True}
        )
        assert inspection["status"] == "adapter-required"
