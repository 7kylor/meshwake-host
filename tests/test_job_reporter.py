import json
import pytest
from nodehq.job import report


def test_replace_concurrent_and_expire(tmp_path):
    jobs = tmp_path / "private" / "jobs.json"
    report(jobs, "one", title="Build", now=10)
    report(jobs, "two", title="Tests", now=20)
    report(jobs, "one", title="Build", progress=.8, now=30)
    assert [j["id"] for j in json.loads(jobs.read_text())["jobs"]] == ["two", "one"]
    report(jobs, "one", title=None, now=40)
    assert [j["id"] for j in json.loads(jobs.read_text())["jobs"]] == ["two"]
    report(jobs, "other", title=None, now=141)
    assert json.loads(jobs.read_text()) == {"jobs": []}


def test_invalid_update_keeps_prior_state(tmp_path):
    file = tmp_path / "jobs.json"
    file.write_text("{}")
    with pytest.raises(ValueError):
        report(file, "one", title="Build")
    assert file.read_text() == "{}"
    with pytest.raises(ValueError):
        report(file, "one", title="Build", progress=3)
