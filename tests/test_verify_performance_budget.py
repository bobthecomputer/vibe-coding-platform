from __future__ import annotations

import contextlib
import hashlib
import io
import json
import pathlib
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

ROOT = pathlib.Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0, str(ROOT / "scripts"))

from verify_performance_budget import (
    EVIDENCE_BINDING_SCHEMA,
    RECORDER_SCHEMA,
    _evidence_digest,
    _redact_diagnostic,
    config_fingerprint,
    evaluate,
    main as verify_main,
    measure_build,
)


class VerifyPerformanceBudgetTests(unittest.TestCase):
    @staticmethod
    def _locally_checksum(payload: dict) -> dict:
        payload = dict(payload)
        payload.pop("evidenceBinding", None)
        payload["evidenceBinding"] = {
            "schema": EVIDENCE_BINDING_SCHEMA,
            "algorithm": "sha256",
            "canonicalization": "json-sort-keys-compact-v1",
            "digest": _evidence_digest(payload),
        }
        return payload

    def _build(self, root: pathlib.Path, *, entry_size: int = 20, lazy_size: int = 10, css_size: int = 15) -> pathlib.Path:
        build = root / "dist"
        assets = build / "assets"
        assets.mkdir(parents=True)
        (assets / "entry.js").write_bytes(b"j" * entry_size)
        (assets / "lazy.js").write_bytes(b"l" * lazy_size)
        (assets / "entry.css").write_bytes(b"c" * css_size)
        (build / "index.html").write_text('<script type="module" src="/assets/entry.js"></script><link rel="stylesheet" href="/assets/entry.css">', encoding="utf-8")
        return build

    def _config(self) -> dict:
        return {
            "schema": "neyvia.performance-budgets.v1",
            "maxEvidenceAgeHours": 24,
            "evidenceLimits": {
                "minStartupSamples": 3,
                "maxSamplesPerMetric": 20,
                "maxCaptureDurationSeconds": 300,
            },
            "build": {"initialJavascriptBytes": 25, "initialCssBytes": 20, "lazyChunkMaxBytes": 12},
            "runtime": {
                "bootstrapPayloadBytes": 10,
                "startupP95Ms": 20,
                "memoryP95MiB": 30,
                "cpuP95Percent": 40,
                "networkInitialBytes": 50,
                "batteryDrainPercentPerHour": 60,
            },
        }

    def _evidence(self, root: pathlib.Path, build: pathlib.Path, *, captured_at: datetime, **overrides: int) -> pathlib.Path:
        _, _, fingerprint = measure_build(build)
        metrics = {name: 1 for name in self._config()["runtime"]}
        metrics.update(overrides)
        sources = {
            "bootstrapPayloadBytes": "http-response-body-bytes-v1",
            "startupP95Ms": "spawn-to-http-readiness-v1",
            "memoryP95MiB": "windows-root-process",
            "cpuP95Percent": "windows-root-process",
            "networkInitialBytes": "same-origin-initial-http-response-body-bytes-v1",
            "batteryDrainPercentPerHour": "os-battery-telemetry",
        }
        metric_evidence = {
            name: {
                "status": "measured",
                "source": sources[name],
                "aggregation": "p95" if name in {"startupP95Ms", "memoryP95MiB", "cpuP95Percent"} else "maximum",
                "sampleCount": 3,
            }
            for name in metrics
        }
        raw_samples = {name: [float(value)] * 3 for name, value in metrics.items()}
        evidence = root / "runtime.json"
        evidence.write_text(
            json.dumps(
                self._locally_checksum(
                    {
                        "schema": "neyvia.runtime-performance-evidence.v1",
                        "recorderSchema": RECORDER_SCHEMA,
                        "captureStartedAt": (captured_at - timedelta(seconds=1)).isoformat(),
                        "capturedAt": captured_at.isoformat(),
                        "buildFingerprint": fingerprint,
                        "budgetConfigFingerprint": config_fingerprint(self._config()),
                        "metrics": metrics,
                        "metricEvidence": metric_evidence,
                        "rawSamples": raw_samples,
                    }
                )
            ),
            encoding="utf-8",
        )
        return evidence

    @staticmethod
    def _reseal(payload: dict) -> dict:
        return VerifyPerformanceBudgetTests._locally_checksum(payload)

    def test_local_budget_can_pass_but_promotion_remains_unproven(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            now = datetime(2026, 7, 24, tzinfo=timezone.utc)
            build = self._build(root)
            report = evaluate(config=self._config(), build_dir=build, runtime_evidence_path=self._evidence(root, build, captured_at=now), now=now)
            self.assertEqual(report["localBudgetStatus"], "pass")
            self.assertEqual(report["status"], "unproven")
            self.assertFalse(report["promotionEligible"])
            self.assertEqual(report["trust"]["reasonCode"], "VERIFIER_ATTESTATION_NOT_PROVISIONED")
            self.assertEqual(report["build"]["measurementSource"], "vite-output-index")

    def test_fails_for_over_budget_measurement(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            now = datetime(2026, 7, 24, tzinfo=timezone.utc)
            build = self._build(root, entry_size=26)
            report = evaluate(config=self._config(), build_dir=build, runtime_evidence_path=self._evidence(root, build, captured_at=now, startupP95Ms=21), now=now)
            self.assertEqual(report["status"], "fail")
            self.assertEqual(report["summary"]["failed"], 2)

    def test_missing_runtime_evidence_is_unproven(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            report = evaluate(config=self._config(), build_dir=self._build(root), runtime_evidence_path=root / "absent.json", now=datetime(2026, 7, 24, tzinfo=timezone.utc))
            self.assertEqual(report["status"], "unproven")
            self.assertEqual(report["summary"]["unproven"], 6)

    def test_manifest_accounts_for_transitive_entry_imports(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            build = self._build(root)
            manifest_dir = build / ".vite"
            manifest_dir.mkdir()
            (manifest_dir / "manifest.json").write_text(
                json.dumps(
                    {
                        "index.html": {"file": "assets/entry.js", "isEntry": True, "imports": ["shared.js"], "css": ["assets/entry.css"]},
                        "shared.js": {"file": "assets/lazy.js"},
                    }
                ),
                encoding="utf-8",
            )
            metrics, source, _ = measure_build(build)
            self.assertEqual(source, "vite-manifest")
            self.assertEqual(metrics["initialJavascriptBytes"], 30)
            self.assertEqual(metrics["lazyChunkMaxBytes"], 0)

    def test_manifest_rejects_malformed_visited_records(self) -> None:
        malformed = {
            "missing file": {"index.html": {"isEntry": True}},
            "empty file": {"index.html": {"file": "", "isEntry": True}},
            "imports not array": {
                "index.html": {"file": "assets/entry.js", "isEntry": True, "imports": {"shared": True}}
            },
            "import key not string": {
                "index.html": {"file": "assets/entry.js", "isEntry": True, "imports": [7]}
            },
            "import key missing": {
                "index.html": {"file": "assets/entry.js", "isEntry": True, "imports": ["missing.js"]}
            },
            "css not array": {
                "index.html": {"file": "assets/entry.js", "isEntry": True, "css": "assets/entry.css"}
            },
            "css entry not string": {
                "index.html": {"file": "assets/entry.js", "isEntry": True, "css": [7]}
            },
            "imported record missing file": {
                "index.html": {"file": "assets/entry.js", "isEntry": True, "imports": ["shared.js"]},
                "shared.js": {},
            },
        }
        for label, manifest in malformed.items():
            with self.subTest(label=label), tempfile.TemporaryDirectory() as temp:
                root = pathlib.Path(temp)
                build = self._build(root)
                manifest_dir = build / ".vite"
                manifest_dir.mkdir()
                (manifest_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
                with self.assertRaises(ValueError):
                    measure_build(build)

    def test_html_parser_handles_unquoted_initial_assets_and_fails_unresolved_reference(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            build = self._build(root)
            (build / "index.html").write_text(
                "<script type=module src=/assets/entry.js></script>"
                "<link rel=stylesheet href=/assets/entry.css>",
                encoding="utf-8",
            )
            metrics, source, _ = measure_build(build)
            self.assertEqual(source, "vite-output-index")
            self.assertEqual(metrics["initialJavascriptBytes"], 20)
            self.assertEqual(metrics["initialCssBytes"], 15)
            (build / "index.html").write_text(
                "<script type=module src=/assets/missing.js></script>",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "HTML asset"):
                measure_build(build)

    def test_stale_runtime_evidence_is_unproven(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            now = datetime(2026, 7, 24, tzinfo=timezone.utc)
            build = self._build(root)
            report = evaluate(config=self._config(), build_dir=build, runtime_evidence_path=self._evidence(root, build, captured_at=now - timedelta(hours=25)), now=now)
            self.assertEqual(report["status"], "unproven")
            self.assertEqual(report["runtimeEvidence"]["status"], "RUNTIME_EVIDENCE_STALE")

    def test_numeric_metric_without_measured_provenance_is_unproven(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            now = datetime(2026, 7, 24, tzinfo=timezone.utc)
            build = self._build(root)
            evidence = self._evidence(root, build, captured_at=now)
            payload = json.loads(evidence.read_text(encoding="utf-8"))
            payload["metricEvidence"]["batteryDrainPercentPerHour"] = {
                "status": "unproven",
                "reasonCode": "BATTERY_NOT_MEASURED",
                "sampleCount": 0,
            }
            payload["metrics"]["batteryDrainPercentPerHour"] = None
            payload["rawSamples"]["batteryDrainPercentPerHour"] = []
            evidence.write_text(json.dumps(self._reseal(payload)), encoding="utf-8")
            report = evaluate(config=self._config(), build_dir=build, runtime_evidence_path=evidence, now=now)
            battery = next(result for result in report["results"] if result["name"] == "batteryDrainPercentPerHour")
            self.assertEqual(report["status"], "unproven")
            self.assertEqual(battery["status"], "unproven")
            self.assertEqual(battery["reason"], "BATTERY_NOT_MEASURED")

    def test_excessive_metric_sample_count_is_unproven(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            now = datetime(2026, 7, 24, tzinfo=timezone.utc)
            build = self._build(root)
            evidence = self._evidence(root, build, captured_at=now)
            payload = json.loads(evidence.read_text(encoding="utf-8"))
            payload["metricEvidence"]["memoryP95MiB"]["sampleCount"] = 21
            evidence.write_text(json.dumps(self._reseal(payload)), encoding="utf-8")
            report = evaluate(config=self._config(), build_dir=build, runtime_evidence_path=evidence, now=now)
            memory = next(result for result in report["results"] if result["name"] == "memoryP95MiB")
            self.assertEqual(memory["status"], "unproven")
            self.assertEqual(memory["reason"], "RUNTIME_METRIC_SAMPLE_COUNT_OUT_OF_BOUNDS")

    def test_future_runtime_evidence_is_unproven(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            now = datetime(2026, 7, 24, tzinfo=timezone.utc)
            build = self._build(root)
            report = evaluate(
                config=self._config(),
                build_dir=build,
                runtime_evidence_path=self._evidence(root, build, captured_at=now + timedelta(minutes=6)),
                now=now,
            )
            self.assertEqual(report["status"], "unproven")
            self.assertEqual(report["runtimeEvidence"]["status"], "RUNTIME_CAPTURE_IN_FUTURE")

    def test_runtime_evidence_for_different_build_is_unproven(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            now = datetime(2026, 7, 24, tzinfo=timezone.utc)
            build = self._build(root)
            evidence = self._evidence(root, build, captured_at=now)
            (build / "assets" / "entry.js").write_bytes(b"different-build")
            report = evaluate(config=self._config(), build_dir=build, runtime_evidence_path=evidence, now=now)
            self.assertEqual(report["status"], "unproven")
            self.assertEqual(report["runtimeEvidence"]["status"], "RUNTIME_BUILD_FINGERPRINT_MISMATCH")

    def test_tampered_recent_evidence_digest_is_unproven(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            now = datetime(2026, 7, 24, tzinfo=timezone.utc)
            build = self._build(root)
            evidence = self._evidence(root, build, captured_at=now)
            payload = json.loads(evidence.read_text(encoding="utf-8"))
            payload["metrics"]["startupP95Ms"] = 0
            evidence.write_text(json.dumps(payload), encoding="utf-8")
            report = evaluate(config=self._config(), build_dir=build, runtime_evidence_path=evidence, now=now)
            self.assertEqual(report["status"], "unproven")
            self.assertEqual(report["runtimeEvidence"]["status"], "RUNTIME_EVIDENCE_DIGEST_MISMATCH")

    def test_hand_authored_evidence_without_recorder_schema_is_unproven(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            now = datetime(2026, 7, 24, tzinfo=timezone.utc)
            build = self._build(root)
            evidence = self._evidence(root, build, captured_at=now)
            payload = json.loads(evidence.read_text(encoding="utf-8"))
            payload.pop("recorderSchema")
            evidence.write_text(json.dumps(self._reseal(payload)), encoding="utf-8")
            report = evaluate(config=self._config(), build_dir=build, runtime_evidence_path=evidence, now=now)
            self.assertEqual(report["status"], "unproven")
            self.assertEqual(report["runtimeEvidence"]["status"], "RUNTIME_RECORDER_SCHEMA_UNSUPPORTED")

    def test_evidence_for_different_budget_config_is_unproven(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            now = datetime(2026, 7, 24, tzinfo=timezone.utc)
            original_config = self._config()
            build = self._build(root)
            evidence = self._evidence(root, build, captured_at=now)
            changed_config = self._config()
            changed_config["runtime"]["cpuP95Percent"] = original_config["runtime"]["cpuP95Percent"] + 1
            report = evaluate(
                config=changed_config,
                build_dir=build,
                runtime_evidence_path=evidence,
                now=now,
            )
            self.assertEqual(report["status"], "unproven")
            self.assertEqual(report["runtimeEvidence"]["status"], "RUNTIME_CONFIG_FINGERPRINT_MISMATCH")

    def test_resealed_aggregate_mismatch_is_unproven(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            now = datetime(2026, 7, 24, tzinfo=timezone.utc)
            build = self._build(root)
            evidence = self._evidence(root, build, captured_at=now)
            payload = json.loads(evidence.read_text(encoding="utf-8"))
            payload["metrics"]["startupP95Ms"] = 0
            evidence.write_text(json.dumps(self._reseal(payload)), encoding="utf-8")
            report = evaluate(config=self._config(), build_dir=build, runtime_evidence_path=evidence, now=now)
            startup = next(result for result in report["results"] if result["name"] == "startupP95Ms")
            self.assertEqual(startup["status"], "unproven")
            self.assertEqual(startup["reason"], "RUNTIME_METRIC_AGGREGATE_MISMATCH")

    def test_negative_and_non_finite_runtime_values_are_unproven(self) -> None:
        for invalid in (-1, float("nan"), float("inf")):
            with self.subTest(invalid=invalid), tempfile.TemporaryDirectory() as temp:
                root = pathlib.Path(temp)
                now = datetime(2026, 7, 24, tzinfo=timezone.utc)
                build = self._build(root)
                evidence = self._evidence(root, build, captured_at=now)
                payload = json.loads(evidence.read_text(encoding="utf-8"))
                payload["metrics"]["cpuP95Percent"] = invalid
                payload["rawSamples"]["cpuP95Percent"] = [invalid] * 3
                payload.pop("evidenceBinding", None)
                if invalid == -1:
                    payload = self._locally_checksum(payload)
                else:
                    payload["evidenceBinding"] = {
                        "schema": "neyvia.runtime-performance-evidence-binding.v1",
                        "algorithm": "sha256",
                        "canonicalization": "json-sort-keys-compact-v1",
                        "digest": "not-valid-for-non-finite-json",
                    }
                evidence.write_text(json.dumps(payload), encoding="utf-8")
                report = evaluate(config=self._config(), build_dir=build, runtime_evidence_path=evidence, now=now)
                self.assertEqual(report["status"], "unproven")

    def test_missing_required_runtime_budget_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            config = self._config()
            del config["runtime"]["cpuP95Percent"]
            with self.assertRaisesRegex(ValueError, "missing required metrics"):
                evaluate(
                    config=config,
                    build_dir=self._build(root),
                    runtime_evidence_path=root / "absent.json",
                    now=datetime(2026, 7, 24, tzinfo=timezone.utc),
                )

    def test_missing_required_build_budget_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            config = self._config()
            del config["build"]["initialCssBytes"]
            with self.assertRaisesRegex(ValueError, "build performance budgets are missing"):
                evaluate(
                    config=config,
                    build_dir=self._build(root),
                    runtime_evidence_path=root / "absent.json",
                    now=datetime(2026, 7, 24, tzinfo=timezone.utc),
                )

    def test_manifest_missing_referenced_asset_is_unproven(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            build = self._build(root)
            manifest_dir = build / ".vite"
            manifest_dir.mkdir()
            (manifest_dir / "manifest.json").write_text(
                json.dumps({"index.html": {"file": "assets/missing.js", "isEntry": True}}),
                encoding="utf-8",
            )
            report = evaluate(
                config=self._config(),
                build_dir=build,
                runtime_evidence_path=root / "absent.json",
                now=datetime(2026, 7, 24, tzinfo=timezone.utc),
            )
            self.assertEqual(report["status"], "unproven")
            self.assertEqual(report["results"][0]["reason"], "BUILD_OUTPUT_INVALID_OR_UNAVAILABLE")

    def test_html_fallback_missing_non_javascript_asset_is_unproven(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            build = self._build(root)
            (build / "index.html").write_text(
                '<script src="/assets/entry.js"></script><img src="/assets/missing-logo.png">',
                encoding="utf-8",
            )
            report = evaluate(
                config=self._config(),
                build_dir=build,
                runtime_evidence_path=root / "absent.json",
                now=datetime(2026, 7, 24, tzinfo=timezone.utc),
            )
            self.assertEqual(report["localBudgetStatus"], "unproven")
            self.assertEqual(report["results"][0]["reason"], "BUILD_OUTPUT_INVALID_OR_UNAVAILABLE")

    def test_report_uses_path_refs_and_diagnostics_redact_sensitive_forms(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp) / "private-workspace"
            report = evaluate(
                config=self._config(),
                build_dir=root / "missing-build",
                runtime_evidence_path=root / "secret-evidence.json",
                now=datetime(2026, 7, 24, tzinfo=timezone.utc),
            )
            encoded = json.dumps(report)
            self.assertNotIn(str(root), encoded)
            self.assertEqual(report["build"]["pathRef"], "build-dir")
            self.assertEqual(report["runtimeEvidence"]["pathRef"], "runtime-evidence")
        redacted = _redact_diagnostic(
            r"C:\Users\paul\secret.txt C:/workspace/private.txt \\nas\share\secret.txt "
            '/volume1/Saclay/private /mnt/data/private /workspace/repo /opt/app /srv/service '
            'Bearer abc.def token=secret-value password="a quoted secret value"'
        )
        for secret in (
            "paul",
            "workspace/private",
            "nas",
            "Saclay",
            "/mnt/data",
            "/workspace/repo",
            "/opt/app",
            "/srv/service",
            "abc.def",
            "secret-value",
            "quoted secret value",
        ):
            self.assertNotIn(secret, redacted)

    def test_cli_failure_uses_stable_code_without_local_path(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            missing = pathlib.Path(temp) / "private" / "missing-config.json"
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                result = verify_main(["--config", str(missing)])
            self.assertEqual(result, 2)
            self.assertIn("PERFORMANCE_VERIFICATION_FAILED", output.getvalue())
            self.assertNotIn(str(missing), output.getvalue())

    def test_missing_build_output_is_unproven_not_an_exception(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            report = evaluate(
                config=self._config(),
                build_dir=root / "missing-dist",
                runtime_evidence_path=root / "absent.json",
                now=datetime(2026, 7, 24, tzinfo=timezone.utc),
            )
            self.assertEqual(report["status"], "unproven")
            self.assertEqual(report["summary"]["unproven"], 9)


if __name__ == "__main__":
    unittest.main()
