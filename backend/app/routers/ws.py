"""WebSocket and overview endpoints."""

import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from jose import JWTError
from sqlalchemy import func, or_, select

from app.database import read_session_factory
from app.dependencies import get_current_user
from app.models.alert import Alert
from app.models.host import Host
from app.models.user import User
from app.security import create_ws_ticket, decode_token as jwt_decode
from app.utils.simulation_filter import include_simulated_param, real_alerts_only, should_exclude_simulated
from app.websocket.manager import ws_manager

logger = logging.getLogger(__name__)
router = APIRouter(tags=["websocket"])


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    try:
        raw = await asyncio.wait_for(websocket.receive_text(), timeout=10.0)
        msg = json.loads(raw)
        if msg.get("type") != "auth" or not msg.get("token"):
            await websocket.close(code=4001)
            return
        token = msg["token"]
    except Exception:
        logger.debug("WebSocket auth handshake failed", exc_info=True)
        await websocket.close(code=4001)
        return

    try:
        payload = jwt_decode(token)
        if payload.get("type") not in ("access", "ws"):
            await websocket.close(code=4001)
            return
    except JWTError:
        await websocket.close(code=4001)
        return

    ws_manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)


@router.post("/ws/token")
async def ws_token(user: User = Depends(get_current_user)):
    return {"token": create_ws_ticket(str(user.id)), "expires_in": 60}


@router.get("/overview")
async def overview(
    include_simulated: bool | None = include_simulated_param(),
    user: User = Depends(get_current_user),
):
    async with read_session_factory()() as db:
        alert_filters = [Alert.status == "open"]
        critical_filters = [Alert.status == "open", Alert.severity == "critical"]
        if should_exclude_simulated(include_simulated):
            alert_filters.append(real_alerts_only())
            critical_filters.append(real_alerts_only())

        # "Online" = enrolled host with a fresh agent heartbeat (agents beat
        # every 30s; 90s = 3 intervals, same threshold as routers/hosts.py).
        # Not Host.status: open critical/high alerts set that to
        # "critical"/"warning" on hosts that are perfectly reachable.
        heartbeat_cutoff = datetime.now(timezone.utc) - timedelta(seconds=90)
        enrolled = Host.api_key_hash.is_not(None)
        # NOTE: sequential awaits — one AsyncSession cannot run concurrent
        # operations (asyncio.gather here raised InvalidRequestError and the
        # endpoint always 500'd).
        total_q = await db.execute(select(func.count()).select_from(Host))
        online_q = await db.execute(
            select(func.count()).select_from(Host).where(enrolled & (Host.last_seen >= heartbeat_cutoff))
        )
        offline_q = await db.execute(
            select(func.count())
            .select_from(Host)
            .where(enrolled & or_(Host.last_seen.is_(None), Host.last_seen < heartbeat_cutoff))
        )
        active_q = await db.execute(select(func.count()).select_from(Alert).where(*alert_filters))
        critical_q = await db.execute(select(func.count()).select_from(Alert).where(*critical_filters))
    return {
        "total_hosts": total_q.scalar_one(),
        "online_hosts": online_q.scalar_one(),
        "offline_hosts": offline_q.scalar_one(),
        "active_alerts": active_q.scalar_one(),
        "critical_alerts": critical_q.scalar_one(),
    }
