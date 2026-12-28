"""Native fleet jobs use the same access boundary as the other read-only APIs."""

from dataclasses import replace
import json
import os
import time
from unittest.mock import patch

from fastapi.testclient import TestClient
import pytest

from nodehq.config import load_settings
from nodehq.main import create_app
from nodehq.services.jobs import MAX_BYTES, MAX_JOBS, active_jobs


def _heartbeat(**changes):
    return dict({"id": "tests_1", "title": "Unit tests", "kind": "agent", "updated_at": time.time()}, **changes)


def _read(settings):
    def unexpected(**_):
        pytest.fail("Unconfigured Blender monitor was read")
    return active_jobs(settings, unexpected, demo=False)["jobs"]


def test_disabled_by_default_and_only_authenticated_reads(settings, client):
    reply = client.get("/api/jobs")
    assert reply.status_code == 200 and reply.json() == {"enabled": False, "jobs": []}
    assert reply.headers["Cache-Control"] == "no-store"
    assert client.post("/api/jobs", json={}).status_code == 405
    with TestClient(create_app(settings), base_url="http://localhost") as anonymous:
        assert anonymous.get("/api/jobs").status_code == 401


def test_environment_and_private_path(tmp_path, tmp_root):
    def configured(path):
        with patch.dict(os.environ, {
            "NODEHQ_TESTING": "1", "FILE_BROWSER_ROOT": str(tmp_root),
            "NODEHQ_JOBS_FILE": str(path), "NODEHQ_DEVICE_LABEL": "Workstation",
        }, clear=True):
            return load_settings()

    file = tmp_path / "jobs.json"
    settings = configured(file)
    assert settings.jobs_file == file.resolve() and settings.device_label == "Workstation"
    alias = tmp_path / "alias"
    alias.symlink_to(tmp_root, target_is_directory=True)
    for invalid in [tmp_root / "jobs.json", alias / "jobs.json", "relative.json", tmp_path / "jobs.txt"]:
        with pytest.raises(ValueError, match="NODEHQ_JOBS_FILE"):
            configured(invalid)


def test_blender_and_reported_agent_share_one_read_only_response(settings, tmp_path):
    file = tmp_path / "jobs.json"
    frames = tmp_path / "private-project"
    frames.mkdir()
    first = frames / "0001.png"
    first.write_bytes(b"sample")
    original = _heartbeat(extra="/private/log", progress=None)
    file.write_text(json.dumps({"jobs": [original]}))
    cfg = replace(settings, jobs_file=file, device_label="Studio", blender_render_dir=frames, blender_total_frames=2)
    with TestClient(create_app(cfg), base_url="http://localhost", headers={"X-API-Token": settings.api_token}) as client:
        reply = client.get("/api/jobs")
        assert reply.status_code == 200
        assert "private" not in reply.text
        render, agent = reply.json()["jobs"]
        assert render["kind"] == "blender" and render["progress"] == 0.5
        assert render["title"] == "1 of 2 frames"
        assert agent == {"kind": "agent", "id": "reported-tests_1", "title": "Unit tests",
                         "device": "Studio", "progress": None, "updated_at": original["updated_at"]}
        os.utime(first, (0, 0))
        assert client.get("/api/jobs").json()["jobs"] == [agent]
        (frames / "0002.png").write_bytes(b"sample")
        assert client.get("/api/jobs").json()["jobs"] == [agent]
        file.unlink()
        assert client.get("/api/jobs").json()["jobs"] == []


def test_only_sanitized_recent_heartbeats_are_visible(settings, tmp_path):
    file = tmp_path / "jobs.json"
    now = time.time()
    records = [_heartbeat(updated_at=now, device="Tower", progress=0.75),
               _heartbeat(updated_at=now - 1, title="Older"),
               _heartbeat(id="art", kind="blender", title="Render", progress=0)]
    for i, bad in enumerate([
        {"id": "../file"}, {"id": 1}, {"kind": "other"}, {"kind": []}, {"device": "a" * 65},
        {"updated_at": now - 121}, {"updated_at": now + 40}, {"updated_at": float("nan")},
        {"progress": float("inf")}, {"progress": True}, {"progress": 1.1}, {"progress": -1},
        {"title": "\u202eHidden"}, {"title": "\n"}, {"title": "x" * 97}, {"title": "\ud800"},
    ]):
        records.append(_heartbeat(**{"id": f"bad-{i}", **bad}))
    file.write_text(json.dumps({"jobs": records}))
    agent, blender = _read(replace(settings, jobs_file=file))
    assert agent["progress"] == 0.75 and agent["device"] == "Tower"
    assert blender["progress"] == 0 and blender["kind"] == "blender"


def test_untrusted_or_oversized_feed_is_ignored(settings, tmp_path):
    file = tmp_path / "jobs.json"
    cfg = replace(settings, jobs_file=file)
    good = json.dumps({"jobs": [_heartbeat()]}).encode()
    for data in [b"not json", b"\xff", b"[" * 5000, b'{"jobs": {}}',
                 good + b" " * MAX_BYTES, json.dumps({"jobs": [_heartbeat()] * (MAX_JOBS + 1)}).encode()]:
        file.write_bytes(data)
        assert _read(cfg) == []
    file.unlink()
    target = settings.file_browser_root / "other.json"
    target.write_bytes(good)
    file.symlink_to(target)
    assert _read(cfg) == []
    file.unlink()
    os.link(target, file)
    assert _read(cfg) == []
    file.unlink()
    os.mkfifo(file)
    assert _read(cfg) == []


@pytest.mark.parametrize("hosted", [True, False])
def test_demo_never_reads_host_jobs(settings, monkeypatch, tmp_path, hosted):
    def forbidden(*args, **kwargs):
        pytest.fail("Demo accessed live jobs")
    monkeypatch.setattr("nodehq.services.jobs.open_shared_file", forbidden)
    monkeypatch.setattr("nodehq.services.v2_hub.NodeHQV2Manager.get_blender_status", forbidden)
    cfg = replace(settings, jobs_file=tmp_path / "jobs.json", blender_render_dir=tmp_path,
                  demo_mode=True, hosted_demo=hosted, device_label="private")
    with TestClient(create_app(cfg), base_url="http://localhost", headers={"X-API-Token": settings.api_token}) as client:
        reply = client.get("/api/jobs?demo=false")
        assert reply.status_code == 200 and "private" not in reply.text
        assert {job["kind"] for job in reply.json()["jobs"]} == {"agent", "blender"}
