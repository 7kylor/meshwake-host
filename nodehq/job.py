"""Opt-in local job hooks. Only the status file is shared with the dashboard."""

import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import tempfile
import time

from nodehq.config import load_settings
from nodehq.services.jobs import MAX_AGE, MAX_BYTES, MAX_JOBS


def report(path: Path, job_id: str, *, title: str | None, kind: str = "agent",
           progress: float | None = None, now: float | None = None) -> None:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", job_id):
        raise ValueError("Use letters, numbers, underscores and dashes for the job ID.")
    if title is not None and (not title.isprintable() or not 1 <= len(title.strip()) <= 96):
        raise ValueError("Use a short, non-sensitive label of up to 96 characters.")
    if progress is not None and not 0 <= progress <= 1:
        raise ValueError("Progress must be between 0 and 1.")
    if kind not in ("blender", "agent"):
        raise ValueError("Choose blender or agent.")
    stamp = time.time() if now is None else now
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (path.parent / ("." + path.name + ".lock")).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        jobs = []
        if path.is_symlink():
            raise ValueError("Choose a regular job status file.")
        if path.exists():
            if not path.is_file() or path.stat().st_size > MAX_BYTES or path.stat().st_nlink != 1:
                raise ValueError("Choose a dedicated job status file.")
            records = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(records, dict) or not isinstance(records.get("jobs"), list):
                raise ValueError("Missing jobs list. No changes made.")
            for item in records["jobs"]:
                if not isinstance(item, dict) or type(item.get("updated_at")) not in (int, float):
                    raise ValueError("Invalid job. No changes made.")
                if item.get("id") != job_id and item["updated_at"] >= stamp - MAX_AGE:
                    jobs.append(item)
        if title is not None:
            jobs.append(dict(id=job_id, title=title.strip(), kind=kind, updated_at=stamp, progress=progress))
        data = json.dumps({"jobs": jobs}, allow_nan=False).encode()
        if len(jobs) > MAX_JOBS or len(data) > MAX_BYTES:
            raise ValueError("The job list is full.")
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            try:
                tmp.write(data)
                tmp.flush()
                os.fsync(tmp.fileno())
                os.replace(tmp.name, path)
            finally:
                Path(tmp.name).unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("id")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--title", help="Visible to all authorized dashboard users")
    mode.add_argument("--finish", action="store_true", help="Remove this job")
    parser.add_argument("--kind", choices=("agent", "blender"), default="agent")
    parser.add_argument("--progress", type=float)
    args = parser.parse_args()
    try:
        path = load_settings().jobs_file
        if path is None:
            parser.error("Set NODEHQ_JOBS_FILE in a live host configuration.")
        report(path, args.id, title=args.title, kind=args.kind, progress=args.progress)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
