"""Strictly read-only API clients for Intervals.icu and Garmin Connect Personal API.

Safety guarantees:
- Only GET requests are sent to data endpoints (and one POST solely to Garmin's official
  Personal API token-exchange endpoint to obtain a short-lived read-only Bearer JWT).
- Never modifies activities, planned workouts, wellness entries, or account settings.
- Bearer tokens live exclusively in process memory and are never written to disk or logged.
"""

from __future__ import annotations

import base64
import datetime as dt
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any
from zoneinfo import ZoneInfo

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

INTERVALS_BASE_URL = "https://intervals.icu/api/v1"
GARMIN_GLOBAL_BASE_URL = "https://personal.connectapi.garmin.com"
GARMIN_CN_BASE_URL = "https://personal.connectapi.garmin.cn"
GARMIN_TOKEN_PATH = "/personalapitoken-service/personal-api/personal-api-key/token"


def load_dotenv_if_present(dotenv_path: str = ".env") -> None:
    """Lightweight .env loader without requiring third-party packages."""
    if not os.path.isfile(dotenv_path):
        return
    with open(dotenv_path, "r", encoding="utf-8") as fh:
        for raw_line in fh:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip("'").strip('"')
            if key and key not in os.environ:
                os.environ[key] = val


def resolve_intervals_key() -> str:
    return os.environ.get("INTERVALS_ICU_API_KEY", "").strip()


def resolve_garmin_key() -> str:
    """Prefer GARMIN_CONNECT_PERSONAL_KEY if set, falling back to GARMIN_PERSONAL_API_KEY."""
    for var in ("GARMIN_CONNECT_PERSONAL_KEY", "GARMIN_PERSONAL_API_KEY"):
        val = os.environ.get(var, "").strip()
        # Real Garmin Personal API keys contain dots (~133 chars); skip 328-char proxy placeholders if both exist
        if val and "." in val:
            return val
    for var in ("GARMIN_CONNECT_PERSONAL_KEY", "GARMIN_PERSONAL_API_KEY"):
        val = os.environ.get(var, "").strip()
        if val:
            return val
    return ""


def _http_request(
    method: str,
    url: str,
    headers: dict[str, str],
    timeout: int = 22,
) -> tuple[int, Any]:
    if method not in ("GET", "POST"):
        raise ValueError(f"Disallowed HTTP method: {method}")
    if method == "POST" and not url.endswith(GARMIN_TOKEN_PATH):
        raise ValueError("POST is strictly restricted to Garmin Personal API token exchange.")

    req = urllib.request.Request(url, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            if not raw.strip():
                return resp.status, None
            try:
                return resp.status, json.loads(raw)
            except json.JSONDecodeError:
                return resp.status, raw.strip()
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", errors="replace")[:300]
        except Exception:
            pass
        return exc.code, {"error": f"HTTP {exc.code}", "detail": body}
    except Exception as exc:
        return 0, {"error": str(exc)}


class GarminTokenManager:
    """Thread-safe in-memory JWT cache for Garmin Connect Personal API."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._token: str | None = None
        self._expires_at: float = 0.0
        self._base_url: str = GARMIN_GLOBAL_BASE_URL
        self._key_fingerprint: int = 0

    @staticmethod
    def _decode_exp(jwt_token: str) -> float:
        try:
            parts = jwt_token.split(".")
            if len(parts) < 2:
                return time.time() + 3600
            padded = parts[1] + "=" * (-len(parts[1]) % 4)
            payload = json.loads(base64.urlsafe_b64decode(padded))
            return float(payload.get("exp", time.time() + 3600))
        except Exception:
            return time.time() + 3600

    def get_token(self, api_key: str, force_refresh: bool = False) -> tuple[str | None, str, dict[str, Any]]:
        fp = hash(api_key)
        with self._lock:
            now = time.time()
            if (
                not force_refresh
                and self._token
                and self._key_fingerprint == fp
                and (self._expires_at - now) > 1800
            ):
                return self._token, self._base_url, {}

            preferred_region = os.environ.get("GARMIN_REGION", "global").strip().lower()
            hosts = (
                [GARMIN_CN_BASE_URL, GARMIN_GLOBAL_BASE_URL]
                if preferred_region == "cn"
                else [GARMIN_GLOBAL_BASE_URL, GARMIN_CN_BASE_URL]
            )

            errors: dict[str, Any] = {}
            for host in hosts:
                status, body = _http_request(
                    "POST",
                    f"{host}{GARMIN_TOKEN_PATH}",
                    headers={
                        "Authorization": f"ApiKey {api_key}",
                        "Accept": "*/*",
                        "User-Agent": USER_AGENT,
                    },
                )
                jwt_str: str | None = None
                if status == 200:
                    if isinstance(body, str) and len(body) > 20:
                        jwt_str = body
                    elif isinstance(body, dict):
                        jwt_str = body.get("access_token") or body.get("accessToken") or body.get("token")
                if jwt_str:
                    self._token = jwt_str
                    self._expires_at = self._decode_exp(jwt_str)
                    self._base_url = host
                    self._key_fingerprint = fp
                    return self._token, self._base_url, {}
                errors[host] = status

            return None, GARMIN_GLOBAL_BASE_URL, {"error": "Garmin Personal API 權杖換取失敗", "statuses": errors}


_GARMIN_AUTH = GarminTokenManager()


def fetch_intervals_bundle(api_key: str, days_back: int = 2) -> dict[str, Any]:
    """Read-only fetch of athlete profile, 3-day wellness trend, and recent activities from Intervals.icu."""
    if not api_key:
        return {"ok": False, "error": "未設定 INTERVALS_ICU_API_KEY"}

    basic = base64.b64encode(f"API_KEY:{api_key}".encode("utf-8")).decode("ascii")
    headers = {
        "Authorization": f"Basic {basic}",
        "Accept": "application/json",
        "User-Agent": USER_AGENT,
    }

    st_prof, profile = _http_request("GET", f"{INTERVALS_BASE_URL}/athlete/0", headers)
    if st_prof != 200 or not isinstance(profile, dict):
        return {"ok": False, "error": f"Intervals.icu 認證失敗 (HTTP {st_prof})"}

    tz_name = os.environ.get("DASHBOARD_TIMEZONE", "").strip() or profile.get("timezone") or "Asia/Hong_Kong"
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz_name = "Asia/Hong_Kong"
        tz = ZoneInfo(tz_name)

    now_local = dt.datetime.now(tz)
    today = now_local.date()
    yesterday = today - dt.timedelta(days=1)
    oldest = today - dt.timedelta(days=max(2, days_back))

    st_well, wellness = _http_request(
        "GET",
        f"{INTERVALS_BASE_URL}/athlete/0/wellness?oldest={oldest.isoformat()}&newest={today.isoformat()}",
        headers,
    )
    st_acts, activities = _http_request(
        "GET",
        f"{INTERVALS_BASE_URL}/athlete/0/activities?oldest={yesterday.isoformat()}&newest={today.isoformat()}",
        headers,
    )

    # If no activity in [yesterday, today], also look 1 extra day back for context while tagging date clearly
    if st_acts == 200 and isinstance(activities, list) and not activities:
        st_acts, activities = _http_request(
            "GET",
            f"{INTERVALS_BASE_URL}/athlete/0/activities?oldest={oldest.isoformat()}&newest={today.isoformat()}",
            headers,
        )

    activity_details: list[dict[str, Any]] = []
    if st_acts == 200 and isinstance(activities, list):
        # Sort newest first and inspect up to 3 activities in detail
        sorted_acts = sorted(
            [a for a in activities if isinstance(a, dict) and a.get("id")],
            key=lambda x: x.get("start_date_local") or "",
            reverse=True,
        )
        for act in sorted_acts[:3]:
            aid = urllib.parse.quote(str(act["id"]))
            st_d, detail = _http_request(
                "GET",
                f"{INTERVALS_BASE_URL}/activity/{aid}?intervals=true",
                headers,
            )
            if st_d == 200 and isinstance(detail, dict):
                activity_details.append(detail)
            else:
                activity_details.append(act)

    return {
        "ok": True,
        "timezone": tz_name,
        "today": today.isoformat(),
        "yesterday": yesterday.isoformat(),
        "oldest": oldest.isoformat(),
        "profile": profile,
        "wellness": wellness if st_well == 200 and isinstance(wellness, list) else [],
        "activities": activity_details,
    }


def fetch_garmin_bundle(api_key: str, yesterday: str, today: str) -> dict[str, Any]:
    """Read-only fetch of Garmin Connect Personal API recovery and activity metrics."""
    if not api_key:
        return {"ok": False, "error": "未設定 GARMIN_PERSONAL_API_KEY"}

    token, base_url, err = _GARMIN_AUTH.get_token(api_key)
    if not token:
        return {"ok": False, **err}

    def gget(path: str) -> tuple[int, Any]:
        nonlocal token, base_url
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        }
        st, data = _http_request("GET", f"{base_url}{path}", headers)
        if st == 401:
            new_tok, new_base, _ = _GARMIN_AUTH.get_token(api_key, force_refresh=True)
            if new_tok:
                token, base_url = new_tok, new_base
                headers["Authorization"] = f"Bearer {token}"
                st, data = _http_request("GET", f"{base_url}{path}", headers)
        return st, data

    endpoints = {
        "daily_summaries": f"/usersummary-service/v2/dailysummaries?startDate={yesterday}&endDate={today}",
        "sleep_today": f"/sleep-service/sleep/dailySleep?date={today}",
        "sleep_yesterday": f"/sleep-service/sleep/dailySleep?date={yesterday}",
        "body_battery": f"/wellness-service/wellness/bodyBattery/reports/daily?startDate={yesterday}&endDate={today}",
        "hrv_today": f"/hrv-service/hrv/{today}",
        "hrv_yesterday": f"/hrv-service/hrv/{yesterday}",
        "stress": f"/usersummary-service/stats/stress/daily/{yesterday}/{today}",
        "spo2_today": f"/wellness-service/wellness/daily/spo2acclimation/{today}",
        "spo2_yesterday": f"/wellness-service/wellness/daily/spo2acclimation/{yesterday}",
        "vo2_max": f"/metrics-service/metrics/maxmet/daily/{yesterday}/{today}",
        "fitness_age": f"/fitnessage-service/fitnessage/v2/{today}",
        "heart_rate_today": f"/wellness-service/wellness/dailyHeartRate?date={today}",
        "activities": (
            f"/activitylist-service/activities/search/activities"
            f"?start=0&limit=10&startDate={yesterday}&endDate={today}"
        ),
    }

    out: dict[str, Any] = {"ok": True, "host": base_url}
    for key, path in endpoints.items():
        st, payload = gget(path)
        out[key] = payload if st == 200 else None
        out[f"{key}_status"] = st

    return out
