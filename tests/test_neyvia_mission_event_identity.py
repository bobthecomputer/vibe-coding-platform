from grant_agent.web_backend import FluxioWebBackend


def test_detail_and_delta_events_receive_the_same_stable_identity() -> None:
    event = {
        "missionId": "mission-1",
        "timestamp": "2026-07-25T10:00:00Z",
        "kind": "artifact_delivered",
        "actor": "agent-1",
        "message": "Delivered report.pdf",
    }

    detail = FluxioWebBackend._decorate_mission_events({"events": [event]})
    delta = FluxioWebBackend._decorate_mission_events({"events": [dict(event)]})

    event_id = detail["events"][0]["eventId"]
    assert len(event_id) == 24
    assert delta["events"][0]["eventId"] == event_id
