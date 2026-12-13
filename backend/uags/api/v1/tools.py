"""Tool inspection and execution endpoints (Ch. 19)."""

from __future__ import annotations

from fastapi import APIRouter, Request

from uags.api.deps import get_container, ok_response
from uags.api.schemas import ExecuteToolRequest
from uags.domain.permission import Actor

router = APIRouter(tags=["tools"])


@router.get("/tools")
async def list_tools(request: Request):
    c = get_container(request)
    return ok_response(c.tool_registry.list_specs(), request)


@router.post("/tools/{tool_name}/execute")
async def execute_tool(tool_name: str, body: ExecuteToolRequest, request: Request):
    c = get_container(request)
    res = await c.tool_executor.execute(
        tool_name=tool_name,
        args=body.args,
        actor=Actor(id="user", kind="user"),
        project_id=body.project_id,
        approval_id=body.approval_id,
    )
    return ok_response(
        {
            "ok": res.ok,
            "output": res.output,
            "truncated": res.truncated,
            "duration_ms": res.duration_ms,
        },
        request,
    )
