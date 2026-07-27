from __future__ import annotations

import hashlib
import html
import importlib.util
import json
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Callable

from .browser_preflight import build_browser_dependency_preflight
from .codex_import import CodexAssetImporter
from .context_engine import DurableContextEngine
from .nas_bridge import NasBridge, configured_nas_root
from .nas_transfer import NasTransfer, NasTransferError, discover_nas_projects_root
from .orchestration_language import compile_neyvia_program
from .research import search_workspace
from .skill_iteration import iterate_codex_skill_file, read_codex_skill_file
from .subprocess_utils import hidden_windows_subprocess_kwargs
from .video_tools import VideoEvidenceBuilder


TOOL_RECEIPT_SCHEMA = "fluxio.native_tool_receipt.v1"
TOOL_CATALOG_SCHEMA = "fluxio.native_tool_catalog.v1"
TOOL_PROTOCOL_VERSION = "1.1"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _slug(value: object) -> str:
    return re.sub(r"[^a-z0-9._-]+", "-", str(value or "").strip().lower()).strip("-")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f"{path.suffix}.{uuid.uuid4().hex}.tmp")
    temporary.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, path)


@dataclass(frozen=True)
class NativeToolSpec:
    name: str
    description: str
    category: str
    input_schema: dict[str, Any]
    aliases: tuple[str, ...] = ()
    risk_level: str = "low"
    requires_approval: bool = False
    core: bool = True
    schema_version: str = TOOL_PROTOCOL_VERSION
    mutability_class: str = "read"
    capabilities: tuple[str, ...] = ()
    parallel_safe: bool = True


@dataclass
class NativeToolReceipt:
    tool: str
    ok: bool
    status: str
    duration_ms: int
    result: dict[str, Any] = field(default_factory=dict)
    artifacts: list[str] = field(default_factory=list)
    error: str = ""
    provider: str = "neyvia-native"
    schema: str = TOOL_RECEIPT_SCHEMA
    receipt_id: str = field(default_factory=lambda: f"tool_{uuid.uuid4().hex[:12]}")
    created_at: str = field(default_factory=_utc_now)
    receipt_path: str = ""


class _ReadableHtmlParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self._in_title = False
        self._ignored_depth = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "noscript", "svg"}:
            self._ignored_depth += 1
        if tag == "title":
            self._in_title = True
        if tag in {"p", "br", "article", "section", "li", "h1", "h2", "h3"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript", "svg"} and self._ignored_depth:
            self._ignored_depth -= 1
        if tag == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        value = " ".join(data.split())
        if not value or self._ignored_depth:
            return
        if self._in_title:
            self.title = f"{self.title} {value}".strip()
        self.parts.append(value)

    def readable_text(self) -> str:
        text = " ".join(self.parts)
        return re.sub(r"\s+", " ", text).strip()


class _DuckDuckGoParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.results: list[dict[str, str]] = []
        self._current: dict[str, str] | None = None
        self._snippet_target: dict[str, str] | None = None
        self._capture = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        classes = set(str(attributes.get("class") or "").split())
        if tag == "a" and "result__a" in classes:
            href = str(attributes.get("href") or "")
            parsed = urllib.parse.urlparse(href)
            redirect_query = urllib.parse.parse_qs(parsed.query)
            target = redirect_query.get("uddg", [href])[0]
            self._current = {"title": "", "url": urllib.parse.unquote(target), "snippet": ""}
            self._capture = "title"
        elif self.results and "result__snippet" in classes:
            self._snippet_target = self.results[-1]
            self._capture = "snippet"

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._current is not None and self._capture == "title":
            if self._current["title"] and self._current["url"]:
                self.results.append(self._current)
            self._current = None
            self._capture = ""
        elif self._capture == "snippet" and tag in {"a", "div", "span"}:
            self._capture = ""
            self._snippet_target = None

    def handle_data(self, data: str) -> None:
        target = self._current if self._capture == "title" else self._snippet_target
        if target is None or not self._capture:
            return
        value = " ".join(data.split())
        if value:
            target[self._capture] = f"{target[self._capture]} {value}".strip()


def _request(url: str, *, headers: dict[str, str] | None = None, timeout: float = 15.0) -> tuple[bytes, Any]:
    request_headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
        ),
        "Accept": "text/html,application/json;q=0.9,*/*;q=0.5",
        **(headers or {}),
    }
    request = urllib.request.Request(url, headers=request_headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
        return response.read(2 * 1024 * 1024), response


class ReusablePlaywrightRuntime:
    """Keep Chromium warm while isolating every capture in a fresh context."""

    def __init__(self, root: str | Path | None = None) -> None:
        self.root = Path(root or Path.cwd()).resolve()
        self._playwright: Any = None
        self._browser: Any = None
        self.browser_starts = 0
        self.contexts_created = 0

    def _browser_is_connected(self) -> bool:
        try:
            return bool(self._browser and self._browser.is_connected())
        except Exception:
            return False

    def _ensure_browser(self) -> tuple[Any, bool]:
        reused = self._browser_is_connected()
        if reused:
            return self._browser, True
        self.close()
        from playwright.sync_api import sync_playwright

        self._playwright = sync_playwright().start()
        preflight = build_browser_dependency_preflight(self.root)
        executable = str(preflight.get("chromeExecutable") or "").strip()
        launch_options: dict[str, Any] = {"headless": True}
        if executable:
            launch_options["executable_path"] = executable
        self._browser = self._playwright.chromium.launch(**launch_options)
        self.browser_starts += 1
        return self._browser, False

    @contextmanager
    def page(self, *, width: int, height: int):
        browser, reused = self._ensure_browser()
        context = browser.new_context(viewport={"width": width, "height": height})
        self.contexts_created += 1
        try:
            yield context.new_page(), reused
        finally:
            try:
                context.close()
            except Exception:
                pass

    def snapshot(self, *, reused: bool) -> dict[str, Any]:
        return {
            "kind": "persistent-playwright",
            "browserReused": reused,
            "browserStarts": self.browser_starts,
            "contextsCreated": self.contexts_created,
        }

    def close(self) -> None:
        browser, playwright = self._browser, self._playwright
        self._browser = None
        self._playwright = None
        if browser is not None:
            try:
                browser.close()
            except Exception:
                pass
        if playwright is not None:
            try:
                playwright.stop()
            except Exception:
                pass


class NativeToolRegistry:
    def __init__(
        self,
        root: str | Path,
        nas_root: str | Path | None = None,
        *,
        browser_runtime: ReusablePlaywrightRuntime | None = None,
        allow_local_nas_root: bool = False,
    ) -> None:
        self.root = Path(root).expanduser().resolve()
        self.nas_root = configured_nas_root(self.root, nas_root)
        self.browser_runtime = browser_runtime
        self.allow_local_nas_root = allow_local_nas_root
        self.receipt_root = self.root / ".agent_control" / "tool_receipts"
        self._handlers: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
            "workspace.search": self._workspace_search,
            "context.search": self._context_search,
            "context.bundle": self._context_bundle,
            "context.compact": self._context_compact,
            "orchestration.compile": self._orchestration_compile,
            "codex.assets.inspect": self._codex_assets_inspect,
            "codex.assets.import": self._codex_assets_import,
            "skill.live.read": self._skill_live_read,
            "skill.live.iterate": self._skill_live_iterate,
            "web.search": self._web_search,
            "web.image_search": self._web_image_search,
            "ui.inspiration.search": self._ui_inspiration_search,
            "web.fetch": self._web_fetch,
            "preview.inspect": self._preview_inspect,
            "preview.screenshot": self._preview_screenshot,
            "preview.annotate": self._preview_annotate,
            "video.inspect": self._video_inspect,
            "video.digest": self._video_digest,
            "nas.message.send": self._nas_message_send,
            "nas.message.receive": self._nas_message_receive,
            "nas.file.send": self._nas_file_send,
            "nas.transfer": self._nas_transfer,
        }
        self._specs = {spec.name: spec for spec in self._build_specs()}

    @staticmethod
    def _build_specs() -> list[NativeToolSpec]:
        return [
            NativeToolSpec(
                name="workspace.search",
                description="Search repository text with a bounded regular expression and return path, line, and snippet evidence.",
                category="files",
                aliases=("grep", "repo search", "code search", "find text"),
                input_schema={
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                        "includeGlob": {"type": "string"},
                        "maxResults": {"type": "integer", "minimum": 1, "maximum": 200},
                    },
                    "required": ["query"],
                },
            ),
            NativeToolSpec(
                name="context.search",
                description="Retrieve relevant active or archived mission evidence from Neyvia's durable context ledger.",
                category="context",
                capabilities=("context.retrieve", "history.search"),
                aliases=("long context", "search memory", "find prior decision", "session search"),
                input_schema={
                    "type": "object",
                    "properties": {
                        "sessionId": {"type": "string"},
                        "query": {"type": "string"},
                        "limit": {"type": "integer", "minimum": 1, "maximum": 200},
                        "maxContextTokens": {"type": "integer", "minimum": 1000, "maximum": 2000000},
                    },
                    "required": ["sessionId", "query"],
                },
            ),
            NativeToolSpec(
                name="context.bundle",
                description="Build a bounded, provenance-bearing model context from pinned facts, relevant history, and the recent tail.",
                category="context",
                capabilities=("context.retrieve", "context.assemble", "prompt.cache_key"),
                aliases=("build context", "context pack", "retrieve context", "infinite context"),
                input_schema={
                    "type": "object",
                    "properties": {
                        "sessionId": {"type": "string"},
                        "query": {"type": "string"},
                        "tokenBudget": {"type": "integer", "minimum": 500, "maximum": 1000000},
                        "maxContextTokens": {"type": "integer", "minimum": 1000, "maximum": 2000000},
                    },
                    "required": ["sessionId"],
                },
            ),
            NativeToolSpec(
                name="context.compact",
                description="Archive older active context without deleting it, protect recent and pinned evidence, and write a compaction receipt.",
                category="context",
                mutability_class="artifact_write",
                capabilities=("context.compact", "context.archive", "receipt.write"),
                parallel_safe=False,
                aliases=("compact context", "roll over context", "context checkpoint"),
                input_schema={
                    "type": "object",
                    "properties": {
                        "sessionId": {"type": "string"},
                        "focus": {"type": "string"},
                        "targetRatio": {"type": "number", "minimum": 0.05, "maximum": 0.8},
                        "maxContextTokens": {"type": "integer", "minimum": 1000, "maximum": 2000000},
                    },
                    "required": ["sessionId"],
                },
            ),
            NativeToolSpec(
                name="orchestration.compile",
                description="Compile a compact NEYVIA/1 program into a validated dependency graph with runtime, permission, budget, and proof contracts.",
                category="orchestration",
                mutability_class="artifact_write",
                capabilities=("plan.compile", "dag.validate", "policy.compile", "artifact.write"),
                aliases=("compile plan", "neyvia language", "orchestration ir", "mission program"),
                input_schema={
                    "type": "object",
                    "properties": {
                        "source": {"type": "string"},
                        "outputPath": {"type": "string"},
                    },
                    "required": ["source"],
                },
            ),
            NativeToolSpec(
                name="codex.assets.inspect",
                description="Inventory Codex skills, plugin manifests, enabled-state metadata, MCP names, and safe configuration without reading credentials or private session content.",
                category="import",
                capabilities=("codex.skills.read", "codex.plugins.read", "config.redact"),
                aliases=("inspect codex", "codex skills", "codex plugins", "import audit"),
                input_schema={
                    "type": "object",
                    "properties": {"codexHome": {"type": "string"}},
                },
            ),
            NativeToolSpec(
                name="codex.assets.import",
                description="Snapshot safe personal Codex skills and capability metadata into Neyvia with secret exclusion and review-required activation.",
                category="import",
                mutability_class="artifact_write",
                capabilities=("codex.skills.import", "codex.plugins.link", "config.redact", "artifact.write"),
                parallel_safe=False,
                aliases=("import codex", "sync codex skills", "import plugins", "codex migration"),
                input_schema={
                    "type": "object",
                    "properties": {"codexHome": {"type": "string"}},
                },
            ),
            NativeToolSpec(
                name="skill.live.read",
                description="Read and validate the real SKILL.md currently bound to an Agent session, returning its content and SHA-256 for conflict-safe iteration.",
                category="skills",
                capabilities=("codex.skills.read", "skill.validate", "session.skill.bind"),
                aliases=("read live skill", "reload skill", "inspect skill version"),
                input_schema={
                    "type": "object",
                    "properties": {
                        "skillId": {"type": "string"},
                        "path": {"type": "string"},
                    },
                    "required": ["path"],
                },
            ),
            NativeToolSpec(
                name="skill.live.iterate",
                description="Validate and atomically revise a live session SKILL.md with optimistic conflict detection, an external backup, and durable version receipts.",
                category="skills",
                risk_level="medium",
                requires_approval=True,
                mutability_class="file_write",
                capabilities=("codex.skills.write", "skill.validate", "skill.version", "receipt.write"),
                parallel_safe=False,
                aliases=("iterate skill", "improve live skill", "revise skill in session"),
                input_schema={
                    "type": "object",
                    "properties": {
                        "skillId": {"type": "string"},
                        "path": {"type": "string"},
                        "content": {"type": "string"},
                        "expectedSha256": {"type": "string"},
                        "sessionId": {"type": "string"},
                        "request": {"type": "string"},
                    },
                    "required": ["path", "content", "sessionId"],
                },
            ),
            NativeToolSpec(
                name="web.search",
                description="Discover current web sources through SearXNG, Brave, or a no-key DuckDuckGo fallback and report the provider used.",
                category="web",
                aliases=("internet search", "search web", "online research"),
                input_schema={
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                        "limit": {"type": "integer", "minimum": 1, "maximum": 20},
                    },
                    "required": ["query"],
                },
            ),
            NativeToolSpec(
                name="web.image_search",
                description="Search for visual references with SearXNG image search or DDGS and return thumbnails, source pages, dimensions, and provider proof.",
                category="web",
                capabilities=("search.images", "visual.reference"),
                aliases=("image search", "find images", "visual search", "search screenshots"),
                input_schema={
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                        "limit": {"type": "integer", "minimum": 1, "maximum": 30},
                        "region": {"type": "string"},
                        "safeSearch": {"type": "string", "enum": ["on", "moderate", "off"]},
                        "timeLimit": {"type": "string", "enum": ["day", "week", "month", "year", ""]},
                        "size": {"type": "string"},
                        "color": {"type": "string"},
                        "typeImage": {"type": "string"},
                        "layout": {"type": "string"},
                        "license": {"type": "string"},
                    },
                    "required": ["query"],
                },
            ),
            NativeToolSpec(
                name="ui.inspiration.search",
                description="Find interface inspiration as a visual result board, enriched for product surface, platform, style, color, and layout instead of returning generic text links.",
                category="design",
                capabilities=("search.images", "ui.reference", "visual.board"),
                aliases=("ui inspiration", "design inspiration", "interface references", "find dashboard examples", "ux screenshots"),
                input_schema={
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                        "surface": {"type": "string"},
                        "platform": {"type": "string"},
                        "style": {"type": "string"},
                        "color": {"type": "string"},
                        "layout": {"type": "string"},
                        "limit": {"type": "integer", "minimum": 1, "maximum": 24},
                    },
                    "required": ["query"],
                },
            ),
            NativeToolSpec(
                name="web.fetch",
                description="Retrieve one URL and extract bounded readable text without browser automation.",
                category="web",
                aliases=("open url", "read webpage", "extract page"),
                input_schema={
                    "type": "object",
                    "properties": {
                        "url": {"type": "string"},
                        "maxChars": {"type": "integer", "minimum": 200, "maximum": 100000},
                    },
                    "required": ["url"],
                },
            ),
            NativeToolSpec(
                name="preview.inspect",
                description="Inspect a preview URL, report reachability, final URL, title, and a readable excerpt.",
                category="preview",
                capabilities=("browser.navigate", "page.inspect"),
                aliases=("preview", "open preview", "check page", "smoke page", "browser_preview"),
                input_schema={
                    "type": "object",
                    "properties": {"url": {"type": "string"}},
                    "required": ["url"],
                },
            ),
            NativeToolSpec(
                name="preview.screenshot",
                description="Capture a real PNG from a URL with Playwright or Chromium and return dimensions, SHA-256, and engine proof.",
                category="preview",
                mutability_class="artifact_write",
                capabilities=("browser.navigate", "image.capture", "artifact.write"),
                aliases=("screenshot", "capture page", "visual proof", "browser capture", "browser_screenshot"),
                input_schema={
                    "type": "object",
                    "properties": {
                        "url": {"type": "string"},
                        "outputPath": {"type": "string"},
                        "fullPage": {"type": "boolean"},
                        "width": {"type": "integer", "minimum": 320, "maximum": 3840},
                        "height": {"type": "integer", "minimum": 240, "maximum": 2160},
                        "waitFor": {"type": "string"},
                        "delayMs": {"type": "integer", "minimum": 0, "maximum": 10000},
                        "waitUntil": {"type": "string", "enum": ["domcontentloaded", "load", "networkidle"]},
                    },
                    "required": ["url"],
                },
            ),
            NativeToolSpec(
                name="preview.annotate",
                description="Capture a preview, draw an operator-selected rectangle and comment, create a cropped region, and write a W3C-shaped annotation receipt with hashes.",
                category="preview",
                mutability_class="artifact_write",
                capabilities=("browser.navigate", "image.capture", "image.region", "annotation.write", "artifact.write"),
                parallel_safe=False,
                aliases=("annotate preview", "select ui region", "comment on screenshot", "capture selected region", "ui annotation"),
                input_schema={
                    "type": "object",
                    "properties": {
                        "url": {"type": "string"},
                        "rectangle": {"type": "object"},
                        "comment": {"type": "string"},
                        "viewport": {"type": "object"},
                        "outputDir": {"type": "string"},
                        "delayMs": {"type": "integer", "minimum": 0, "maximum": 10000},
                    },
                    "required": ["url", "rectangle"],
                },
            ),
            NativeToolSpec(
                name="video.inspect",
                description="Inspect a local video with FFprobe and return verified duration, streams, codecs, dimensions, frame rate, audio presence, and SHA-256.",
                category="video",
                capabilities=("video.metadata", "media.probe"),
                aliases=("inspect video", "video metadata", "probe video", "ffprobe"),
                input_schema={
                    "type": "object",
                    "properties": {"path": {"type": "string"}},
                    "required": ["path"],
                },
            ),
            NativeToolSpec(
                name="video.digest",
                description="Convert a video into model-readable timestamped frames, scene-change frames, a storyboard, audio, optional local Whisper transcript, and a JSON manifest.",
                category="video",
                mutability_class="artifact_write",
                capabilities=("video.frames", "video.scenes", "audio.extract", "artifact.write"),
                parallel_safe=False,
                aliases=("analyze video", "video storyboard", "video keyframes", "decode video", "video evidence"),
                input_schema={
                    "type": "object",
                    "properties": {
                        "path": {"type": "string"},
                        "outputDir": {"type": "string"},
                        "maxFrames": {"type": "integer", "minimum": 1, "maximum": 36},
                        "maxSceneFrames": {"type": "integer", "minimum": 0, "maximum": 24},
                        "sceneThreshold": {"type": "number", "minimum": 0.05, "maximum": 0.95},
                        "sceneScanSeconds": {"type": "integer", "minimum": 1, "maximum": 3600},
                        "extractAudio": {"type": "boolean"},
                        "transcribe": {"type": "string", "enum": ["auto", "none", "local"]},
                        "whisperModel": {"type": "string"},
                        "timeoutSeconds": {"type": "integer", "minimum": 1, "maximum": 7200},
                    },
                    "required": ["path"],
                },
            ),
            NativeToolSpec(
                name="nas.message.send",
                description="Send an atomic NAS mailbox message with parallel, deduplicated, resumable attachments.",
                category="messaging",
                mutability_class="external_write",
                capabilities=("message.send", "file.transfer", "checksum.verify"),
                parallel_safe=False,
                aliases=("send to nas", "nas message", "upload attachments"),
                input_schema={
                    "type": "object",
                    "properties": {
                        "sender": {"type": "string"},
                        "recipient": {"type": "string"},
                        "message": {"type": "string"},
                        "attachments": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["recipient", "message"],
                },
            ),
            NativeToolSpec(
                name="nas.message.receive",
                description="Receive NAS mailbox messages and materialize verified attachments into a local output directory.",
                category="messaging",
                mutability_class="artifact_write",
                capabilities=("message.receive", "file.materialize", "checksum.verify"),
                parallel_safe=False,
                aliases=("receive from nas", "nas inbox", "download attachments"),
                input_schema={
                    "type": "object",
                    "properties": {
                        "recipient": {"type": "string"},
                        "outputDir": {"type": "string"},
                        "limit": {"type": "integer", "minimum": 1, "maximum": 100},
                        "acknowledge": {"type": "boolean"},
                    },
                    "required": ["recipient", "outputDir"],
                },
            ),
            NativeToolSpec(
                name="nas.file.send",
                description="Transfer one file to the NAS content-addressed store with resume, deduplication, and checksum proof.",
                category="files",
                mutability_class="external_write",
                capabilities=("file.transfer", "transfer.resume", "transfer.deduplicate", "checksum.verify"),
                parallel_safe=False,
                aliases=("content addressed file", "deduplicated file blob"),
                input_schema={
                    "type": "object",
                    "properties": {"path": {"type": "string"}},
                    "required": ["path"],
                },
            ),
            NativeToolSpec(
                name="nas.transfer",
                description="Copy one file, a filtered folder, or a multi-entry manifest to the NAS in one blocking call with strict route validation, resume-safe copying, transferred-file verification, and one receipt.",
                category="files",
                mutability_class="external_write",
                capabilities=("file.transfer", "directory.transfer", "batch.transfer", "transfer.resume", "checksum.verify", "receipt.write"),
                parallel_safe=False,
                aliases=("transfer to nas", "copy folder to nas", "upload to nas", "nas fast transfer", "send files to nas"),
                input_schema={
                    "type": "object",
                    "properties": {
                        "source": {"type": "string"},
                        "manifest": {"type": "string"},
                        "destination": {"type": "string"},
                        "destinationRoot": {"type": "string"},
                        "includeAll": {"type": "boolean"},
                        "timeoutSeconds": {"type": "integer", "minimum": 1, "maximum": 86400},
                    },
                },
            ),
        ]

    def _availability(self, spec: NativeToolSpec) -> tuple[bool, str]:
        if spec.name.startswith("codex.assets") or spec.name.startswith("skill.live"):
            codex_home = Path.home() / ".codex"
            return (
                (True, f"Codex home detected: {codex_home}")
                if codex_home.exists()
                else (False, f"Codex home not found: {codex_home}")
            )
        if spec.name.startswith("nas."):
            if spec.name == "nas.transfer":
                try:
                    discovered, route = discover_nas_projects_root(
                        self.nas_root,
                        allow_local_root=self.allow_local_nas_root,
                    )
                except NasTransferError as exc:
                    return False, str(exc)
                if discovered is not None:
                    return True, f"NAS transfer root: {discovered} ({route})"
                return False, "Set a valid UNC or mapped-network NAS projects root."
            if self.nas_root is None:
                return False, "Set NEYVIA_NAS_ROOT or mount the configured NAS project root."
            return True, f"NAS bridge root: {self.nas_root}"
        if spec.name in {"web.image_search", "ui.inspiration.search"}:
            searxng = str(os.environ.get("NEYVIA_SEARXNG_URL") or os.environ.get("FLUXIO_SEARXNG_URL") or "").strip()
            if searxng:
                return True, "SearXNG visual search is configured."
            try:
                ddgs_available = importlib.util.find_spec("ddgs") is not None
            except ModuleNotFoundError:
                ddgs_available = False
            if ddgs_available:
                return True, "DDGS visual metasearch is available."
            return False, "Install the project dependencies with `uv sync` to enable DDGS visual search, or configure NEYVIA_SEARXNG_URL."
        if spec.name == "preview.annotate":
            try:
                playwright_available = importlib.util.find_spec("playwright.sync_api") is not None
            except ModuleNotFoundError:
                playwright_available = False
            if playwright_available:
                return True, "Playwright is available for annotated capture and region proof."
            return False, "Playwright is required for annotated preview capture."
        if spec.name == "preview.screenshot":
            try:
                playwright_available = importlib.util.find_spec("playwright.sync_api") is not None
            except ModuleNotFoundError:
                playwright_available = False
            if playwright_available:
                return True, "Playwright package is available; the browser executable is verified at call time."
            for command in ("chromium", "chromium-browser", "google-chrome", "msedge", "chrome"):
                if shutil.which(command):
                    return True, f"{command} is available; launch is verified at call time."
            for candidate in (
                Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
                Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
            ):
                if candidate.exists():
                    return True, f"{candidate.name} is available; launch is verified at call time."
            return False, "No Playwright package or Chromium-family executable was detected."
        if spec.name.startswith("video."):
            return VideoEvidenceBuilder(self.root).availability()
        return True, "Ready"

    def list_tools(
        self,
        *,
        include_unavailable: bool = True,
        include_schemas: bool = False,
    ) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for spec in self._specs.values():
            available, detail = self._availability(spec)
            if not available and not include_unavailable:
                continue
            spec_payload = asdict(spec)
            spec_payload.pop("input_schema", None)
            row = {
                **spec_payload,
                "available": available,
                "availabilityDetail": detail,
            }
            if include_schemas:
                row["inputSchema"] = spec.input_schema
            rows.append(row)
        return rows

    def search(self, query: str, *, limit: int = 5) -> list[dict[str, Any]]:
        terms = {term for term in re.findall(r"[a-z0-9]+", str(query).lower()) if len(term) > 1}
        scored: list[tuple[int, dict[str, Any]]] = []
        for row in self.list_tools(include_unavailable=True):
            haystack = " ".join(
                [row["name"], row["description"], row["category"], *row.get("aliases", [])]
            ).lower()
            score = sum(4 if term in row["name"] else 1 for term in terms if term in haystack)
            if not terms or score:
                scored.append((score, row))
        scored.sort(key=lambda item: (-item[0], item[1]["name"]))
        return [row for _, row in scored[: max(1, min(int(limit), 20))]]

    def describe(self, name: str) -> dict[str, Any]:
        spec = self._specs.get(str(name or "").strip())
        if spec is None:
            raise KeyError(f"Unknown Neyvia native tool: {name}")
        available, detail = self._availability(spec)
        spec_payload = asdict(spec)
        spec_payload.pop("input_schema", None)
        return {**spec_payload, "inputSchema": spec.input_schema, "available": available, "availabilityDetail": detail}

    def call(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        tool_name = str(name or "").strip()
        spec = self._specs.get(tool_name)
        if spec is None or tool_name not in self._handlers:
            raise KeyError(f"Unknown Neyvia native tool: {name}")
        available, detail = self._availability(spec)
        started = time.perf_counter()
        receipt = NativeToolReceipt(tool=tool_name, ok=False, status="failed", duration_ms=0)
        try:
            if not available:
                raise RuntimeError(detail)
            payload = dict(arguments or {})
            self._validate_arguments(spec, payload)
            result = self._handlers[tool_name](payload)
            receipt.ok = True
            receipt.status = "completed"
            receipt.result = result
            receipt.artifacts = [str(item) for item in result.get("artifacts", []) if str(item).strip()]
        except Exception as exc:
            receipt.error = str(exc)
        receipt.duration_ms = max(1, int((time.perf_counter() - started) * 1000))
        path = self.receipt_root / f"{receipt.receipt_id}_{_slug(tool_name)}.json"
        receipt.receipt_path = str(path)
        payload = asdict(receipt)
        _atomic_json(path, payload)
        return payload

    def _validate_arguments(self, spec: NativeToolSpec, payload: dict[str, Any]) -> None:
        required = list(spec.input_schema.get("required") or [])
        missing = [field for field in required if payload.get(field) is None or payload.get(field) == ""]
        if missing:
            raise ValueError(f"Missing required tool argument(s): {', '.join(missing)}")
        properties = dict(spec.input_schema.get("properties") or {})
        for field_name, value in payload.items():
            field_schema = properties.get(field_name)
            if field_schema is None:
                continue
            self._validate_value(field_name, value, field_schema)

    def _validate_value(self, field_name: str, value: Any, schema: dict[str, Any]) -> None:
        expected = str(schema.get("type") or "")
        type_ok = {
            "string": isinstance(value, str),
            "integer": isinstance(value, int) and not isinstance(value, bool),
            "number": isinstance(value, (int, float)) and not isinstance(value, bool),
            "boolean": isinstance(value, bool),
            "array": isinstance(value, list),
            "object": isinstance(value, dict),
        }.get(expected, True)
        if not type_ok:
            raise ValueError(f"Tool argument '{field_name}' must be {expected}.")
        allowed = list(schema.get("enum") or [])
        if allowed and value not in allowed:
            raise ValueError(f"Tool argument '{field_name}' must be one of: {', '.join(map(str, allowed))}.")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if "minimum" in schema and value < schema["minimum"]:
                raise ValueError(f"Tool argument '{field_name}' must be at least {schema['minimum']}.")
            if "maximum" in schema and value > schema["maximum"]:
                raise ValueError(f"Tool argument '{field_name}' must be at most {schema['maximum']}.")
        if isinstance(value, list) and isinstance(schema.get("items"), dict):
            for index, item in enumerate(value):
                self._validate_value(f"{field_name}[{index}]", item, schema["items"])

    def snapshot(self) -> dict[str, Any]:
        tools = self.list_tools(include_unavailable=True)
        return {
            "schema": TOOL_CATALOG_SCHEMA,
            "runtimeId": "neyvia-native-tools",
            "label": "Neyvia Native Tools",
            "ready": sum(1 for item in tools if item["available"]),
            "total": len(tools),
            "tools": tools,
            "protocolVersion": TOOL_PROTOCOL_VERSION,
            "discovery": {
                "search": "tool.search",
                "describe": "tool.describe",
                "call": "tool.call",
                "flow": ["search", "describe", "validate", "policy", "call", "receipt"],
                "schemasDeferred": True,
            },
        }

    def _workspace_search(self, args: dict[str, Any]) -> dict[str, Any]:
        rows = search_workspace(
            self.root,
            str(args["query"]),
            include_glob=str(args.get("includeGlob") or "**/*"),
            max_results=max(1, min(int(args.get("maxResults") or 25), 200)),
        )
        return {"query": args["query"], "count": len(rows), "matches": rows}

    def _context_engine(self, args: dict[str, Any]) -> DurableContextEngine:
        maximum = int(args.get("maxContextTokens") or 400000)
        reserve = min(20000, max(1000, maximum // 10))
        return DurableContextEngine(
            self.root,
            str(args["sessionId"]),
            max_context_tokens=maximum,
            reserve_tokens=reserve,
        )

    def _context_search(self, args: dict[str, Any]) -> dict[str, Any]:
        engine = self._context_engine(args)
        matches = engine.search(str(args["query"]), limit=int(args.get("limit") or 20))
        return {"query": str(args["query"]), "matches": matches, "status": engine.status()}

    def _context_bundle(self, args: dict[str, Any]) -> dict[str, Any]:
        engine = self._context_engine(args)
        return engine.build_bundle(
            str(args.get("query") or ""),
            token_budget=int(args.get("tokenBudget") or 0) or None,
        )

    def _context_compact(self, args: dict[str, Any]) -> dict[str, Any]:
        engine = self._context_engine(args)
        result = engine.compact(
            focus=str(args.get("focus") or ""),
            target_ratio=float(args.get("targetRatio") or 0.25),
        )
        receipt_path = str(result.get("receiptPath") or "")
        return {**result, "artifacts": [receipt_path] if receipt_path else []}

    def _orchestration_compile(self, args: dict[str, Any]) -> dict[str, Any]:
        plan = compile_neyvia_program(str(args["source"]))
        requested = str(args.get("outputPath") or "").strip()
        if requested:
            output = Path(requested).expanduser()
            if not output.is_absolute():
                output = self.root / output
            output = output.resolve()
            try:
                output.relative_to(self.root)
            except ValueError as exc:
                raise ValueError("Compiled orchestration output must stay inside the workspace.") from exc
        else:
            output = self.root / ".agent_control" / "orchestration" / f"{plan['planHash']}.json"
        _atomic_json(output, plan)
        return {**plan, "artifactPath": str(output), "artifacts": [str(output)]}

    def _codex_assets_inspect(self, args: dict[str, Any]) -> dict[str, Any]:
        importer = CodexAssetImporter(self.root, args.get("codexHome") or None)
        return importer.audit()

    def _codex_assets_import(self, args: dict[str, Any]) -> dict[str, Any]:
        importer = CodexAssetImporter(self.root, args.get("codexHome") or None)
        receipt = importer.import_assets()
        artifacts = [str(receipt["catalogPath"])]
        return {**receipt, "artifacts": artifacts}

    def _web_search(self, args: dict[str, Any]) -> dict[str, Any]:
        query = str(args["query"]).strip()
        limit = max(1, min(int(args.get("limit") or 8), 20))
        searxng = str(os.environ.get("NEYVIA_SEARXNG_URL") or os.environ.get("FLUXIO_SEARXNG_URL") or "").rstrip("/")
        if searxng:
            url = f"{searxng}/search?{urllib.parse.urlencode({'q': query, 'format': 'json'})}"
            data, _ = _request(url, headers={"Accept": "application/json"})
            payload = json.loads(data.decode("utf-8", errors="replace"))
            results = [
                {"title": item.get("title", ""), "url": item.get("url", ""), "snippet": item.get("content", "")}
                for item in list(payload.get("results") or [])[:limit]
            ]
            return {"query": query, "provider": "searxng", "results": results}

        brave_key = str(os.environ.get("BRAVE_SEARCH_API_KEY") or "").strip()
        if brave_key:
            url = f"https://api.search.brave.com/res/v1/web/search?{urllib.parse.urlencode({'q': query, 'count': limit})}"
            data, _ = _request(url, headers={"Accept": "application/json", "X-Subscription-Token": brave_key})
            payload = json.loads(data.decode("utf-8", errors="replace"))
            results = [
                {"title": item.get("title", ""), "url": item.get("url", ""), "snippet": item.get("description", "")}
                for item in list(payload.get("web", {}).get("results") or [])[:limit]
            ]
            return {"query": query, "provider": "brave", "results": results}

        url = f"https://html.duckduckgo.com/html/?{urllib.parse.urlencode({'q': query})}"
        data, _ = _request(url)
        parser = _DuckDuckGoParser()
        parser.feed(data.decode("utf-8", errors="replace"))
        results = parser.results[:limit]
        if not results:
            raise RuntimeError("DuckDuckGo returned no normalized search results.")
        return {"query": query, "provider": "duckduckgo-html", "results": results}

    @staticmethod
    def _normalize_image_result(item: dict[str, Any]) -> dict[str, Any]:
        image_url = str(item.get("image") or item.get("img_src") or item.get("content") or "").strip()
        thumbnail = str(item.get("thumbnail") or item.get("thumbnail_src") or image_url).strip()
        source_url = str(item.get("url") or item.get("source_url") or item.get("href") or image_url).strip()
        source = str(item.get("source") or item.get("engine") or "").strip()
        try:
            source_domain = urllib.parse.urlparse(source_url).netloc.lower().removeprefix("www.")
        except ValueError:
            source_domain = ""
        return {
            "title": str(item.get("title") or item.get("name") or source_domain or "Visual reference").strip(),
            "image": image_url,
            "thumbnail": thumbnail,
            "url": source_url,
            "width": int(item.get("width") or 0),
            "height": int(item.get("height") or 0),
            "source": source,
            "sourceDomain": source_domain,
        }

    def _web_image_search(self, args: dict[str, Any]) -> dict[str, Any]:
        query = str(args["query"]).strip()
        limit = max(1, min(int(args.get("limit") or 12), 30))
        safe_search = str(args.get("safeSearch") or "moderate").strip().lower()
        searxng = str(os.environ.get("NEYVIA_SEARXNG_URL") or os.environ.get("FLUXIO_SEARXNG_URL") or "").rstrip("/")
        if searxng:
            params = {
                "q": query,
                "format": "json",
                "categories": "images",
                "safesearch": {"off": 0, "moderate": 1, "on": 2}.get(safe_search, 1),
            }
            time_limit = str(args.get("timeLimit") or "").strip().lower()
            if time_limit:
                params["time_range"] = {"day": "day", "week": "day", "month": "month", "year": "year"}.get(time_limit, time_limit)
            data, _ = _request(f"{searxng}/search?{urllib.parse.urlencode(params)}", headers={"Accept": "application/json"})
            payload = json.loads(data.decode("utf-8", errors="replace"))
            rows = [self._normalize_image_result(dict(item)) for item in list(payload.get("results") or [])]
            results = [row for row in rows if row["image"]][:limit]
            if results:
                return {"query": query, "provider": "searxng-images", "results": results}

        try:
            from ddgs import DDGS
        except ImportError as exc:  # pragma: no cover - covered by availability gate
            raise RuntimeError("DDGS visual search is not installed. Run `uv sync` or configure NEYVIA_SEARXNG_URL.") from exc

        ddgs_args: dict[str, Any] = {
            "query": query,
            "region": str(args.get("region") or "us-en"),
            "safesearch": safe_search,
            "max_results": limit,
        }
        option_map = {
            "timeLimit": "timelimit",
            "size": "size",
            "color": "color",
            "typeImage": "type_image",
            "layout": "layout",
            "license": "license_image",
        }
        for source_key, target_key in option_map.items():
            value = str(args.get(source_key) or "").strip()
            if value:
                ddgs_args[target_key] = {"day": "d", "week": "w", "month": "m", "year": "y"}.get(value.lower(), value)
        with DDGS() as search:
            raw_results = list(search.images(**ddgs_args))
        results = [self._normalize_image_result(dict(item)) for item in raw_results]
        results = [row for row in results if row["image"]][:limit]
        if not results:
            raise RuntimeError("Visual search returned no normalized image results.")
        return {"query": query, "provider": "ddgs-images", "results": results}

    def _ui_inspiration_search(self, args: dict[str, Any]) -> dict[str, Any]:
        query = str(args["query"]).strip()
        facets = {
            "surface": str(args.get("surface") or "product interface").strip(),
            "platform": str(args.get("platform") or "desktop web app").strip(),
            "style": str(args.get("style") or "").strip(),
            "color": str(args.get("color") or "").strip(),
            "layout": str(args.get("layout") or "").strip(),
        }
        enriched_query = " ".join(
            value for value in (
                query,
                facets["surface"],
                facets["platform"],
                facets["style"],
                "UI UX interface screenshot design inspiration",
            ) if value
        )
        search_args = {
            "query": enriched_query,
            "limit": max(1, min(int(args.get("limit") or 12), 24)),
            "safeSearch": "moderate",
            "color": facets["color"],
            "layout": facets["layout"],
        }
        payload = self._web_image_search(search_args)
        return {
            "query": query,
            "searchQuery": enriched_query,
            "provider": payload["provider"],
            "facets": facets,
            "results": payload["results"],
            "resultCount": len(payload["results"]),
            "boardType": "ui-inspiration",
        }

    def _web_fetch(self, args: dict[str, Any]) -> dict[str, Any]:
        url = str(args["url"]).strip()
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in {"http", "https"}:
            raise ValueError("web.fetch accepts only http:// or https:// URLs")
        data, response = _request(url)
        content_type = str(response.headers.get("Content-Type") or "")
        charset = response.headers.get_content_charset() or "utf-8"
        decoded = data.decode(charset, errors="replace")
        max_chars = max(200, min(int(args.get("maxChars") or 20000), 100000))
        if "html" in content_type.lower() or "<html" in decoded[:500].lower():
            parser = _ReadableHtmlParser()
            parser.feed(decoded)
            text = parser.readable_text()
            title = parser.title
        else:
            text = decoded.strip()
            title = ""
        return {
            "url": url,
            "finalUrl": response.geturl(),
            "status": int(getattr(response, "status", 200)),
            "contentType": content_type,
            "title": html.unescape(title),
            "text": text[:max_chars],
            "truncated": len(text) > max_chars,
        }

    def _preview_inspect(self, args: dict[str, Any]) -> dict[str, Any]:
        result = self._web_fetch({"url": args["url"], "maxChars": 4000})
        return {**result, "reachable": 200 <= int(result["status"]) < 400, "previewType": "http"}

    def _screenshot_output_path(self, requested: object) -> Path:
        if requested:
            candidate = Path(str(requested)).expanduser()
            if not candidate.is_absolute():
                candidate = self.root / candidate
            resolved = candidate.resolve()
            try:
                resolved.relative_to(self.root)
            except ValueError as exc:
                raise ValueError("Screenshot output must stay inside the workspace root.") from exc
            return resolved
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        return self.root / ".agent_control" / "mission_artifacts" / "native_tools" / "screenshots" / f"preview-{stamp}-{uuid.uuid4().hex[:6]}.png"

    @staticmethod
    def _png_dimensions(path: Path) -> tuple[int, int]:
        data = path.read_bytes()[:24]
        if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n":
            return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
        return 0, 0

    @contextmanager
    def _capture_page(self, *, width: int, height: int):
        if self.browser_runtime is not None:
            with self.browser_runtime.page(width=width, height=height) as (page, reused):
                yield page, reused, "playwright-persistent"
            return

        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            preflight = build_browser_dependency_preflight(self.root)
            executable = str(preflight.get("chromeExecutable") or "").strip()
            launch_options: dict[str, Any] = {"headless": True}
            if executable:
                launch_options["executable_path"] = executable
            browser = playwright.chromium.launch(**launch_options)
            context = browser.new_context(viewport={"width": width, "height": height})
            try:
                yield context.new_page(), False, "playwright"
            finally:
                context.close()
                browser.close()

    def _preview_screenshot(self, args: dict[str, Any]) -> dict[str, Any]:
        url = str(args["url"]).strip()
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in {"http", "https", "file"}:
            raise ValueError("preview.screenshot accepts http://, https://, or file:// URLs")
        output = self._screenshot_output_path(args.get("outputPath"))
        output.parent.mkdir(parents=True, exist_ok=True)
        width = max(320, min(int(args.get("width") or 1440), 3840))
        height = max(240, min(int(args.get("height") or 1000), 2160))
        full_page = bool(args.get("fullPage", True))
        wait_for = str(args.get("waitFor") or "").strip()
        delay_ms = max(0, min(int(args.get("delayMs") if args.get("delayMs") is not None else 350), 10000))
        wait_until = str(args.get("waitUntil") or "domcontentloaded").strip().lower()
        errors: list[str] = []
        engine = ""
        browser_runtime: dict[str, Any] = {}

        if importlib.util.find_spec("playwright.sync_api") is not None:
            try:
                with self._capture_page(width=width, height=height) as (page, reused, page_engine):
                    page.goto(url, wait_until=wait_until, timeout=30000)
                    if wait_for:
                        page.wait_for_selector(wait_for, state="visible", timeout=15000)
                    elif delay_ms:
                        page.wait_for_timeout(delay_ms)
                    page.screenshot(path=str(output), full_page=full_page)
                    engine = page_engine
                    if self.browser_runtime is not None:
                        browser_runtime = self.browser_runtime.snapshot(reused=reused)
            except Exception as exc:  # pragma: no cover - environment-specific fallback
                errors.append(f"Playwright: {exc}")

        if not output.is_file():
            preflight = build_browser_dependency_preflight(self.root)
            executable = str(preflight.get("chromeExecutable") or "").strip()
            if not executable:
                raise RuntimeError("; ".join(errors + [str(preflight.get("error") or "No Chromium executable found")]))
            command = [
                executable,
                "--headless=new",
                "--disable-gpu",
                "--hide-scrollbars",
                "--no-first-run",
                f"--window-size={width},{height}",
                f"--virtual-time-budget={delay_ms}",
                f"--screenshot={output}",
                url,
            ]
            completed = subprocess.run(
                command,
                cwd=str(self.root),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=45,
                check=False,
                **hidden_windows_subprocess_kwargs(),
            )
            if completed.returncode != 0 or not output.is_file():
                detail = (completed.stderr or completed.stdout).strip()
                raise RuntimeError("; ".join(errors + [detail or "Chromium screenshot failed"]))
            engine = "chromium-headless"

        image_width, image_height = self._png_dimensions(output)
        return {
            "url": url,
            "path": str(output),
            "sha256": _sha256(output),
            "sizeBytes": output.stat().st_size,
            "width": image_width,
            "height": image_height,
            "engine": engine,
            "fullPage": full_page if engine.startswith("playwright") else False,
            "browserRuntime": browser_runtime,
            "fallbackErrors": errors,
            "artifacts": [str(output)],
        }

    def _annotation_output_dir(self, requested: object) -> Path:
        if requested:
            candidate = Path(str(requested)).expanduser()
            if not candidate.is_absolute():
                candidate = self.root / candidate
            resolved = candidate.resolve()
            try:
                resolved.relative_to(self.root)
            except ValueError as exc:
                raise ValueError("Annotation output must stay inside the workspace root.") from exc
            return resolved
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        return self.root / ".agent_control" / "mission_artifacts" / "native_tools" / "annotations" / f"preview-{stamp}-{uuid.uuid4().hex[:6]}"

    @staticmethod
    def _normalize_percentage_rectangle(rectangle: dict[str, Any]) -> dict[str, float]:
        x = max(0.0, min(100.0, float(rectangle.get("x") or 0)))
        y = max(0.0, min(100.0, float(rectangle.get("y") or 0)))
        width = max(0.5, min(100.0 - x, float(rectangle.get("width") or rectangle.get("w") or 0.5)))
        height = max(0.5, min(100.0 - y, float(rectangle.get("height") or rectangle.get("h") or 0.5)))
        return {"x": round(x, 3), "y": round(y, 3), "width": round(width, 3), "height": round(height, 3)}

    def _preview_annotate(self, args: dict[str, Any]) -> dict[str, Any]:
        url = str(args["url"]).strip()
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in {"http", "https", "file"}:
            raise ValueError("preview.annotate accepts http://, https://, or file:// URLs")
        rectangle = self._normalize_percentage_rectangle(dict(args.get("rectangle") or {}))
        viewport = dict(args.get("viewport") or {})
        width = max(320, min(int(viewport.get("width") or 1440), 3840))
        height = max(240, min(int(viewport.get("height") or 1000), 2160))
        comment = str(args.get("comment") or "Selected UI region").strip() or "Selected UI region"
        delay_ms = max(0, min(int(args.get("delayMs") if args.get("delayMs") is not None else 350), 10000))
        output_dir = self._annotation_output_dir(args.get("outputDir"))
        output_dir.mkdir(parents=True, exist_ok=True)
        base_path = output_dir / "preview.png"
        annotated_path = output_dir / "annotated.png"
        crop_path = output_dir / "region.png"
        receipt_path = output_dir / "annotation.json"

        browser_runtime: dict[str, Any] = {}
        with self._capture_page(width=width, height=height) as (page, reused, engine):
            page.goto(url, wait_until="domcontentloaded", timeout=30000)
            if delay_ms:
                page.wait_for_timeout(delay_ms)
            page.screenshot(path=str(base_path), full_page=False)
            clip = {
                "x": max(0.0, width * rectangle["x"] / 100),
                "y": max(0.0, height * rectangle["y"] / 100),
                "width": max(1.0, width * rectangle["width"] / 100),
                "height": max(1.0, height * rectangle["height"] / 100),
            }
            clip["width"] = min(clip["width"], width - clip["x"])
            clip["height"] = min(clip["height"], height - clip["y"])
            page.screenshot(path=str(crop_path), clip=clip)
            page.evaluate(
                """
                ({ rectangle, comment }) => {
                  const overlay = document.createElement('div');
                  overlay.setAttribute('data-neyvia-annotation-proof', 'true');
                  Object.assign(overlay.style, {
                    position: 'fixed', zIndex: '2147483647', pointerEvents: 'none',
                    left: `${rectangle.x}%`, top: `${rectangle.y}%`,
                    width: `${rectangle.width}%`, height: `${rectangle.height}%`,
                    border: '3px solid #f2b84b', borderRadius: '8px',
                    boxShadow: '0 0 0 9999px rgba(7,16,31,.34), 0 0 24px rgba(32,102,255,.55)',
                    boxSizing: 'border-box'
                  });
                  const label = document.createElement('span');
                  label.textContent = comment.slice(0, 120);
                  Object.assign(label.style, {
                    position: 'absolute', left: '0', bottom: '100%', marginBottom: '6px',
                    maxWidth: '360px', padding: '6px 9px', borderRadius: '6px',
                    background: '#07101f', color: '#ffffff', font: '600 12px/1.35 system-ui',
                    boxShadow: '0 6px 18px rgba(0,0,0,.28)'
                  });
                  overlay.appendChild(label);
                  document.documentElement.appendChild(overlay);
                }
                """,
                {"rectangle": rectangle, "comment": comment},
            )
            page.screenshot(path=str(annotated_path), full_page=False)
            if self.browser_runtime is not None:
                browser_runtime = self.browser_runtime.snapshot(reused=reused)

        annotation = {
            "@context": "http://www.w3.org/ns/anno.jsonld",
            "id": f"urn:neyvia:annotation:{uuid.uuid4().hex}",
            "type": "Annotation",
            "created": _utc_now(),
            "body": {"type": "TextualBody", "purpose": "commenting", "value": comment},
            "target": {
                "source": url,
                "selector": {
                    "type": "FragmentSelector",
                    "conformsTo": "http://www.w3.org/TR/media-frags/",
                    "value": f"xywh=percent:{rectangle['x']},{rectangle['y']},{rectangle['width']},{rectangle['height']}",
                },
            },
            "geometry": {"type": "RECTANGLE", "unit": "percent", **rectangle},
            "viewport": {"width": width, "height": height},
            "evidence": {
                "preview": str(base_path),
                "annotated": str(annotated_path),
                "region": str(crop_path),
            },
        }
        _atomic_json(receipt_path, annotation)
        artifacts = [base_path, annotated_path, crop_path, receipt_path]
        return {
            "url": url,
            "comment": comment,
            "rectangle": rectangle,
            "viewport": {"width": width, "height": height},
            "engine": engine,
            "browserRuntime": browser_runtime,
            "annotation": annotation,
            "paths": annotation["evidence"],
            "sha256": {path.name: _sha256(path) for path in artifacts},
            "artifacts": [str(path) for path in artifacts],
        }

    def _skill_live_read(self, args: dict[str, Any]) -> dict[str, Any]:
        return read_codex_skill_file(args)

    def _skill_live_iterate(self, args: dict[str, Any]) -> dict[str, Any]:
        result = iterate_codex_skill_file(args, self.root)
        result["artifacts"] = [
            str(path)
            for path in (result.get("receiptPath"), result.get("backupPath"))
            if str(path or "").strip()
        ]
        return result

    def _video_inspect(self, args: dict[str, Any]) -> dict[str, Any]:
        return VideoEvidenceBuilder(self.root).inspect(args["path"])

    def _video_digest(self, args: dict[str, Any]) -> dict[str, Any]:
        return VideoEvidenceBuilder(self.root).digest(args)

    def _bridge(self) -> NasBridge:
        if self.nas_root is None:
            raise RuntimeError("NAS root is not configured.")
        return NasBridge(self.root, self.nas_root)

    def _nas_message_send(self, args: dict[str, Any]) -> dict[str, Any]:
        return self._bridge().send_message(
            sender=str(args.get("sender") or "local"),
            recipient=str(args["recipient"]),
            message=str(args["message"]),
            attachments=[str(item) for item in list(args.get("attachments") or [])],
        )

    def _nas_message_receive(self, args: dict[str, Any]) -> dict[str, Any]:
        return self._bridge().receive_messages(
            recipient=str(args["recipient"]),
            output_dir=str(args["outputDir"]),
            limit=int(args.get("limit") or 20),
            acknowledge=bool(args.get("acknowledge", False)),
        )

    def _nas_file_send(self, args: dict[str, Any]) -> dict[str, Any]:
        result = self._bridge().send_file(str(args["path"]))
        result["artifacts"] = [result["blobPath"]]
        return result

    def _nas_transfer(self, args: dict[str, Any]) -> dict[str, Any]:
        source = str(args.get("source") or "").strip()
        manifest = str(args.get("manifest") or "").strip()
        if bool(source) == bool(manifest):
            raise ValueError("nas.transfer requires exactly one of source or manifest")
        transfer = NasTransfer(
            self.root,
            self.nas_root,
            allow_local_nas_root=self.allow_local_nas_root,
        )
        if manifest:
            return transfer.send_manifest(
                manifest,
                destination_root=str(args["destinationRoot"]) if args.get("destinationRoot") else None,
                timeout_seconds=int(args.get("timeoutSeconds") or 1800),
                include_all=bool(args.get("includeAll", False)),
            )
        return transfer.send(
            source,
            destination=str(args["destination"]) if args.get("destination") else None,
            timeout_seconds=int(args.get("timeoutSeconds") or 1800),
            include_all=bool(args.get("includeAll", False)),
        )


def build_native_tool_snapshot(root: str | Path, nas_root: str | Path | None = None) -> dict[str, Any]:
    return NativeToolRegistry(root, nas_root=nas_root).snapshot()
