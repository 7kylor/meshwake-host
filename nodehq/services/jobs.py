"""Read user-reported job status and the configured Blender frame monitor."""

from __future__ import annotations

from collections.abc import Callable
import json
import re
import time
from typing import Any

from nodehq.config import Settings
from nodehq.services.files import open_shared_file

MAX_BYTES = 64 * 1024
MAX_JOBS = 64
MAX_AGE = 120
MAX_CLOCK_SKEW = 30


def _label(value: Any, limit: int) -> str | None:
    if isinstance(value, str) and value.isprintable() and 1 <= len(value.strip()) <= limit:
        return value.strip()
    return None


def _heartbeats(settings: Settings, device: str, now: float) -> list[dict[str, Any]]:
    path = settings.jobs_file
    if path is None:
        return []
    try:
        if path.parent.resolve() != path.parent:
            return []
        # Check directory identity too, including case aliases on a case-insensitive volume.
        root = settings.file_browser_root
        if root.exists() and any(parent.samefile(root) for parent in path.parents):
            return []
        # Reuse the descriptor checks for a regular file with one link and no symlinks.
        with open_shared_file(path.parent, path.name) as handle:
            raw = handle.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            return []
        payload = json.loads(raw.decode("utf-8"))
    except (OSError, ValueError, RecursionError, RuntimeError):
        return []
    records = payload.get("jobs") if isinstance(payload, dict) else None
    if not isinstance(records, list) or len(records) > MAX_JOBS:
        return []

    jobs: dict[str, dict[str, Any]] = {}
    for item in records:
        if not isinstance(item, dict):
            continue
        job_id = item.get("id")
        kind = item.get("kind")
        title = _label(item.get("title"), 96)
        source = _label(item.get("device", device), 64)
        stamp = item.get("updated_at")
        progress = item.get("progress")
        if not isinstance(job_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", job_id):
            continue
        if not title or not source or kind not in ("blender", "agent"):
            continue
        if type(stamp) not in (float, int) or not now - MAX_AGE <= stamp <= now + MAX_CLOCK_SKEW:
            continue
        if progress is not None and (type(progress) not in (float, int) or not 0 <= progress <= 1):
            continue
        if job_id in jobs and jobs[job_id]["updated_at"] >= stamp:
            continue
        # Project public fields explicitly. Never forward logs, command lines or other keys.
        jobs[job_id] = {
            "id": "reported-" + job_id, "kind": kind, "title": title, "device": source,
            "progress": progress, "updated_at": stamp,
        }
    return list(jobs.values())


def active_jobs(settings: Settings, blender_status: Callable[..., dict[str, Any]], *, demo: bool) -> dict[str, Any]:
    now = time.time()
    if demo or settings.demo_mode or settings.hosted_demo:
        return {"enabled": True, "jobs": [
            {"id": "demo-render", "kind": "blender", "title": "Studio render", "device": "Workstation PC",
             "progress": 0.64, "updated_at": now},
            {"id": "demo-test", "kind": "agent", "title": "Running tests", "device": "Mac Studio",
             "progress": None, "updated_at": now},
        ]}

    device = _label(settings.device_label, 64) or "Host"
    jobs = _heartbeats(settings, device, now)
    if settings.blender_render_dir is not None:
        status = blender_status(demo=False)
        if status["status"] == "rendering":
            done, total = status["frames_done"], status["frames_total"]
            jobs.insert(0, {
                "id": "blender-monitor", "kind": "blender", "title": f"{done} of {total} frames",
                "device": device, "progress": done / total, "updated_at": now,
            })
    enabled = settings.jobs_file is not None or settings.blender_render_dir is not None
    return {"enabled": enabled, "jobs": jobs}
