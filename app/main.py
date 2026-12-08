"""FastAPI live read-only server supporting both user-supplied local BYOK keys and server env keys."""

from __future__ import annotations

import datetime as dt
import os
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .analyzer import build_dashboard_payload
from .clients import (
    fetch_garmin_bundle,
    fetch_intervals_bundle,
    load_dotenv_if_present,
    resolve_garmin_key,
    resolve_intervals_key,
)

load_dotenv_if_present()

STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(
    title="Intervals.icu × Garmin 訓練及恢復即時儀表板",
    description="嚴格只讀 API 整合服務：支援用家自攜 API Key (BYOK 儲存於瀏覽器本機) 即時拉取數據，後端零儲存他人資料。",
    version="1.1.0",
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class ServerKeyCache:
    """Short-TTL cache ONLY for server-configured default keys (BYOK requests are never cached on server)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._fetched_at: float = 0.0
        self._intervals_raw: dict[str, Any] | None = None
        self._garmin_raw: dict[str, Any] | None = None

    def get_or_fetch(self, force: bool = False) -> tuple[dict[str, Any], dict[str, Any], bool]:
        ttl = int(os.environ.get("CACHE_TTL_SECONDS", "120") or "120")
        with self._lock:
            now = time.time()
            if (
                not force
                and self._intervals_raw is not None
                and self._garmin_raw is not None
                and (now - self._fetched_at) < ttl
            ):
                return self._intervals_raw, self._garmin_raw, True

            iv_key = resolve_intervals_key()
            gm_key = resolve_garmin_key()

            iv_data = fetch_intervals_bundle(iv_key)
            today_str = iv_data.get("today") or dt.date.today().isoformat()
            yest_str = iv_data.get("yesterday") or (dt.date.today() - dt.timedelta(days=1)).isoformat()
            gm_data = fetch_garmin_bundle(gm_key, yesterday=yest_str, today=today_str)

            self._intervals_raw = iv_data
            self._garmin_raw = gm_data
            self._fetched_at = time.time()
            return iv_data, gm_data, False


_SERVER_CACHE = ServerKeyCache()


def _verify_access_token(
    query_token: str | None,
    header_token: str | None,
) -> None:
    expected = os.environ.get("DASHBOARD_ACCESS_TOKEN", "").strip()
    if not expected:
        return
    provided = (header_token or query_token or "").strip()
    if provided != expected:
        raise HTTPException(status_code=401, detail="需要有效存取通行碼 (DASHBOARD_ACCESS_TOKEN)")


@app.get("/", include_in_schema=False)
def serve_index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
def health_check() -> dict[str, Any]:
    return {
        "status": "ok",
        "read_only": True,
        "byok_supported": True,
        "server_keys_configured": bool(resolve_intervals_key() or resolve_garmin_key()),
        "intervals_configured": bool(resolve_intervals_key()),
        "garmin_configured": bool(resolve_garmin_key()),
        "passcode_protected": bool(os.environ.get("DASHBOARD_ACCESS_TOKEN", "").strip()),
    }


@app.get("/api/dashboard")
def get_live_dashboard(
    refresh: bool = Query(default=False, description="強制略過快取，即時重新向 API 拉取最新數據"),
    anon: bool | None = Query(default=None, description="匿名分享模式（隱藏姓名、實際年齡等個人識別資訊）"),
    token: str | None = Query(default=None, description="可選存取通行碼"),
    x_access_token: str | None = Header(default=None),
    x_intervals_api_key: str | None = Header(default=None, description="用家自攜 Intervals.icu API Key（不落盤、不快取）"),
    x_garmin_api_key: str | None = Header(default=None, description="用家自攜 Garmin Personal API Key（不落盤、不快取）"),
) -> JSONResponse:
    user_iv = (x_intervals_api_key or "").strip()
    user_gm = (x_garmin_api_key or "").strip()
    using_byok = bool(user_iv or user_gm)

    # Only require server passcode when reading the server owner's default keys
    if not using_byok:
        _verify_access_token(token, x_access_token)

    default_anon = os.environ.get("DEFAULT_ANONYMOUS", "false").strip().lower() in ("1", "true", "yes")
    use_anon = default_anon if anon is None else anon

    if using_byok:
        # Never fall back to server owner's keys when a user supplies their own BYOK headers,
        # and never store or cache the user's personal health payload on the server.
        iv_raw = fetch_intervals_bundle(user_iv) if user_iv else {"ok": False, "error": "未輸入 Intervals.icu API Key"}
        today_str = iv_raw.get("today") or dt.date.today().isoformat()
        yest_str = iv_raw.get("yesterday") or (dt.date.today() - dt.timedelta(days=1)).isoformat()
        gm_raw = fetch_garmin_bundle(user_gm, yesterday=yest_str, today=today_str) if user_gm else {"ok": False, "error": "未輸入 Garmin Personal API Key"}
        from_cache = False
    else:
        if not resolve_intervals_key() and not resolve_garmin_key():
            return JSONResponse(
                status_code=200,
                content={
                    "needs_keys": True,
                    "message": "請點擊右上角「API Key 設定」輸入你嘅 Intervals.icu 或 Garmin Personal API Key（只會安全儲存喺你部機嘅瀏覽器）。",
                },
                headers={"Cache-Control": "no-store, max-age=0"},
            )
        iv_raw, gm_raw, from_cache = _SERVER_CACHE.get_or_fetch(force=refresh)

    payload = build_dashboard_payload(iv_raw, gm_raw, anonymous=use_anon)
    payload["meta"]["from_cache"] = from_cache
    payload["meta"]["key_source"] = "browser_local" if using_byok else "server_env"
    return JSONResponse(
        content=payload,
        headers={"Cache-Control": "no-store, max-age=0"},
    )
