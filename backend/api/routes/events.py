import asyncio
import csv
import io
import json
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool

from backend.app.config import settings
from backend.core.database import get_conn
from backend.core.security import permission, resolve_actor, selected_site
from backend.schemas.events import AlarmEventResponse, EventPage
from backend.integrations.adapters import MQTTAdapter, OPCUAAdapter, SimulationAdapter
from backend.services.ingestion import (
    ingest_raw_payload,
    ingest_validated_event,
    quarantine,
    replay,
)

router = APIRouter(prefix="/api/v1/events", tags=["events"])
subscribers = 0


@router.post("")
async def create_event(request: Request, actor=Depends(permission("ingest"))):
    try:
        payload = await request.json() if await request.body() else {}
    except ValueError:
        raise HTTPException(
            422,
            await run_in_threadpool(
                quarantine, actor["site_id"], ["Invalid JSON"], "API"
            ),
        )
    result = await run_in_threadpool(
        ingest_raw_payload, payload, "API", actor["username"], actor["role"]
    )
    if result["status"] == "QUARANTINED":
        raise HTTPException(422, result)
    return result


@router.post("/csv")
async def upload(request: Request, actor=Depends(permission("ingest"))):
    raw = await request.body()
    site = actor["site_id"]

    def ingest():
        try:
            rows = list(
                csv.DictReader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
            )
        except (UnicodeError, csv.Error):
            rows = []
        if not rows or len(rows) > 1000:
            raise HTTPException(
                422, quarantine(site, ["Expected 1–1000 UTF-8 rows"], "CSV")
            )
        if any(r.get("site_id", site) != site for r in rows):
            raise HTTPException(403, "Wrong site")
        return {
            "items": [
                ingest_raw_payload(
                    {"site_id": site, **r}, "CSV", actor["username"], actor["role"]
                )
                for r in rows
            ]
        }

    return await run_in_threadpool(ingest)


@router.post("/simulate")
def simulate(
    site_id: str = Depends(selected_site),
    tag_name: str | None = None,
    state: Literal["ACTIVE", "CLEARED", "ACKNOWLEDGED"] = "ACTIVE",
    count: int = Query(1, ge=1, le=20),
    actor=Depends(permission("ingest")),
):
    if settings.ENVIRONMENT != "SIMULATION" or not any(
        s["site_id"] == site_id and s["environment"] == "SIMULATION"
        for s in actor["sites"]
    ):
        raise HTTPException(403, "Simulation disabled")
    adapter = SimulationAdapter()
    if tag_name and tag_name not in {t[0] for t in adapter._TEMPLATES}:
        raise HTTPException(422, "Unknown simulation tag")
    return {
        "status": "SIMULATED",
        "count": count,
        "results": [
            ingest_validated_event(
                adapter.generate_event(site_id, tag_name, state),
                "SIMULATION",
                actor["username"],
                actor["role"],
            )
            for _ in range(count)
        ],
    }


@router.get("/adapters/status")
def adapters():
    items = [
        OPCUAAdapter().status(),
        MQTTAdapter().status(),
        dict(
            adapter="historian",
            connected=False,
            mode="UNCONFIGURED",
            note="Requires a read-only bridge",
        ),
    ]
    if settings.ENVIRONMENT == "SIMULATION":
        items.insert(0, SimulationAdapter().status())
    return {"adapters": items}


@router.get("/stream")
async def stream(
    request: Request,
    site_id: str = Depends(selected_site),
    last_event_id: int | None = Header(None, ge=0, le=9223372036854775807),
):
    def tail():
        with get_conn(site_id=site_id) as db:
            return db.execute(
                "SELECT COALESCE(MAX(seq),0) AS n FROM event_stream WHERE site_id=:p0",
                (site_id,),
            ).fetchone()["n"]

    cursor = (
        last_event_id if last_event_id is not None else await run_in_threadpool(tail)
    )

    async def generate():
        global subscribers
        nonlocal cursor
        subscribers += 1
        last_auth_check = asyncio.get_running_loop().time()
        try:
            yield f"id: {cursor}\nretry: 2000\nevent: connected\ndata: {{}}\n\n"
            while not await request.is_disconnected():
                now_loop = asyncio.get_running_loop().time()
                if now_loop - last_auth_check >= 30.0:
                    try:
                        await run_in_threadpool(
                            resolve_actor, request.cookies["drishya_session"], site_id
                        )
                    except HTTPException:
                        return
                    last_auth_check = now_loop
                items = await run_in_threadpool(replay, site_id, cursor)
                for item in items:
                    cursor = item.pop("seq")
                    yield f"id: {cursor}\nevent: alarm_event\ndata: {json.dumps(item)}\n\n"
                if len(items) < 100:
                    yield ": heartbeat\n\n"
                    await asyncio.sleep(3)
        finally:
            subscribers -= 1

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"X-Accel-Buffering": "no", "Content-Encoding": "identity"},
    )


@router.get("", response_model=EventPage)
def list_events(
    site_id: str = Depends(selected_site),
    tag_name: str | None = None,
    priority: str | None = None,
    state: str | None = None,
    asset_id: str | None = None,
    console_id: str | None = None,
    search: str | None = None,
    hours: int | None = Query(None, ge=1, le=720),
    start: datetime | None = None,
    end: datetime | None = None,
    order: Literal["asc", "desc"] = "desc",
    cursor_time: datetime | None = None,
    cursor_id: str | None = None,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    params = [site_id]
    clauses = ["site_id=:p0"]

    def bind(v):
        params.append(v)
        return f":p{len(params) - 1}"

    for field, value in dict(
        tag_name=tag_name,
        priority=priority,
        state=state,
        asset_id=asset_id,
        console_id=console_id,
    ).items():
        if field == "state" and value == "ACKNOWLEDGED":
            clauses.append("(acknowledged_at IS NOT NULL OR state='ACKNOWLEDGED')")
            continue
        if value:
            clauses.append(field + "=" + bind(value))
    if hours:
        start = datetime.now(timezone.utc) - timedelta(hours=hours)
    for op, value in [(">=", start), ("<=", end)]:
        if value:
            if not value.tzinfo:
                raise HTTPException(422, "UTC offset required")
            clauses.append(
                "occurred_at" + op + bind(value.astimezone(timezone.utc).isoformat())
            )
    if search:
        param = bind("%" + search.lower() + "%")
        clauses.append(
            "("
            + " OR ".join(
                f"LOWER({f}) LIKE {param}" for f in ["tag_name", "asset_id", "message"]
            )
            + ")"
        )
    if (cursor_time is None) ^ (cursor_id is None):
        raise HTTPException(422, "Both cursor_time and cursor_id are required together")
    if cursor_id is not None and not cursor_id.strip():
        raise HTTPException(422, "cursor_id must not be blank")
    if cursor_id is not None and offset != 0:
        raise HTTPException(422, "offset must be zero when using a cursor")

    base_where = " AND ".join(clauses)
    base_params = list(params)
    if cursor_time is not None and cursor_id is not None:
        if not cursor_time.tzinfo:
            raise HTTPException(422, "UTC offset required for cursor_time")
        ctime = bind(cursor_time.astimezone(timezone.utc).isoformat())
        cid = bind(cursor_id)
        cmp_op = "<" if order == "desc" else ">"
        clauses.append(f"(occurred_at, event_id) {cmp_op} ({ctime}, {cid})")

    where = " AND ".join(clauses)
    with get_conn() as db:
        n = db.execute(
            f"SELECT count(*) AS n FROM alarm_events WHERE {base_where}", base_params
        ).fetchone()["n"]
        offset_clause = (
            ""
            if (cursor_time is not None and cursor_id is not None)
            else f" OFFSET {bind(offset)}"
        )
        rows = [
            dict(r)
            for r in db.execute(
                f"""SELECT event_id,source_event_id,site_id,asset_id,console_id,tag_name,alarm_type,state,priority,message,acknowledged_by,acknowledged_at,occurred_at,received_at,provenance FROM alarm_events WHERE {where}
            ORDER BY occurred_at {order},event_id {order} LIMIT {bind(limit + 1)}{offset_clause}""",
                params,
            )
        ]
        has_more = len(rows) > limit
        page_rows = rows[:limit]
        next_ct = page_rows[-1]["occurred_at"] if (has_more and page_rows) else None
        next_cid = page_rows[-1]["event_id"] if (has_more and page_rows) else None
        return dict(
            total=n,
            limit=limit,
            offset=offset,
            next_cursor_time=next_ct,
            next_cursor_id=next_cid,
            items=page_rows,
        )


@router.get("/{event_id}", response_model=AlarmEventResponse)
def get_event(event_id: str, site_id: str = Depends(selected_site)):
    with get_conn() as db:
        row = db.execute(
            "SELECT * FROM alarm_events WHERE site_id=:p0 AND event_id=:p1",
            (site_id, event_id),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Event not found")
        return dict(row)
