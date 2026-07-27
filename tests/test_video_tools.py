from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from grant_agent.action_executor import HybridExecutionAdapter
from grant_agent.models import PlannedStep
from grant_agent.native_tools import NativeToolRegistry
from grant_agent.video_tools import VideoEvidenceBuilder


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg tools are required")
class VideoToolTests(unittest.TestCase):
    @staticmethod
    def _make_video(root: Path) -> Path:
        output = root / "three-scenes.mp4"
        completed = subprocess.run(
            [
                shutil.which("ffmpeg") or "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=c=red:s=640x360:d=1:r=24",
                "-f",
                "lavfi",
                "-i",
                "color=c=blue:s=640x360:d=1:r=24",
                "-f",
                "lavfi",
                "-i",
                "color=c=green:s=640x360:d=1:r=24",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=880:duration=3:sample_rate=16000",
                "-filter_complex",
                "[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]",
                "-map",
                "[v]",
                "-map",
                "3:a",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-shortest",
                "-y",
                str(output),
            ],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if completed.returncode != 0:
            raise RuntimeError(completed.stderr)
        return output

    def test_inspect_and_digest_create_model_readable_video_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            video = self._make_video(root)
            registry = NativeToolRegistry(root)

            inspected = registry.call("video.inspect", {"path": str(video)})
            digested = registry.call(
                "video.digest",
                {
                    "path": str(video),
                    "maxFrames": 6,
                    "maxSceneFrames": 4,
                    "sceneThreshold": 0.1,
                    "transcribe": "none",
                },
            )

            self.assertTrue(inspected["ok"], inspected["error"])
            self.assertGreater(inspected["result"]["durationSeconds"], 2.5)
            self.assertEqual(inspected["result"]["video"]["width"], 640)
            self.assertTrue(inspected["result"]["audio"]["present"])
            self.assertTrue(digested["ok"], digested["error"])
            self.assertEqual(digested["result"]["sampledFrameCount"], 6)
            self.assertGreaterEqual(digested["result"]["frameCount"], 3)
            self.assertLess(digested["result"]["frameCount"], 6)
            self.assertTrue(Path(digested["result"]["storyboardPath"]).is_file())
            self.assertEqual(digested["result"]["audio"]["status"], "extracted")
            manifest = json.loads(
                Path(digested["result"]["manifestPath"]).read_text(encoding="utf-8")
            )
            self.assertEqual(manifest["schema"], "fluxio.video_digest.v1")
            self.assertEqual(len(manifest["frames"]), 6)
            self.assertTrue(all(item["timecode"] for item in manifest["frames"]))
            self.assertEqual(len(manifest["selectedFrames"]), digested["result"]["frameCount"])
            self.assertTrue(any(not item["quality"]["selected"] for item in manifest["frames"]))

    def test_action_executor_selects_video_digest(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            video = self._make_video(root)
            adapter = HybridExecutionAdapter()
            policy = adapter.build_policy("builder")
            scope = adapter.prepare_scope(root, "mission_video", requested_scope="direct")
            proposal = adapter.build_action_proposal(
                PlannedStep(
                    step_id="step_video",
                    title="Analyze video",
                    description=f"Create model-readable video evidence for {video}",
                ),
                "Review the video storyboard and scene changes.",
                root,
                [],
                "hermes",
                scope,
                policy,
            )

            self.assertEqual(proposal.kind, "native_tool")
            self.assertEqual(proposal.args["tool"], "video.digest")
            self.assertEqual(proposal.args["arguments"]["path"], str(video))
            described = NativeToolRegistry(root).describe("video.digest")
            self.assertIn(
                "timeoutSeconds",
                described["inputSchema"]["properties"],
            )
            with mock.patch.object(
                NativeToolRegistry,
                "call",
                return_value={
                    "ok": True,
                    "error": "",
                    "artifacts": [],
                },
            ) as call:
                record = adapter.execute(
                    proposal,
                    root,
                    scope,
                    policy,
                    timeout_seconds=37,
                )

            self.assertTrue(record.result.ok)
            self.assertEqual(
                call.call_args.args[1]["timeoutSeconds"],
                37,
            )

    def test_video_digest_enforces_one_absolute_deadline(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "deadline-proof.mp4"
            source.write_bytes(b"not-decoded-before-deadline")
            builder = VideoEvidenceBuilder(root)

            with (
                mock.patch(
                    "grant_agent.video_tools.time.monotonic",
                    side_effect=[100.0, 102.0],
                ),
                mock.patch.object(builder, "inspect") as inspect,
            ):
                with self.assertRaisesRegex(
                    TimeoutError,
                    "timed out after 1 seconds",
                ):
                    builder.digest(
                        {
                            "path": str(source),
                            "timeoutSeconds": 1,
                        }
                    )

            inspect.assert_not_called()


if __name__ == "__main__":
    unittest.main()
