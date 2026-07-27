from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.flight_recorder import MissionFlightRecorder, read_flight_recorder_events


class MissionFlightRecorderTests(unittest.TestCase):
    def test_records_events_and_builds_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            stdout = root / "stdout.log"
            stderr = root / "stderr.log"
            stdout.write_text("stdout line\n" * 300, encoding="utf-8")
            stderr.write_text("stderr line\n", encoding="utf-8")

            recorder = MissionFlightRecorder(root, "mission_40")
            recorder.append_event(
                kind="phase.started",
                message="Planner started.",
                phase="planner",
                payload={"large": "x" * 1000},
            )
            snapshot = recorder.snapshot(
                current_phase="planner",
                runtime_command="python -m grant_agent.cli run",
                cwd=str(root),
                env_status={"OPENAI_API_KEY": "present_masked"},
                process_ids=[123, 456],
                lease_id="lease_1",
                heartbeat_age_seconds=12,
                queue_reason="front_of_queue",
                stdout_path=stdout,
                stderr_path=stderr,
                changed_files=["src/grant_agent/flight_recorder.py"],
                verifier_result={"status": "pending"},
                next_recovery_action="Continue planner work.",
            )

            events = read_flight_recorder_events(recorder.events_path)

        self.assertEqual(events[0]["schema"], "fluxio.mission_flight_recorder_event.v1")
        self.assertEqual(snapshot["schema"], "fluxio.mission_flight_recorder_snapshot.v1")
        self.assertEqual(snapshot["currentPhase"], "planner")
        self.assertEqual(snapshot["processIds"], [123, 456])
        self.assertIn("stdout line", snapshot["stdoutTail"])
        self.assertEqual(snapshot["stderrTail"], "stderr line\n")
        self.assertEqual(snapshot["changedFiles"], ["src/grant_agent/flight_recorder.py"])
        self.assertEqual(list(recorder.snapshot_path.parent.glob(f".{recorder.snapshot_path.name}.*.tmp")), [])

    def test_snapshot_keeps_last_200_events(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            recorder = MissionFlightRecorder(pathlib.Path(tmp), "mission_tail")
            for index in range(250):
                recorder.append_event(kind=f"event.{index}", message=f"Event {index}")

            snapshot = recorder.snapshot(current_phase="executor")

        self.assertEqual(snapshot["eventCount"], 200)
        self.assertEqual(snapshot["events"][0]["kind"], "event.50")
        self.assertEqual(snapshot["events"][-1]["kind"], "event.249")

    def test_event_reader_skips_corrupt_lines(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "events.jsonl"
            path.write_text('{"kind": "ok"}\nnot-json\n{"kind": "also-ok"}\n', encoding="utf-8")

            events = read_flight_recorder_events(path)

        self.assertEqual([item["kind"] for item in events], ["ok", "also-ok"])


if __name__ == "__main__":
    unittest.main()
