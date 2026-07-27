"""Selective, provider-neutral context import with durable lineage.

Neyvia never scrapes an entire provider database.  A user chooses an exported
JSON, JSONL, or Markdown file; Neyvia previews exactly what it can understand,
redacts obvious credentials, then imports only selected records.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from .durability import append_jsonl_durable, atomic_write_json

CONTEXT_IMPORT_SCHEMA = "neyvia.context_import.v1"
CONTEXT_IMPORT_PREVIEW_SCHEMA = "neyvia.context_import.preview.v1"
CONTEXT_IMPORT_RECEIPT_SCHEMA = "neyvia.context_import.receipt.v1"
SUPPORTED_PROVIDERS = ("codex", "claude-code", "opencode", "hermes", "openclaw")
SUPPORTED_EXTENSIONS = {".json", ".jsonl", ".ndjson", ".md", ".txt"}
MAX_EXPORT_BYTES = 32 * 1024 * 1024
MAX_ITEMS = 10_000
_IMPORTS_RELATIVE = Path(".agent_control") / "neyvia" / "context_imports"
_SECRET_PATTERNS = (
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----[\s\S]*?-----END [^-]+-----"),
    re.compile(r"\b(?:sk|ghp|gho|xoxb|xoxp|xoxa|xoxr)-[A-Za-z0-9_-]{20,}\b"),
    re.compile(
        r"(?i)\b(?:api[_-]?key|access[_-]?token|client[_-]?secret)\s*[:=]\s*"
        r"['\"]?[A-Za-z0-9_./+-]{20,}"
    ),
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _provider(value: object) -> str:
    provider = str(value or "").strip().lower()
    if provider not in SUPPORTED_PROVIDERS:
        raise ValueError(f"Unsupported context source: {provider or 'missing'}")
    return provider


def source_catalog() -> dict[str, Any]:
    return {
        "schema": CONTEXT_IMPORT_SCHEMA,
        "sources": [
            {
                "provider": provider,
                "label": {
                    "codex": "Codex",
                    "claude-code": "Claude Code",
                    "opencode": "OpenCode",
                    "hermes": "Hermes",
                    "openclaw": "OpenClaw",
                }[provider],
                "mode": "selected_export",
                "automaticDiscovery": False,
                "status": "export_required",
                "detail": (
                    "Choose a supported export explicitly. Neyvia will preview it before importing "
                    "and will not scan unrelated provider history."
                ),
                "extensions": sorted(SUPPORTED_EXTENSIONS),
            }
            for provider in SUPPORTED_PROVIDERS
        ],
        "codexAssets": {
            "mode": "safe_asset_import",
            "detail": "Codex instructions, skills, and plugin metadata use the existing redacted asset importer.",
        },
    }


def _content(value: object) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        parts = []
        for item in value:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                text = item.get("text") or item.get("content")
                if isinstance(text, str):
                    parts.append(text)
        return "\n".join(parts)
    if value is None:
        return ""
    return json.dumps(value, ensure_ascii=False)


def _redact(text: str) -> tuple[str, int]:
    redacted = text
    count = 0
    for pattern in _SECRET_PATTERNS:
        redacted, matches = pattern.subn("[REDACTED_CREDENTIAL]", redacted)
        count += matches
    return redacted, count


def _objects_from_export(path: Path) -> Iterable[dict[str, Any]]:
    suffix = path.suffix.lower()
    if suffix in {".md", ".txt"}:
        yield {"role": "context", "content": path.read_text(encoding="utf-8")}
        return
    if suffix in {".jsonl", ".ndjson"}:
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            value = json.loads(line)
            if isinstance(value, dict):
                yield {**value, "_line": line_number}
        return
    value = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(value, list):
        rows = value
    elif isinstance(value, dict):
        rows = next(
            (
                value.get(key)
                for key in ("messages", "turns", "items", "conversation")
                if isinstance(value.get(key), list)
            ),
            [value],
        )
    else:
        rows = []
    for row in rows:
        if isinstance(row, dict):
            yield row


def preview_export(provider: str, export_path: str | Path) -> dict[str, Any]:
    source = _provider(provider)
    path = Path(export_path).expanduser().resolve()
    if not path.is_file():
        raise ValueError("Choose an existing exported context file.")
    if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise ValueError("Supported context exports are JSON, JSONL, Markdown, or text.")
    size = path.stat().st_size
    if size > MAX_EXPORT_BYTES:
        raise ValueError(f"Context export exceeds the {MAX_EXPORT_BYTES // (1024 * 1024)} MiB limit.")

    items: list[dict[str, Any]] = []
    attachment_count = 0
    redaction_count = 0
    truncated = False
    for index, row in enumerate(_objects_from_export(path)):
        if len(items) >= MAX_ITEMS:
            truncated = True
            break
        raw = _content(
            row.get("content")
            or row.get("text")
            or row.get("message")
            or row.get("body")
        )
        if not raw.strip():
            continue
        safe, redactions = _redact(raw)
        redaction_count += redactions
        attachments = row.get("attachments") if isinstance(row.get("attachments"), list) else []
        attachment_count += len(attachments)
        item_id = str(row.get("id") or row.get("turn_id") or f"item-{index + 1:05d}")
        items.append(
            {
                "itemId": item_id,
                "role": str(row.get("role") or row.get("type") or "context"),
                "createdAt": str(
                    row.get("created_at")
                    or row.get("createdAt")
                    or row.get("timestamp")
                    or ""
                ),
                "sizeBytes": len(safe.encode("utf-8")),
                "preview": safe[:280],
                "content": safe,
                "credentialRedactions": redactions,
                "attachmentNames": [
                    str(item.get("name") or item.get("path") or "attachment")
                    if isinstance(item, dict)
                    else str(item)
                    for item in attachments
                ],
            }
        )

    return {
        "schema": CONTEXT_IMPORT_PREVIEW_SCHEMA,
        "provider": source,
        "source": {
            "path": str(path),
            "sha256": _sha256(path),
            "sizeBytes": size,
            "modifiedAt": datetime.fromtimestamp(
                path.stat().st_mtime, timezone.utc
            ).isoformat().replace("+00:00", "Z"),
        },
        "items": items,
        "counts": {
            "available": len(items),
            "attachmentsExcludedByDefault": attachment_count,
            "credentialRedactions": redaction_count,
            "truncated": truncated,
        },
        "warnings": [
            message
            for condition, message in (
                (
                    bool(redaction_count),
                    f"{redaction_count} credential-like value(s) will remain redacted.",
                ),
                (
                    bool(attachment_count),
                    "Attachments are listed for review but are not imported automatically.",
                ),
            )
            if condition
        ],
        "requiresExplicitSelection": True,
    }


def import_selection(
    root: str | Path,
    *,
    provider: str,
    export_path: str | Path,
    selected_item_ids: Iterable[str],
    expected_sha256: str | None = None,
) -> dict[str, Any]:
    preview = preview_export(provider, export_path)
    if expected_sha256 and preview["source"]["sha256"] != expected_sha256:
        raise ValueError("The export changed after preview. Review it again before importing.")
    selected = {str(item) for item in selected_item_ids if str(item).strip()}
    if not selected:
        raise ValueError("Select at least one context item to import.")
    available = {item["itemId"]: item for item in preview["items"]}
    unknown = sorted(selected - available.keys())
    if unknown:
        raise ValueError(f"Unknown context item selection: {', '.join(unknown[:5])}")

    import_id = f"context-{uuid.uuid4().hex[:12]}"
    target = Path(root).resolve() / _IMPORTS_RELATIVE / import_id
    content_path = target / "content.jsonl"
    target.mkdir(parents=True, exist_ok=True)
    selected_rows = [available[item_id] for item_id in selected if item_id in available]
    for item in selected_rows:
        append_jsonl_durable(
            content_path,
            {
                "schema": "neyvia.context_import.item.v1",
                "importId": import_id,
                "provider": preview["provider"],
                "sourceItemId": item["itemId"],
                "role": item["role"],
                "createdAt": item["createdAt"],
                "content": item["content"],
                "credentialRedactions": item["credentialRedactions"],
            },
        )
    receipt = {
        "schema": CONTEXT_IMPORT_RECEIPT_SCHEMA,
        "importId": import_id,
        "importedAt": _now(),
        "provider": preview["provider"],
        "source": preview["source"],
        "scope": {"selectedItemIds": sorted(selected)},
        "importedItems": len(selected_rows),
        "excludedItems": len(preview["items"]) - len(selected_rows),
        "excludedAttachments": preview["counts"]["attachmentsExcludedByDefault"],
        "credentialRedactions": sum(item["credentialRedactions"] for item in selected_rows),
        "contentPath": str(content_path),
        "warnings": preview["warnings"],
        "lineage": {
            "sourceProvider": preview["provider"],
            "sourceSha256": preview["source"]["sha256"],
            "selectionExplicit": True,
        },
    }
    atomic_write_json(target / "receipt.json", receipt)
    return receipt


def list_imports(root: str | Path) -> dict[str, Any]:
    base = Path(root).resolve() / _IMPORTS_RELATIVE
    receipts: list[dict[str, Any]] = []
    if base.exists():
        for path in sorted(base.glob("*/receipt.json"), reverse=True):
            try:
                receipts.append(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                continue
    return {
        "schema": CONTEXT_IMPORT_SCHEMA,
        "imports": receipts,
        "count": len(receipts),
    }
