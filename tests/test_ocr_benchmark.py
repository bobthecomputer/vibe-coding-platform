from __future__ import annotations

import hashlib
import io
from pathlib import Path
import json

import pytest

import grant_agent.ocr_benchmark as ocr_benchmark_module
from grant_agent.ocr_benchmark import (
    OcrPageSignals,
    aggregate_scores,
    character_error_rate,
    evaluate_benchmark_manifest,
    load_candidate_registry,
    score_ocr_sample,
    select_ocr_route,
    validate_benchmark_manifest,
    word_error_rate,
)


ROOT = Path(__file__).resolve().parents[1]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _canonical_sha256(value: dict) -> str:
    return hashlib.sha256(
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


def test_error_metrics_are_deterministic_and_unicode_normalized() -> None:
    assert character_error_rate("café", "cafe\u0301") == 0.0
    assert word_error_rate("one two three", "one two four") == pytest.approx(1 / 3)


def test_score_and_aggregate_preserve_quality_and_runtime_dimensions() -> None:
    first = score_ocr_sample(
        reference_text="alpha beta",
        hypothesis_text="alpha beta",
        reference_order=["a", "b"],
        hypothesis_order=["a", "b"],
        reference_blocks=2,
        hypothesis_blocks=2,
        latency_ms=100,
        peak_vram_mb=800,
    )
    second = score_ocr_sample(
        reference_text="alpha beta",
        hypothesis_text="alpha zeta",
        reference_order=["a", "b"],
        hypothesis_order=["b", "a"],
        reference_blocks=2,
        hypothesis_blocks=3,
        latency_ms=200,
        peak_vram_mb=900,
    )
    result = aggregate_scores([first, second])
    assert result["samples"] == 2
    assert result["exactRate"] == 0.5
    assert result["meanLatencyMs"] == 150.0
    assert result["peakVramMb"] == 900.0
    assert result["meanReadingOrderErrorRate"] == 0.5


def test_router_uses_native_text_then_text_ocr_then_structured_vlm() -> None:
    assert select_ocr_route(
        OcrPageSignals(native_text_characters=100)
    )["engine"] == "native-pdf"
    assert select_ocr_route(OcrPageSignals())["engine"] == "pp-ocrv6-medium"
    assert select_ocr_route(
        OcrPageSignals(prefer_fast_full_page=True)
    )["engine"] == "glm-ocr-bf16"
    assert select_ocr_route(
        OcrPageSignals(contains_table=True)
    )["engine"] == "paddleocr-vl-1.6"
    assert select_ocr_route(
        OcrPageSignals(contains_table=True, gpu_available=False)
    )["engine"] == "tesseract-fallback"


def test_candidate_registry_is_licensed_sourced_and_loadable() -> None:
    registry = load_candidate_registry(
        ROOT / "config" / "ocr_model_candidates.json"
    )
    candidates = {
        item["candidateId"]: item for item in registry["candidates"]
    }
    assert candidates["pp-ocrv6-medium"]["role"] == "primary-text"
    assert candidates["paddleocr-vl-1.6"]["role"] == "primary-structured"
    assert candidates["glm-ocr"]["role"] == "verified-fast-recognizer"
    assert candidates["tesseract-5.5.2"]["role"] == "emergency-fallback"
    assert candidates["tesseract-5.5.2"]["eligible"] is False


def _v2_manifest() -> dict:
    return {
        "schema": "neyvia.ocr_benchmark_manifest.v2",
        "benchmarkId": "focused-test",
        "models": [
            {
                "candidateId": "glm-ocr",
                "availability": "installed",
                "engineIds": ["glm-ocr-bf16"],
                "identity": {
                    "source": "https://github.com/zai-org/GLM-OCR",
                    "revision": "a" * 40,
                    "weightsSha256": "b" * 64,
                    "registry": {
                        "path": "config/ocr_model_candidates.json",
                        "canonicalSha256": "0" * 64,
                        "entrySha256": "0" * 64,
                    },
                    "toolLock": {
                        "path": "config/tool_suite_lock.json",
                        "canonicalSha256": "0" * 64,
                        "entrySha256": "0" * 64,
                        "toolId": "tool.glmocr",
                    },
                },
                "quantization": {
                    "format": "Ollama",
                    "precision": "BF16",
                    "provenance": "test fixture",
                },
                "cache": {"state": "present", "provenance": "test fixture"},
            },
            {
                "candidateId": "challenger",
                "availability": "missing-model",
                "identity": {"source": "test"},
                "quantization": {
                    "format": None,
                    "precision": None,
                    "provenance": "not installed",
                },
                "cache": {"state": "missing", "provenance": "not installed"},
            },
        ],
        "cases": [
            {
                "caseId": "mixed-structure",
                "source": {"path": "source.png", "sha256": "0" * 64},
                "tags": {
                    "languages": ["en", "fr"],
                    "layout": ["multi-column", "structured"],
                    "content": ["printed-text", "table", "math", "handwriting"],
                    "handwriting": True,
                },
            }
        ],
        "observations": [
            {
                "candidateId": "glm-ocr",
                "caseId": "mixed-structure",
                "state": "measured",
                "artifacts": {
                    "reference": {
                        "path": "reference.json",
                        "sha256": "0" * 64,
                    },
                    "hypothesis": {
                        "path": "hypothesis.json",
                        "sha256": "0" * 64,
                    },
                },
                "route": {
                    "selectedEngine": "glm-ocr-bf16",
                    "automatic": True,
                    "reason": "test route",
                    "signals": {"containsTable": True},
                },
                "performance": {
                    "startupMs": 25,
                    "latencyMs": 100,
                    "peakMemoryMb": 512,
                    "pagesPerSecond": 10,
                    "temperature": 0,
                    "cacheMode": "warm",
                    "measurementProvenance": {
                        "classification": "self-declared",
                        "source": "focused test fixture",
                        "method": "monotonic timer and process memory counter",
                        "collector": {"name": "pytest-fixture", "version": "1"},
                        "evidence": {
                            "path": "collector.json",
                            "sha256": "0" * 64,
                        },
                    },
                },
            },
            {
                "candidateId": "challenger",
                "caseId": "mixed-structure",
                "state": "missing-model",
                "reason": "No local model was installed.",
            },
        ],
    }


def _bind_measured_fixture(
    manifest: dict,
    tmp_path: Path,
    *,
    reference: dict,
    hypothesis: dict,
) -> None:
    (tmp_path / "source.png").write_bytes(b"deterministic-image-fixture")
    (tmp_path / "reference.json").write_text(json.dumps(reference), encoding="utf-8")
    (tmp_path / "hypothesis.json").write_text(json.dumps(hypothesis), encoding="utf-8")
    manifest["cases"][0]["source"]["sha256"] = _sha256(tmp_path / "source.png")
    measured = manifest["observations"][0]
    measured["artifacts"]["reference"]["sha256"] = _sha256(
        tmp_path / "reference.json"
    )
    measured["artifacts"]["hypothesis"]["sha256"] = _sha256(
        tmp_path / "hypothesis.json"
    )
    model = manifest["models"][0]
    identity = model["identity"]
    candidate_entry = {
        "candidateId": model["candidateId"],
        "source": identity["source"],
        "revision": identity["revision"],
        "localModelWeightsSha256": identity["weightsSha256"],
    }
    tool_entry = {
        "toolId": identity["toolLock"]["toolId"],
        "metadata": {
            "modelRevision": identity["revision"],
            "modelWeightsSha256": identity["weightsSha256"],
        },
    }
    (tmp_path / "config").mkdir()
    registry_path = tmp_path / "config" / "ocr_model_candidates.json"
    tool_lock_path = tmp_path / "config" / "tool_suite_lock.json"
    registry_path.write_text(
        json.dumps({"candidates": [candidate_entry]}),
        encoding="utf-8",
    )
    tool_lock_path.write_text(
        json.dumps({"tools": [tool_entry]}),
        encoding="utf-8",
    )
    identity["registry"]["canonicalSha256"] = _canonical_sha256(
        {"candidates": [candidate_entry]}
    )
    identity["registry"]["entrySha256"] = _canonical_sha256(candidate_entry)
    identity["toolLock"]["canonicalSha256"] = _canonical_sha256(
        {"tools": [tool_entry]}
    )
    identity["toolLock"]["entrySha256"] = _canonical_sha256(tool_entry)
    performance = {
        key: measured["performance"].get(key)
        for key in (
            "startupMs",
            "latencyMs",
            "peakMemoryMb",
            "pagesPerSecond",
            "temperature",
            "cacheMode",
        )
    }
    collector = {
        "schema": "neyvia.ocr_benchmark_collector_evidence.v1",
        "benchmarkId": manifest["benchmarkId"],
        "caseId": measured["caseId"],
        "sourceSha256": manifest["cases"][0]["source"]["sha256"],
        "candidateId": measured["candidateId"],
        "modelIdentity": {
            "revision": identity["revision"],
            "weightsSha256": identity["weightsSha256"],
        },
        "referenceSha256": measured["artifacts"]["reference"]["sha256"],
        "hypothesisSha256": measured["artifacts"]["hypothesis"]["sha256"],
        "route": measured["route"],
        "performance": performance,
    }
    (tmp_path / "collector.json").write_text(
        json.dumps(collector),
        encoding="utf-8",
    )
    measured["performance"]["measurementProvenance"]["evidence"]["sha256"] = _sha256(
        tmp_path / "collector.json"
    )


def test_v2_manifest_scores_structured_quality_and_preserves_runtime(
    tmp_path: Path,
) -> None:
    reference = {
        "text": "café total 42",
        "order": ["heading", "table", "formula"],
        "blockCount": 3,
        "tableCellCount": 4,
        "formula": "$$ x = 42 $$",
    }
    hypothesis = {
        "text": "cafe\u0301 total 42",
        "order": ["heading", "table", "formula"],
        "blockCount": 3,
        "tableCellCount": 4,
        "formula": "$$x=42$$",
    }
    manifest = _v2_manifest()
    _bind_measured_fixture(
        manifest,
        tmp_path,
        reference=reference,
        hypothesis=hypothesis,
    )

    result = evaluate_benchmark_manifest(manifest, base_path=tmp_path)

    assert result["claimStatus"] == "integrity-bound-local-self-declared"
    assert result["qualityClaimStatus"] == "measured-integrity-only"
    assert result["performanceClaimStatus"] == "self-declared"
    assert result["promotionEligible"] is False
    assert result["stateCounts"] == {
        "measured": 1,
        "unproven": 0,
        "missing-model": 1,
    }
    measured = result["observations"][0]
    assert measured["quality"]["characterErrorRate"] == 0.0
    assert measured["quality"]["tableCellCountErrorRate"] == 0.0
    assert measured["quality"]["formulaNormalizedExact"] is True
    assert measured["performance"]["startupMs"] == 25
    assert measured["performanceEvidence"] == {
        "classification": "self-declared",
        "cryptographicallyTrusted": False,
        "integrityBindingsVerified": True,
        "relationBindingsVerified": True,
        "provenance": manifest["observations"][0]["performance"][
            "measurementProvenance"
        ],
    }
    assert result["observations"][1]["quality"] is None
    assert result["aggregate"]["samples"] == 1
    assert result["performanceAggregate"] == {
        "meanStartupMs": 25.0,
        "meanLatencyMs": 100.0,
        "peakMemoryMb": 512.0,
        "meanPagesPerSecond": 10.0,
        "cacheModes": ["warm"],
        "evidenceClassification": "self-declared",
        "cryptographicallyTrusted": False,
    }


def test_v2_unproven_and_missing_rows_never_become_scores() -> None:
    manifest = _v2_manifest()
    manifest["observations"][0] = {
        "candidateId": "glm-ocr",
        "caseId": "mixed-structure",
        "state": "unproven",
        "reason": "Ground truth is not available.",
    }

    result = evaluate_benchmark_manifest(manifest, base_path=ROOT)

    assert result["claimStatus"] == "unproven"
    assert result["qualityClaimStatus"] == "unproven"
    assert result["performanceClaimStatus"] == "unproven"
    assert result["promotionEligible"] is False
    assert result["aggregate"] is None
    assert result["performanceAggregate"] is None
    assert all(row["quality"] is None for row in result["observations"])


def test_v2_measured_row_requires_proof_route_and_performance() -> None:
    manifest = _v2_manifest()
    manifest["observations"][0].pop("route")

    with pytest.raises(ValueError, match="route is required"):
        validate_benchmark_manifest(manifest)


@pytest.mark.parametrize("empty_side", ["reference", "hypothesis"])
def test_v2_measured_row_rejects_empty_content(
    tmp_path: Path, empty_side: str
) -> None:
    manifest = _v2_manifest()
    reference = {"text": "ground truth"}
    hypothesis = {"text": "ground truth"}
    if empty_side == "reference":
        reference["text"] = " \n "
    else:
        hypothesis["text"] = ""
    _bind_measured_fixture(
        manifest,
        tmp_path,
        reference=reference,
        hypothesis=hypothesis,
    )

    with pytest.raises(ValueError, match=f"{empty_side} artifact text must be non-empty"):
        evaluate_benchmark_manifest(manifest, base_path=tmp_path)


def test_v2_measured_row_rejects_tampered_bound_artifact(tmp_path: Path) -> None:
    manifest = _v2_manifest()
    _bind_measured_fixture(
        manifest,
        tmp_path,
        reference={"text": "bound truth"},
        hypothesis={"text": "bound truth"},
    )
    (tmp_path / "hypothesis.json").write_text(
        json.dumps({"text": "tampered after binding"}),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="hypothesis artifact SHA-256 mismatch"):
        evaluate_benchmark_manifest(manifest, base_path=tmp_path)


def test_v2_rejects_collector_relation_tamper_even_when_rehashed(
    tmp_path: Path,
) -> None:
    manifest = _v2_manifest()
    _bind_measured_fixture(
        manifest,
        tmp_path,
        reference={"text": "bound truth"},
        hypothesis={"text": "bound truth"},
    )
    collector_path = tmp_path / "collector.json"
    collector = json.loads(collector_path.read_text(encoding="utf-8"))
    collector["candidateId"] = "different-candidate"
    collector_path.write_text(json.dumps(collector), encoding="utf-8")
    manifest["observations"][0]["performance"]["measurementProvenance"]["evidence"][
        "sha256"
    ] = _sha256(collector_path)

    with pytest.raises(ValueError, match="collector evidence relation mismatch"):
        evaluate_benchmark_manifest(manifest, base_path=tmp_path)


def test_v2_rejects_registry_relation_tamper_even_when_rehashed(
    tmp_path: Path,
) -> None:
    manifest = _v2_manifest()
    _bind_measured_fixture(
        manifest,
        tmp_path,
        reference={"text": "bound truth"},
        hypothesis={"text": "bound truth"},
    )
    registry_path = tmp_path / "config" / "ocr_model_candidates.json"
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    candidate = registry["candidates"][0]
    candidate["localModelWeightsSha256"] = "c" * 64
    registry_path.write_text(json.dumps(registry), encoding="utf-8")
    identity = manifest["models"][0]["identity"]
    identity["registry"]["canonicalSha256"] = _canonical_sha256(registry)
    identity["registry"]["entrySha256"] = _canonical_sha256(candidate)

    with pytest.raises(ValueError, match="registry identity relation mismatch"):
        evaluate_benchmark_manifest(manifest, base_path=tmp_path)


def test_v2_measured_primary_proof_paths_must_be_distinct(tmp_path: Path) -> None:
    manifest = _v2_manifest()
    _bind_measured_fixture(
        manifest,
        tmp_path,
        reference={"text": "bound truth"},
        hypothesis={"text": "bound truth"},
    )
    manifest["observations"][0]["artifacts"]["hypothesis"] = dict(
        manifest["observations"][0]["artifacts"]["reference"]
    )

    with pytest.raises(ValueError, match="paths must be distinct"):
        evaluate_benchmark_manifest(manifest, base_path=tmp_path)


def test_v2_hashes_and_parses_one_hypothesis_byte_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest = _v2_manifest()
    _bind_measured_fixture(
        manifest,
        tmp_path,
        reference={"text": "one immutable snapshot"},
        hypothesis={"text": "one immutable snapshot"},
    )
    hypothesis_path = (tmp_path / "hypothesis.json").resolve()
    original_open = Path.open
    read_count = 0

    def snapshot_then_mutate(path: Path, mode: str = "r", *args, **kwargs):
        nonlocal read_count
        if path.resolve() == hypothesis_path and mode == "rb":
            read_count += 1
            with original_open(path, "rb") as handle:
                snapshot = handle.read()
            with original_open(path, "w", encoding="utf-8") as handle:
                handle.write(json.dumps({"text": "changed after snapshot"}))
            return io.BytesIO(snapshot)
        return original_open(path, mode, *args, **kwargs)

    monkeypatch.setattr(Path, "open", snapshot_then_mutate)
    result = evaluate_benchmark_manifest(manifest, base_path=tmp_path)

    assert read_count == 1
    assert result["observations"][0]["quality"]["exact"] is True


def test_v2_enforces_cumulative_bound_artifact_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest = _v2_manifest()
    _bind_measured_fixture(
        manifest,
        tmp_path,
        reference={"text": "bound truth"},
        hypothesis={"text": "bound truth"},
    )
    registry_size = (
        tmp_path / "config" / "ocr_model_candidates.json"
    ).stat().st_size
    monkeypatch.setattr(
        ocr_benchmark_module,
        "MAX_OCR_RUN_BOUND_BYTES",
        registry_size + 1,
    )

    with pytest.raises(ValueError, match="run bound artifacts exceed"):
        evaluate_benchmark_manifest(manifest, base_path=tmp_path)


def test_v2_trusted_anchor_hashes_are_newline_independent(tmp_path: Path) -> None:
    manifest = _v2_manifest()
    _bind_measured_fixture(
        manifest,
        tmp_path,
        reference={"text": "portable identity"},
        hypothesis={"text": "portable identity"},
    )
    for path in (
        tmp_path / "config" / "ocr_model_candidates.json",
        tmp_path / "config" / "tool_suite_lock.json",
    ):
        value = json.loads(path.read_text(encoding="utf-8"))
        crlf = json.dumps(value, ensure_ascii=False, indent=2).replace("\n", "\r\n")
        path.write_bytes(crlf.encode("utf-8"))

    result = evaluate_benchmark_manifest(manifest, base_path=tmp_path)

    assert result["qualityClaimStatus"] == "measured-integrity-only"


def test_v2_measured_row_rejects_oversized_bound_artifact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest = _v2_manifest()
    _bind_measured_fixture(
        manifest,
        tmp_path,
        reference={"text": "bound truth"},
        hypothesis={"text": "bound truth"},
    )
    monkeypatch.setattr(ocr_benchmark_module, "MAX_OCR_BOUND_ARTIFACT_BYTES", 4)

    with pytest.raises(ValueError, match="candidate registry exceeds 4 bytes"):
        evaluate_benchmark_manifest(manifest, base_path=tmp_path)


@pytest.mark.parametrize(
    ("binding", "match"),
    [
        ("source", "measured case source requires sha256"),
        ("reference", "artifacts.reference.sha256 is required"),
        ("hypothesis", "artifacts.hypothesis.sha256 is required"),
        ("collector", "evidence.sha256 is required"),
    ],
)
def test_v2_measured_row_rejects_unbound_evidence(
    binding: str, match: str
) -> None:
    manifest = _v2_manifest()
    if binding == "source":
        manifest["cases"][0]["source"]["sha256"] = None
    elif binding in {"reference", "hypothesis"}:
        manifest["observations"][0]["artifacts"][binding]["sha256"] = None
    else:
        manifest["observations"][0]["performance"]["measurementProvenance"][
            "evidence"
        ]["sha256"] = None

    with pytest.raises(ValueError, match=match):
        validate_benchmark_manifest(manifest)


def test_v2_measured_model_and_route_require_explicit_identity_binding() -> None:
    manifest = _v2_manifest()
    manifest["models"][0]["identity"]["revision"] = "pinned"
    with pytest.raises(ValueError, match="revision is a placeholder"):
        validate_benchmark_manifest(manifest)

    manifest = _v2_manifest()
    manifest["observations"][0]["route"]["selectedEngine"] = "other-engine"
    with pytest.raises(ValueError, match="is not bound to candidateId"):
        validate_benchmark_manifest(manifest)


def test_v2_rejects_nonfinite_performance_and_unknown_fields() -> None:
    manifest = _v2_manifest()
    manifest["observations"][0]["performance"]["latencyMs"] = float("nan")
    with pytest.raises(ValueError, match="manifest must be finite JSON data"):
        validate_benchmark_manifest(manifest)

    manifest = _v2_manifest()
    manifest["observations"][0]["performance"]["verified"] = True
    with pytest.raises(ValueError, match="contains unsupported fields: verified"):
        validate_benchmark_manifest(manifest)


def test_repository_sample_manifest_is_valid_and_makes_no_new_claim() -> None:
    payload = json.loads(
        (ROOT / "config" / "ocr_benchmark_manifest.sample.json").read_text(
            encoding="utf-8"
        )
    )

    result = evaluate_benchmark_manifest(payload, base_path=ROOT)

    assert result["claimStatus"] == "unproven"
    assert result["aggregate"] is None
    assert result["stateCounts"] == {
        "measured": 0,
        "unproven": 2,
        "missing-model": 1,
    }
