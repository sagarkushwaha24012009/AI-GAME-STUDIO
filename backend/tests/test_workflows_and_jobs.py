"""DAG workflow 17-rule validator, job scheduler, resource guard, cancel, and recovery tests."""

from __future__ import annotations

import asyncio
from pathlib import Path

from uags.app import build_container
from uags.config import Settings
from uags.infra.memory import ResourceGovernor
from uags.services.jobs.recovery import recover_interrupted_jobs
from uags.services.workflows.validator import find_cycle, parse_workflow_dict, validate_workflow


def test_find_cycle_is_deterministic() -> None:
    cycle = find_cycle(["a", "b", "c"], [("a", "b"), ("b", "c"), ("c", "a")])
    assert cycle == ["a", "b", "c", "a"]


def test_workflow_validator_catches_cycle_and_missing_tool(temp_settings: Settings) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    c = build_container(settings=temp_settings, repo_root=repo_root)
    try:
        bad = parse_workflow_dict(
            {
                "id": "bad_wf",
                "name": "Cyclic Bad Workflow",
                "version": 1,
                "nodes": [
                    {"id": "n1", "type": "tool", "tool": "no.such.tool"},
                    {"id": "n2", "type": "noop"},
                ],
                "edges": [
                    {"from": "n1", "to": "n2"},
                    {"from": "n2", "to": "n1"},
                ],
            }
        )
        rep = validate_workflow(bad, tool_registry=c.tool_registry)
        assert not rep.valid
        rule_ids = {i.rule_id for i in rep.issues}
        assert "WF010" in rule_ids
        assert "WF013" in rule_ids
    finally:
        c.db.close()


async def test_job_scheduler_runs_checkpoints_and_recovers(temp_settings: Settings) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    c = build_container(settings=temp_settings, repo_root=repo_root)
    try:
        job = c.jobs.submit("demo.sleep", params={"steps": 3, "step_delay_s": 0.01})
        assert job["state"] == "queued"

        launched = await c.jobs.schedule_once()
        assert launched == 1
        for _ in range(40):
            await asyncio.sleep(0.02)
            cur = c.jobs.get_job(job["id"])
            if cur["state"] == "succeeded":
                break
        cur = c.jobs.get_job(job["id"])
        assert cur["state"] == "succeeded"
        steps = c.jobs.get_steps(job["id"])
        assert len(steps) == 3

        j2 = c.jobs.submit("demo.sleep", params={"steps": 1})
        with c.db.write_session() as session:
            from uags.infra.models import JobRow

            row = session.get(JobRow, j2["id"])
            assert row is not None
            row.state = "running"
            session.add(row)
            session.commit()
        recovered = recover_interrupted_jobs(c.db, c.audit, c.events)
        assert j2["id"] in recovered
        assert c.jobs.get_job(j2["id"])["state"] == "interrupted"
    finally:
        c.db.close()


async def test_heavy_job_deferred_when_memory_floor_exceeded(temp_settings: Settings) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    temp_settings.limits.memory_floor_mb = 10_000_000
    c = build_container(settings=temp_settings, repo_root=repo_root)
    try:
        assert isinstance(c.governor, ResourceGovernor)
        heavy = c.jobs.submit("demo.sleep", job_class="heavy", estimated_peak_mb=1024)
        launched = await c.jobs.schedule_once()
        assert launched == 0
        cur = c.jobs.get_job(heavy["id"])
        assert cur["state"] == "queued"
        assert "Needs" in (cur["queue_reason"] or "")
    finally:
        c.db.close()
