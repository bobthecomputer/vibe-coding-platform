from __future__ import annotations

import hashlib
import importlib
import inspect
import json
import re
import shutil
import subprocess
import typing
from pathlib import Path

import pytest

from grant_agent.sdk_codegen import (
    LossySchemaError,
    SchemaSource,
    generated_bindings,
    generate_sdk_bindings,
    load_schema_sources,
    render_python,
    render_typescript,
    validate_portable_schema,
)


ROOT = Path(__file__).resolve().parents[1]


def test_generation_is_byte_identical_and_checked_in() -> None:
    first = generated_bindings(ROOT)
    second = generated_bindings(ROOT)

    assert first == second
    receipt = generate_sdk_bindings(ROOT, check=True)
    assert receipt["ok"] is True
    assert {item["path"] for item in receipt["outputs"]} == {
        "src/grant_agent/generated/neyvia_contracts.py",
        "sdk/typescript/src/generated/neyvia-contracts.ts",
    }
    for relative_path, content in first.items():
        assert (ROOT / relative_path).read_bytes() == content
        assert content.startswith((b"# Generated", b"// Generated"))
        assert b"\r\n" not in content
        assert content.endswith(b"\n")
        assert "sha256" in next(
            item
            for item in receipt["outputs"]
            if item["path"] == relative_path.as_posix()
        )


def test_source_object_order_does_not_change_generated_bytes() -> None:
    sources = load_schema_sources(ROOT)
    reordered: list[SchemaSource] = []
    for source in sources:
        schema = dict(reversed(list(source.schema.items())))
        reordered.append(
            SchemaSource(
                name=source.name,
                root_type=source.root_type,
                path=source.path,
                schema=schema,
                sha256=hashlib.sha256(
                    (
                        json.dumps(
                            schema,
                            ensure_ascii=False,
                            sort_keys=True,
                            separators=(",", ":"),
                        )
                        + "\n"
                    ).encode("utf-8")
                ).hexdigest(),
            )
        )

    assert render_python(sources) == render_python(tuple(reordered))
    assert render_typescript(sources) == render_typescript(tuple(reordered))


def test_generator_rejects_lossy_schema_keyword_with_pointer() -> None:
    with pytest.raises(LossySchemaError) as caught:
        validate_portable_schema(
            {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "oneOf": [{"type": "string"}, {"type": "integer"}],
            }
        )

    assert caught.value.pointer == "/"
    assert caught.value.keyword == "oneOf"


def test_unconstrained_open_and_closed_empty_objects_remain_distinct() -> None:
    source = SchemaSource(
        name="objectKinds",
        root_type="ObjectKinds",
        path=Path("object-kinds.json"),
        schema={
            "type": "object",
            "additionalProperties": False,
            "required": ["anything", "openObject", "closedEmptyObject"],
            "properties": {
                "anything": {},
                "openObject": {"type": "object"},
                "closedEmptyObject": {
                    "type": "object",
                    "additionalProperties": False,
                },
            },
        },
        sha256="fixture",
    )
    validate_portable_schema(source.schema)

    python_binding = render_python((source,)).decode("utf-8")
    typescript_binding = render_typescript((source,)).decode("utf-8")

    assert "anything: Required[JsonValue]" in python_binding
    assert "openObject: Required[JsonObject]" in python_binding
    assert "closedEmptyObject: Required[EmptyJsonObject]" in python_binding
    assert '"anything": JsonValue;' in typescript_binding
    assert '"openObject": JsonObject;' in typescript_binding
    assert '"closedEmptyObject": EmptyJsonObject;' in typescript_binding
    assert "EmptyJsonObject: TypeAlias = dict[Never, Never]" in python_binding
    assert "EmptyJsonObject = Record<string, never>" in typescript_binding


def test_boolean_and_null_literals_render_in_both_languages() -> None:
    source = SchemaSource(
        name="scalarLiterals",
        root_type="ScalarLiterals",
        path=Path("scalar-literals.json"),
        schema={
            "type": "object",
            "additionalProperties": False,
            "required": ["enabled", "missing", "choice"],
            "properties": {
                "enabled": {"const": True},
                "missing": {"const": None},
                "choice": {"enum": [False, None, 7, "seven"]},
            },
        },
        sha256="fixture",
    )
    validate_portable_schema(source.schema)

    python_binding = render_python((source,)).decode("utf-8")
    typescript_binding = render_typescript((source,)).decode("utf-8")

    assert "enabled: Required[Literal[True]]" in python_binding
    assert "missing: Required[Literal[None]]" in python_binding
    assert "choice: Required[Literal[False, None, 7, 'seven']]" in python_binding
    assert '"enabled": true;' in typescript_binding
    assert '"missing": null;' in typescript_binding
    assert '"choice": false | null | 7 | "seven";' in typescript_binding


@pytest.mark.parametrize(
    ("schema", "pointer", "keyword"),
    [
        ({"const": 1.5}, "/const", "const"),
        ({"const": {"nested": True}}, "/const", "const"),
        ({"enum": ["safe", ["not", "portable"]]}, "/enum/1", "enum"),
        ({"enum": [None, {"not": "portable"}]}, "/enum/1", "enum"),
    ],
)
def test_nonportable_literals_fail_at_exact_pointer(
    schema: dict, pointer: str, keyword: str
) -> None:
    with pytest.raises(LossySchemaError) as caught:
        validate_portable_schema(schema)

    assert caught.value.pointer == pointer
    assert caught.value.keyword == keyword


def test_generated_bindings_use_recursive_json_only_for_explicit_open_objects() -> None:
    python_binding = (ROOT / "src/grant_agent/generated/neyvia_contracts.py").read_text(
        encoding="utf-8"
    )
    typescript_binding = (
        ROOT / "sdk/typescript/src/generated/neyvia-contracts.ts"
    ).read_text(encoding="utf-8")

    assert "NeyviaModuleManifest" in python_binding
    assert "NeyviaApplicationSurface" in python_binding
    assert "Any" not in python_binding
    assert "unknown" not in typescript_binding
    assert "JsonObject" in python_binding
    assert "JsonObject" in typescript_binding

    generated = importlib.import_module("grant_agent.generated.neyvia_contracts")
    for name, value in inspect.getmembers(generated, inspect.isclass):
        if name.startswith("Neyvia"):
            typing.get_type_hints(value, vars(generated), vars(generated))

    declarations = set(
        re.findall(
            r"^export (?:interface|type) (Neyvia[A-Za-z0-9]+)",
            typescript_binding,
            flags=re.MULTILINE,
        )
    )
    references = set(re.findall(r"\b(Neyvia[A-Za-z0-9]+)\b", typescript_binding))
    assert references <= declarations


def test_generated_files_stay_lf_in_simulated_autocrlf_checkout(
    tmp_path: Path,
) -> None:
    repository = tmp_path / "autocrlf"
    repository.mkdir()
    generated_paths = (
        Path("src/grant_agent/generated/neyvia_contracts.py"),
        Path("sdk/typescript/src/generated/neyvia-contracts.ts"),
    )
    shutil.copy2(ROOT / ".gitattributes", repository / ".gitattributes")
    for relative_path in generated_paths:
        target = repository / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / relative_path, target)

    def git(*arguments: str) -> None:
        subprocess.run(
            ["git", *arguments],
            cwd=repository,
            check=True,
            capture_output=True,
            text=True,
        )

    git("init", "-q")
    git("config", "user.email", "sdk-bindings@example.test")
    git("config", "user.name", "SDK Bindings Test")
    git("config", "core.autocrlf", "true")
    git("add", ".")
    git("commit", "-qm", "fixture")
    for relative_path in generated_paths:
        (repository / relative_path).unlink()
    git("checkout", "--", *(path.as_posix() for path in generated_paths))

    for relative_path in generated_paths:
        content = (repository / relative_path).read_bytes()
        assert b"\r\n" not in content
        assert content.endswith(b"\n")
