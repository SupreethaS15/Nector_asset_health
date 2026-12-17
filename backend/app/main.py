"""FastAPI application entrypoint with lifespan init, WebSocket stream, and routers."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from backend.app.core.config import get_settings
from backend.app.core.database import Base, engine
from backend.app.routers import alerts, assets, auth, dashboard, readings, work_orders
from backend.app.seed import seed_database
from backend.app.services.ws_manager import ws_manager
from ml.config import ARTIFACTS_DIR, ASSET_TYPES
from ml.train import train_all


@asynccontextmanager
async def lifespan(_: FastAPI):
    missing_bundles = any(not (ARTIFACTS_DIR / f"{t}_bundle.joblib").exists() for t in ASSET_TYPES)
    if missing_bundles:
        train_all()
    Base.metadata.create_all(bind=engine)
    ws_manager.set_loop(asyncio.get_running_loop())
    seed_database()
    yield


settings = get_settings()

app = FastAPI(
    title=settings.APP_NAME,
    version="1.0.0",
    description="Predictive asset health monitoring, ML diagnostics, alert grouping, and work order management.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(assets.router)
app.include_router(readings.router)
app.include_router(alerts.router)
app.include_router(work_orders.router)
app.include_router(dashboard.router)


@app.get("/health", tags=["System"])
def health_check():
    return {"status": "ok", "service": settings.APP_NAME}


@app.websocket("/ws/live")
async def websocket_live(websocket: WebSocket):
    await ws_manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
