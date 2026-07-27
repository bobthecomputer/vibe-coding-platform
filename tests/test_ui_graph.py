"""Unit tests for resident UI graph / compact query surface (no live browser required)."""

from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.ui_graph import (
    Bounds,
    UiGraph,
    UiNode,
    compute_semantic_hash,
    diff_graphs,
    find_nodes,
    format_compact_delta,
)
from grant_agent.ui_observer import UiObserver, flatten_playwright_ax, flatten_cdp_ax_tree
from grant_agent.ui_tools import (
    UiToolSurface,
    describe_api_surface,
    register_with_native_registry,
    register_with_progressive_surface,
    wire_ui_tools,
)
from grant_agent.progressive_tools import ProgressiveToolSurface


def _node(
    node_id: str,
    role: str,
    name: str,
    *,
    states: tuple[str, ...] = (),
    actions: tuple[str, ...] = ("click",),
    x: float = 0,
    y: float = 0,
) -> UiNode:
    return UiNode(
        id=node_id,
        role=role,
        name=name,
        states=states,
        bounds=Bounds(x=x, y=y, w=80, h=24),
        actions=actions,
        source="test",
    )


def test_semantic_hash_ignores_focus_noise() -> None:
    a = _node("n1", "button", "Export", states=("focused",))
    b = _node("n1", "button", "Export", states=())
    assert a.semantic_tuple() == b.semantic_tuple()
    assert compute_semantic_hash([a]) == compute_semantic_hash([b])


def test_graph_delta_added_changed_removed() -> None:
    graph = UiGraph()
    d1 = graph.replace_nodes(
        [
            _node("n1", "button", "Save"),
            _node("n2", "textbox", "Email", actions=("fill",)),
        ]
    )
    assert {delta.kind for delta in d1} == {"added"}
    assert graph.revision == 1
    assert graph.semantic_hash

    d2 = graph.replace_nodes(
        [
            _node("n1", "button", "Save As"),
            _node("n3", "link", "Help"),
        ]
    )
    kinds = {delta.node_id: delta.kind for delta in d2}
    assert kinds["n1"] == "changed"
    assert kinds["n2"] == "removed"
    assert kinds["n3"] == "added"
    assert graph.revision == 2

    text = format_compact_delta(graph)
    assert "rev=2" in text
    assert "+ " in text or "~ " in text
    assert "n2" in text
    assert "{" not in text  # compact lines, not JSON dumps


def test_find_query_language() -> None:
    nodes = [
        _node("n1", "button", "Export CSV"),
        _node("n2", "button", "Cancel"),
        _node("n3", "link", "Export docs"),
    ]
    matches = find_nodes(nodes, 'button[name~="Export"]')
    assert [node.id for node in matches] == ["n1"]
    assert find_nodes(nodes, "Cancel")[0].id == "n2"


def test_ui_tools_compact_find_diff_do_stale() -> None:
    surface = UiToolSurface()
    surface.call(
        "ui.observe",
        {
            "nodes": [
                {
                    "id": "n1",
                    "role": "button",
                    "name": "Export CSV",
                    "actions": ["click"],
                    "states": [],
                    "bounds": {"x": 10, "y": 20, "w": 100, "h": 28},
                },
                {
                    "id": "n2",
                    "role": "textbox",
                    "name": "Email",
                    "actions": ["fill"],
                },
            ]
        },
    )
    found = surface.call("ui.find", {"query": 'button[name~="Export"]'})
    assert found["ok"] is True
    assert found["treeOmitted"] is True
    assert "matches=1" in found["text"]
    assert "n1" in found["text"]
    assert "children" not in found["text"].lower()

    listed = surface.call("ui.ls", {"role": "button"})
    assert "listed=1" in listed["text"]

    got = surface.call("ui.get", {"id": "n1"})
    assert "button" in got["text"] and "Export CSV" in got["text"]

    diff = surface.call("ui.diff", {})
    assert "delta" in diff["text"]
    assert "+ " in diff["text"]

    stale = surface.call("ui.do", {"id": "n1", "action": "click", "ifRev": 0})
    assert stale["ok"] is False
    assert stale["status"] == "stale_state"

    planned = surface.call(
        "ui.do",
        {
            "id": "n1",
            "action": "click",
            "ifRev": surface.graph.revision,
            "ifHash": surface.graph.semantic_hash,
        },
    )
    assert planned["status"] in {"noop", "no_page", "clicked"}
    assert "n1" in planned["text"]

    see = surface.call("ui.see", {"id": "n1"})
    # Without an attached page, crop resolves clip from bounds then fails closed (not a stub).
    assert see["status"] in {"crop_failed", "no_clip", "cropped"}
    assert see["treeOmitted"] is True
    assert "n1" in see["text"]


def test_ui_do_query_actions_refresh_delta_and_wait_locally() -> None:
    class FakeAccessibility:
        def __init__(self, page: "FakePage") -> None:
            self.page = page

        def snapshot(self) -> dict:
            children = [
                {"role": "textbox", "name": "Email", "value": self.page.filled},
                {"role": "button", "name": "Save"},
            ]
            if self.page.wait_calls >= 2:
                children.append({"role": "status", "name": "Ready"})
            return {"role": "RootWebArea", "name": "Demo", "children": children}

    class FakeLocator:
        def __init__(self, page: "FakePage", role: str, name: str) -> None:
            self.page = page
            self.role = role
            self.name = name

        @property
        def first(self) -> "FakeLocator":
            return self

        def count(self) -> int:
            return 1

        def is_enabled(self) -> bool:
            return True

        def fill(self, value: str, *, timeout: int) -> None:
            assert timeout == 10000
            self.page.filled = value

    class FakePage:
        url = "http://example.test/control"

        def __init__(self) -> None:
            self.filled = ""
            self.wait_calls = 0
            self.accessibility = FakeAccessibility(self)

        def title(self) -> str:
            return "Demo"

        def get_by_role(self, role: str, name: str = "") -> FakeLocator:
            return FakeLocator(self, role, name)

        def wait_for_timeout(self, _delay_ms: int) -> None:
            self.wait_calls += 1

    page = FakePage()
    surface = UiToolSurface(attached_page=page)
    surface.call(
        "ui.observe",
        {
            "nodes": [
                {
                    "id": "email",
                    "role": "textbox",
                    "name": "Email",
                    "actions": ["fill", "press"],
                }
            ]
        },
    )
    result = surface.call(
        "ui.do",
        {
            "query": 'textbox[name="Email"]',
            "action": "fill",
            "value": "private@example.test",
            "ifRev": surface.graph.revision,
            "ifHash": surface.graph.semantic_hash,
        },
    )
    assert result["ok"] is True
    assert result["status"] == "filled"
    assert result["revision"] >= 2
    assert "delta" in result["text"]
    assert "private@example.test" not in str(result)

    waited = surface.call(
        "ui.wait",
        {"query": 'status[name="Ready"]', "timeoutMs": 1000, "pollMs": 25},
    )
    assert waited["ok"] is True
    assert waited["status"] == "satisfied"
    assert "matches=1" in waited["text"]


def test_model_facing_observe_keeps_page_resident_for_next_action() -> None:
    class FakeAccessibility:
        def snapshot(self) -> dict:
            return {
                "role": "RootWebArea",
                "name": "Demo",
                "children": [{"role": "button", "name": "Open Workflows"}],
            }

    class FakeLocator:
        @property
        def first(self) -> "FakeLocator":
            return self

        def count(self) -> int:
            return 1

        def is_enabled(self) -> bool:
            return True

        def click(self, *, timeout: int) -> None:
            assert timeout == 10000

    class FakePage:
        url = ""
        accessibility = FakeAccessibility()

        def is_closed(self) -> bool:
            return False

        def goto(self, url: str, *, wait_until: str, timeout: int) -> None:
            self.url = url
            assert wait_until == "domcontentloaded"
            assert timeout == 30000

        def wait_for_timeout(self, _delay_ms: int) -> None:
            return None

        def title(self) -> str:
            return "Demo"

        def get_by_role(self, role: str, name: str = "") -> FakeLocator:
            assert role == "button"
            assert name == "Open Workflows"
            return FakeLocator()

    class FakeRuntime:
        def __init__(self) -> None:
            self.page = FakePage()
            self.calls = 0

        def persistent_page(self, *, width: int, height: int) -> FakePage:
            assert width == 1440
            assert height == 1000
            self.calls += 1
            return self.page

    runtime = FakeRuntime()
    surface = UiToolSurface(observer=UiObserver(browser_runtime=runtime))
    observed = surface.call("ui.observe", {"url": "http://example.test/control"})
    assert observed["ok"] is True
    assert runtime.calls == 1
    acted = surface.call(
        "ui.do",
        {
            "query": 'button[name="Open Workflows"]',
            "action": "click",
            "ifRev": surface.graph.revision,
            "ifHash": surface.graph.semantic_hash,
        },
    )
    assert acted["ok"] is True
    assert acted["status"] == "clicked"
    assert surface.attached_page is runtime.page


def test_ui_see_crop_with_fake_page(tmp_path: pathlib.Path) -> None:
    surface = UiToolSurface()
    surface.call(
        "ui.observe",
        {
            "nodes": [
                {
                    "id": "n1",
                    "role": "button",
                    "name": "Export",
                    "actions": ["click"],
                    "bounds": {"x": 10, "y": 20, "w": 100, "h": 28},
                }
            ]
        },
    )

    class FakePage:
        def screenshot(self, *, path: str, clip: dict, type: str = "png") -> None:
            assert type == "png"
            assert clip["width"] >= 100
            pathlib.Path(path).write_bytes(b"\x89PNG\r\n\x1a\nfake")

    surface.attached_page = FakePage()
    out = tmp_path / "crop.png"
    see = surface.call("ui.see", {"id": "n1", "path": str(out)})
    assert see["ok"] is True
    assert see["status"] == "cropped"
    assert out.exists()
    assert see["detail"]["method"] == "playwright"

def test_diff_graphs_helper_and_playwright_flatten() -> None:
    before = {"n1": _node("n1", "button", "A")}
    after = {"n1": _node("n1", "button", "B"), "n2": _node("n2", "link", "C")}
    deltas = diff_graphs(before, after)
    assert {d.kind for d in deltas} == {"changed", "added"}

    snapshot = {
        "role": "RootWebArea",
        "name": "Demo",
        "children": [
            {"role": "button", "name": "Go", "focused": True},
            {"role": "presentation", "name": ""},
            {
                "role": "textbox",
                "name": "Query",
                "value": "hi",
                "children": [],
            },
        ],
    }
    nodes = flatten_playwright_ax(snapshot)
    roles = {node.role for node in nodes}
    assert "button" in roles
    assert "textbox" in roles
    assert "presentation" not in roles


def test_cdp_ax_flatten_and_register_shim() -> None:
    ax = [
        {
            "nodeId": "1",
            "role": {"value": "button"},
            "name": {"value": "OK"},
            "properties": [{"name": "focused", "value": {"value": True}}],
        },
        {
            "nodeId": "2",
            "parentId": "1",
            "role": {"value": "generic"},
            "name": {"value": ""},
            "properties": [],
        },
    ]
    nodes = flatten_cdp_ax_tree(ax)
    assert any(node.role == "button" and node.name == "OK" for node in nodes)

    class FakeRegistry:
        def __init__(self) -> None:
            self._handlers: dict = {}
            self._specs: dict = {}

    registry = FakeRegistry()
    registered = register_with_native_registry(registry, UiToolSurface())
    assert "ui.find" in registered
    assert "ui.diff" in registered
    assert "ui.wait" in registered
    assert callable(registry._handlers["ui.find"])

    progressive = ProgressiveToolSurface()
    progressive_names = register_with_progressive_surface(progressive, UiToolSurface())
    assert "ui.observe" in progressive_names
    found = progressive.search("ui find graph", limit=10)
    assert any(row["name"] == "ui.find" for row in found)
    assert all("inputSchema" not in row for row in found)
    described = progressive.describe("ui.find")
    assert "inputSchema" in described
    assert "query" in described["inputSchema"].get("properties", {})

    wired = wire_ui_tools(ProgressiveToolSurface())
    assert "ui.ls" in wired

    api = describe_api_surface()
    assert api["compactOnly"] is True
    assert "ui.find" in api["tools"]
    assert "progressive" in str(api.get("discovery") or "").lower()


def test_mcp_progressive_discovers_ui_tools() -> None:
    import tempfile

    from grant_agent.neyvia_mcp import NeyviaMCPServer

    with tempfile.TemporaryDirectory() as temp_dir:
        server = NeyviaMCPServer(temp_dir)
        search = server.handle(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": "neyvia.tools.search",
                    "arguments": {"query": "ui find browser", "limit": 10},
                },
            }
        )
        assert search is not None
        payload = search["result"]["structuredContent"]
        names = [row["name"] for row in payload["tools"]]
        assert "ui.find" in names
        assert all("inputSchema" not in row for row in payload["tools"])

        listed = server.handle(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/list",
                "params": {"includeSchemas": False},
            }
        )
        assert listed is not None
        tool_names = {tool["name"] for tool in listed["result"]["tools"]}
        assert "ui.observe" in tool_names
        assert all("inputSchema" not in tool for tool in listed["result"]["tools"] if tool["name"].startswith("ui."))
