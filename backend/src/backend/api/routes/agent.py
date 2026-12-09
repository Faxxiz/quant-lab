from fastapi import APIRouter, HTTPException, Request

from backend.data.agent_runtime import AgentRuntime

router = APIRouter(prefix="/agent", tags=["autonomous agent"])


def get_runtime(request: Request) -> AgentRuntime:
    return request.app.state.agent_runtime


@router.get("")
async def get_agent_status(request: Request):
    return get_runtime(request).status()


async def _control(action: str, request: Request):
    runtime = get_runtime(request)
    try:
        return await getattr(runtime, action)()
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except RuntimeError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.post("/start")
async def start_agent(request: Request):
    return await _control("start", request)


@router.post("/pause")
async def pause_agent(request: Request):
    return await _control("pause", request)


@router.post("/resume")
async def resume_agent(request: Request):
    return await _control("resume", request)


@router.post("/stop")
async def stop_agent(request: Request):
    try:
        return await get_runtime(request).stop()
    except (ValueError, RuntimeError) as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
