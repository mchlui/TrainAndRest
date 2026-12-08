"""Data normalization, privacy redaction, and dynamic Cantonese coaching analysis."""

from __future__ import annotations

import datetime as dt
from typing import Any
from zoneinfo import ZoneInfo


def fmt_pace(mps: float | None) -> str:
    if not mps or mps <= 0.1:
        return "—"
    sec = 1000.0 / mps
    mins = int(sec // 60)
    secs = int(round(sec % 60))
    if secs == 60:
        mins += 1
        secs = 0
    return f"{mins}:{secs:02d}"


def fmt_duration_clock(seconds: float | int | None) -> str:
    if not seconds or seconds <= 0:
        return "0:00"
    total = int(round(seconds))
    hrs = total // 3600
    mins = (total % 3600) // 60
    secs = total % 60
    if hrs > 0:
        return f"{hrs}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def fmt_duration_hk(seconds: float | int | None) -> str:
    if not seconds or seconds <= 0:
        return "—"
    total = int(round(seconds))
    hrs = total // 3600
    mins = (total % 3600) // 60
    if hrs > 0:
        return f"{hrs}小時{mins:02d}分"
    return f"{mins}分鐘"


def _extract_daily_summaries_map(raw: Any) -> dict[str, dict[str, Any]]:
    items: list[Any] = []
    if isinstance(raw, dict) and isinstance(raw.get("data"), list):
        items = raw["data"]
    elif isinstance(raw, list):
        items = raw
    out: dict[str, dict[str, Any]] = {}
    for item in items:
        if isinstance(item, dict) and item.get("calendarDate"):
            out[str(item["calendarDate"])] = item
    return out


def _normalize_sleep(raw: Any, tz: ZoneInfo) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    dto = raw.get("dailySleepDTO") if isinstance(raw.get("dailySleepDTO"), dict) else raw
    sleep_secs = dto.get("sleepTimeSeconds")
    if not sleep_secs:
        return None

    scores = dto.get("sleepScores") or {}
    overall = (scores.get("overall") or {}).get("value")
    deep_s = int(dto.get("deepSleepSeconds") or 0)
    light_s = int(dto.get("lightSleepSeconds") or 0)
    rem_s = int(dto.get("remSleepSeconds") or 0)
    awake_s = int(dto.get("awakeSleepSeconds") or 0)
    denom = max(1, deep_s + light_s + rem_s + awake_s)

    def fmt_ts(ms_val: Any) -> str | None:
        if isinstance(ms_val, (int, float)) and ms_val > 1e11:
            # Garmin sleepStartTimestampLocal is epoch-shifted to local wall clock; use GMT if present
            return dt.datetime.fromtimestamp(ms_val / 1000.0, tz=dt.timezone.utc).astimezone(tz).strftime("%H:%M")
        return None

    start_hm = fmt_ts(dto.get("sleepStartTimestampGMT"))
    end_hm = fmt_ts(dto.get("sleepEndTimestampGMT"))

    next_need = dto.get("nextSleepNeed") or dto.get("sleepNeed") or {}
    need_mins = next_need.get("actual")
    baseline_mins = next_need.get("baseline")

    return {
        "date": dto.get("calendarDate"),
        "sleep_seconds": int(sleep_secs),
        "duration_hk": fmt_duration_hk(sleep_secs),
        "score": overall,
        "qualifier": (scores.get("overall") or {}).get("qualifierKey"),
        "deep_seconds": deep_s,
        "light_seconds": light_s,
        "rem_seconds": rem_s,
        "awake_seconds": awake_s,
        "deep_hk": fmt_duration_hk(deep_s),
        "light_hk": fmt_duration_hk(light_s),
        "rem_hk": fmt_duration_hk(rem_s),
        "awake_hk": fmt_duration_hk(awake_s) if awake_s >= 60 else "0分",
        "deep_pct": round(deep_s / denom * 100, 1),
        "light_pct": round(light_s / denom * 100, 1),
        "rem_pct": round(rem_s / denom * 100, 1),
        "awake_pct": round(awake_s / denom * 100, 1),
        "awake_count": dto.get("awakeCount", 0),
        "avg_stress": dto.get("avgSleepStress"),
        "avg_hr": dto.get("avgHeartRate"),
        "avg_spo2": dto.get("averageSpO2Value"),
        "lowest_spo2": dto.get("lowestSpO2Value"),
        "avg_respiration": dto.get("averageRespirationValue"),
        "start_hm": start_hm,
        "end_hm": end_hm,
        "recommended_need_hk": fmt_duration_hk(need_mins * 60) if need_mins else None,
        "baseline_need_hk": fmt_duration_hk(baseline_mins * 60) if baseline_mins else None,
        "need_mins": need_mins,
    }


def _normalize_hrv(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    summary = raw.get("hrvSummary") if isinstance(raw.get("hrvSummary"), dict) else raw
    if not summary or summary.get("lastNightAvg") is None:
        return None
    baseline = summary.get("baseline") or {}
    return {
        "date": summary.get("calendarDate"),
        "last_night_avg": summary.get("lastNightAvg"),
        "weekly_avg": summary.get("weeklyAvg"),
        "five_min_high": summary.get("lastNight5MinHigh"),
        "status": summary.get("status") or "UNKNOWN",
        "low_upper": baseline.get("lowUpper"),
        "balanced_low": baseline.get("balancedLow"),
        "balanced_upper": baseline.get("balancedUpper"),
        "readings_count": len(raw.get("hrvReadings") or []),
    }


def _normalize_body_battery(raw: Any, tz: ZoneInfo) -> dict[str, dict[str, Any]]:
    items = raw if isinstance(raw, list) else ([raw] if isinstance(raw, dict) else [])
    out: dict[str, dict[str, Any]] = {}
    for item in items:
        if not isinstance(item, dict) or not item.get("date"):
            continue
        date_str = str(item["date"])
        arr = item.get("bodyBatteryValuesArray") or []
        pts = []
        for row in arr:
            if isinstance(row, list) and len(row) >= 2 and row[0] and row[1] is not None:
                hm = dt.datetime.fromtimestamp(row[0] / 1000.0, tz=tz).strftime("%H:%M")
                pts.append({"t": hm, "v": int(row[1])})
        if len(pts) > 16:
            step = max(1, len(pts) // 14)
            sampled = pts[::step]
            if sampled[-1] != pts[-1]:
                sampled.append(pts[-1])
            pts = sampled
        vals = [p["v"] for p in pts]
        events = []
        for ev in item.get("bodyBatteryActivityEvent") or []:
            if isinstance(ev, dict):
                events.append({
                    "type": ev.get("eventType"),
                    "impact": ev.get("bodyBatteryImpact"),
                })
        out[date_str] = {
            "date": date_str,
            "charged": item.get("charged"),
            "drained": item.get("drained"),
            "min": min(vals) if vals else None,
            "max": max(vals) if vals else None,
            "latest": vals[-1] if vals else None,
            "points": pts,
            "events": events,
        }
    return out


def _normalize_activity(
    iv_act: dict[str, Any] | None,
    garmin_acts: list[dict[str, Any]],
) -> dict[str, Any] | None:
    if not iv_act and not garmin_acts:
        return None

    g_match: dict[str, Any] | None = None
    if garmin_acts:
        g_match = garmin_acts[0]
        if iv_act and iv_act.get("start_date_local"):
            iv_prefix = str(iv_act["start_date_local"])[:16].replace("T", " ")
            for ga in garmin_acts:
                if str(ga.get("startTimeLocal", ""))[:16] == iv_prefix:
                    g_match = ga
                    break

    base = iv_act or {}
    g = g_match or {}

    dist_m = float(base.get("distance") or g.get("distance") or 0.0)
    moving_s = float(base.get("moving_time") or g.get("movingDuration") or g.get("duration") or 0.0)
    avg_speed = float(base.get("pace") or base.get("average_speed") or g.get("averageSpeed") or 0.0)
    gap_speed = float(base.get("gap") or 0.0)

    garmin_elev = g.get("elevationGain")
    iv_elev = base.get("total_elevation_gain")
    elev_gain = garmin_elev if garmin_elev is not None else iv_elev
    elev_loss = g.get("elevationLoss") if g.get("elevationLoss") is not None else base.get("total_elevation_loss")

    zone_times = base.get("icu_hr_zone_times") or []
    zone_bounds = base.get("icu_hr_zones") or []
    total_z = sum(zone_times) if zone_times else 0
    zones_out = []
    zone_names = ["Z1 恢復", "Z2 有氧", "Z3 節奏", "Z4 閾值", "Z5 無氧", "Z6", "Z7"]
    for idx, secs in enumerate(zone_times[:5]):
        pct = round(secs / total_z * 100, 1) if total_z > 0 else 0.0
        upper = zone_bounds[idx] if idx < len(zone_bounds) else None
        lower = (zone_bounds[idx - 1] + 1) if idx > 0 and (idx - 1) < len(zone_bounds) else None
        bound_str = f"≤{upper}" if idx == 0 and upper else (f"{lower}–{upper}" if lower and upper else "")
        zones_out.append({
            "zone": idx + 1,
            "name": zone_names[idx],
            "bounds": bound_str,
            "seconds": int(secs),
            "duration": fmt_duration_clock(secs),
            "pct": pct,
        })

    splits_out = []
    for idx, sp in enumerate(base.get("icu_intervals") or []):
        if not isinstance(sp, dict):
            continue
        cad_raw = sp.get("average_cadence")
        spm = int(round(cad_raw * 2)) if cad_raw and cad_raw < 120 else (int(round(cad_raw)) if cad_raw else None)
        splits_out.append({
            "km": f"KM {idx + 1}",
            "dist_km": f"{(sp.get('distance') or 0) / 1000.0:.2f} km",
            "pace": fmt_pace(sp.get("average_speed")),
            "gap": fmt_pace(sp.get("gap")),
            "avg_hr": sp.get("average_heartrate"),
            "max_hr": sp.get("max_heartrate"),
            "cadence_spm": spm,
            "zone": sp.get("zone") or 1,
        })

    cad_iv = base.get("average_cadence")
    moving_spm = int(round(cad_iv * 2)) if cad_iv and cad_iv < 120 else (int(round(cad_iv)) if cad_iv else None)
    garmin_spm = int(round(g["averageRunningCadenceInStepsPerMinute"])) if g.get("averageRunningCadenceInStepsPerMinute") else moving_spm

    stride_cm = None
    if g.get("avgStrideLength"):
        stride_cm = round(float(g["avgStrideLength"]), 1)
    elif base.get("average_step_length"):
        stride_cm = round(float(base["average_step_length"]) / 10.0, 1)
    elif base.get("average_stride"):
        stride_cm = round(float(base["average_stride"]) * 100.0, 1)

    vo_cm = None
    if g.get("avgVerticalOscillation"):
        vo_cm = round(float(g["avgVerticalOscillation"]), 2)
    elif base.get("average_vertical_oscillation"):
        vo_cm = round(float(base["average_vertical_oscillation"]) / 10.0, 2)

    start_local = str(base.get("start_date_local") or g.get("startTimeLocal") or "").replace("T", " ")[:16]

    return {
        "name": base.get("name") or g.get("activityName") or "最新訓練",
        "type": base.get("type") or (g.get("activityType") or {}).get("typeKey") or "Run",
        "start_local": start_local,
        "device": base.get("device_name") or g.get("manufacturer") or "Garmin",
        "distance_km": round(dist_m / 1000.0, 2),
        "duration_clock": fmt_duration_clock(moving_s),
        "pace": fmt_pace(avg_speed),
        "gap": fmt_pace(gap_speed) if gap_speed else None,
        "avg_hr": int(round(base.get("average_heartrate") or g.get("averageHR") or 0)) or None,
        "max_hr": int(round(base.get("max_heartrate") or g.get("maxHR") or 0)) or None,
        "lthr": base.get("lthr"),
        "elev_gain_m": round(float(elev_gain), 0) if elev_gain is not None else None,
        "elev_loss_m": round(float(elev_loss), 0) if elev_loss is not None else None,
        "garmin_elev_m": round(float(garmin_elev), 0) if garmin_elev is not None else None,
        "intervals_elev_m": round(float(iv_elev), 0) if iv_elev is not None else None,
        "icu_load": base.get("icu_training_load"),
        "garmin_load": round(float(g["activityTrainingLoad"]), 1) if g.get("activityTrainingLoad") else None,
        "trimp": round(float(base["trimp"]), 1) if base.get("trimp") else None,
        "intensity_pct": round(float(base["icu_intensity"]), 1) if base.get("icu_intensity") else None,
        "aerobic_te": round(float(g["aerobicTrainingEffect"]), 1) if g.get("aerobicTrainingEffect") is not None else None,
        "anaerobic_te": round(float(g["anaerobicTrainingEffect"]), 1) if g.get("anaerobicTrainingEffect") is not None else None,
        "te_label": g.get("trainingEffectLabel"),
        "avg_power": int(round(g["avgPower"])) if g.get("avgPower") else base.get("icu_average_watts"),
        "norm_power": int(round(g["normPower"])) if g.get("normPower") else base.get("icu_weighted_avg_watts"),
        "max_power": int(round(g["maxPower"])) if g.get("maxPower") else None,
        "calories": int(round(base.get("calories") or g.get("calories") or 0)) or None,
        "water_ml": int(round(g["waterEstimated"])) if g.get("waterEstimated") else None,
        "cadence_spm": garmin_spm,
        "max_cadence_spm": int(round(g["maxRunningCadenceInStepsPerMinute"])) if g.get("maxRunningCadenceInStepsPerMinute") else None,
        "moving_cadence_spm": moving_spm,
        "gct_ms": int(round(g.get("avgGroundContactTime") or base.get("average_stance_time") or 0)) or None,
        "gct_pct": round(float(base["average_stance_time_percent"]), 1) if base.get("average_stance_time_percent") else None,
        "stride_cm": stride_cm,
        "vertical_osc_cm": vo_cm,
        "vertical_ratio_pct": round(float(g.get("avgVerticalRatio") or base.get("average_vertical_ratio") or 0), 1) or None,
        "temp_min": g.get("minTemperature") or base.get("min_temp"),
        "temp_max": g.get("maxTemperature") or base.get("max_temp"),
        "temp_avg": round(float(base["average_temp"]), 1) if base.get("average_temp") else None,
        "rpe": base.get("icu_rpe"),
        "feel": base.get("feel"),
        "z1_z2_pct": round(sum(z["pct"] for z in zones_out[:2]), 1) if zones_out else None,
        "zones": zones_out,
        "splits": splits_out,
    }


def _generate_cantonese_coaching(
    latest_w: dict[str, Any],
    prev_w: dict[str, Any] | None,
    hrv_today: dict[str, Any] | None,
    sleep_today: dict[str, Any] | None,
    bb_today: dict[str, Any] | None,
    stress_today: int | None,
    activity: dict[str, Any] | None,
) -> dict[str, Any]:
    """Deterministic, data-grounded Cantonese coaching summary & readiness score."""
    score = 70
    badges: list[dict[str, str]] = []

    tsb = latest_w.get("tsb")
    acwr = latest_w.get("acwr")
    if tsb is not None:
        if tsb >= -10:
            score += 6
        elif tsb < -20:
            score -= 10
        elif tsb < -14:
            score -= 5

    # HRV assessment
    hrv_val = (hrv_today or {}).get("last_night_avg") or latest_w.get("hrv")
    bal_low = (hrv_today or {}).get("balanced_low")
    bal_high = (hrv_today or {}).get("balanced_upper")
    hrv_status = (hrv_today or {}).get("status")

    if hrv_status == "BALANCED" or (hrv_val and bal_low and bal_low <= hrv_val <= (bal_high or 999)):
        score += 10
        badges.append({"text": "HRV 處於平衡區", "tone": "good"})
    elif hrv_status == "UNBALANCED":
        score -= 6
        diff = (bal_low - hrv_val) if (bal_low and hrv_val and hrv_val < bal_low) else None
        badge_txt = f"HRV 差 {int(round(diff))} ms 返平衡區" if diff else "HRV 未平衡"
        badges.append({"text": badge_txt, "tone": "warn"})
    elif hrv_status in ("LOW", "POOR"):
        score -= 14
        badges.append({"text": "HRV 偏低需休息", "tone": "bad"})

    # Sleep assessment
    sleep_score = (sleep_today or {}).get("score") or latest_w.get("sleep_score")
    if sleep_score:
        if sleep_score >= 80:
            score += 8
            badges.insert(0, {"text": f"睡眠高質 ({int(sleep_score)}分)", "tone": "good"})
        elif sleep_score >= 65:
            score += 2
        else:
            score -= 10
            badges.insert(0, {"text": f"睡眠不足 ({int(sleep_score)}分)", "tone": "warn"})

    # Body Battery & Stress
    bb_peak = (bb_today or {}).get("max")
    if bb_peak:
        if bb_peak >= 85:
            score += 4
        elif bb_peak < 60:
            score -= 8
    if stress_today is not None and stress_today <= 25:
        score += 2

    score = max(25, min(98, int(round(score))))

    # Executive Headline Paragraph
    parts = []
    if sleep_score and prev_w and prev_w.get("sleep_score"):
        delta_s = int(round(sleep_score - prev_w["sleep_score"]))
        if delta_s >= 10:
            parts.append(f"尋晚睡眠質素大反彈（由 {int(prev_w['sleep_score'])} 升上 {int(sleep_score)} 分）")
        else:
            parts.append(f"昨晚睡眠得分 {int(sleep_score)} 分（{latest_w.get('sleep_hk') or ''}）")
    elif sleep_score:
        parts.append(f"昨晚睡眠得分 {int(sleep_score)} 分")

    if bb_today and bb_today.get("charged"):
        parts.append(f"Body Battery 充咗 +{bb_today['charged']} 上到峰值 {bb_today.get('max')}（現餘 {bb_today.get('latest')}）")

    if tsb is not None:
        parts.append(f"體能狀態 Form (TSB) 去到 {tsb:+.1f}（負荷比 {acwr:.2f}）")

    if hrv_status == "UNBALANCED" and bal_low and hrv_val:
        parts.append(
            f"不過 Garmin 顯示 HRV（{int(hrv_val)} ms）仲係「未平衡」（個人平衡帶 {bal_low}–{bal_high} ms），"
            "今日最啱輕鬆有氧恢復或者唞多陣，唔好急住摧谷高強度。"
        )
    elif score >= 78:
        parts.append("身體恢復訊號相當理想，今日可以按計劃進行正常有氧或中強度訓練！")
    else:
        parts.append("身體仲消化緊近期訓練負荷，建議今日以 Z1–Z2 輕鬆活動或主動伸展為主。")

    headline = "，".join(parts[:3]) + ("。" + parts[3] if len(parts) > 3 else "。")

    # Three structured coaching cards
    training_tips = []
    if tsb is not None:
        training_tips.append(
            f"目前 CTL {latest_w.get('ctl')}、ATL {latest_w.get('atl')}、TSB {tsb:+.1f}（負荷比 {acwr:.2f}），"
            + ("疲勞正穩步回落。" if (prev_w and prev_w.get("atl", 0) > latest_w.get("atl", 0)) else "留意短期負荷累積。")
        )
    if hrv_status in ("UNBALANCED", "LOW", "POOR"):
        training_tips.append("由於 HRV 未返平衡區，今日建議做 30–45 分鐘 Z1–Z2 輕鬆跑（心率 ≤138 bpm）或者直接休息。")
        training_tips.append("等聽朝 HRV 升返入個人平衡區（≥" + str(bal_low or 60) + " ms）先再安排節奏跑或間歇課表。")
    else:
        training_tips.append("恢復指標穩健，可以進行 45–60 分鐘有氧基礎跑，或按週計劃執行品質課。")

    recovery_tips = []
    if sleep_today:
        recovery_tips.append(
            f"昨晚深層睡眠佔 {sleep_today['deep_pct']}%（{sleep_today['deep_hk']}），"
            f"REM 佔 {sleep_today['rem_pct']}%（{sleep_today['rem_hk']}），夜醒 {sleep_today['awake_count']} 次。"
        )
        if sleep_today.get("rem_pct", 25) < 18 and sleep_today.get("start_hm"):
            recovery_tips.append(
                f"昨晚 {sleep_today['start_hm']} 先入睡令後半夜 REM 偏少；今晚試下提早喺 23:30 前上床，補返足 REM 週期。"
            )
        if sleep_today.get("recommended_need_hk"):
            recovery_tips.append(f"Garmin 今晚個人化睡眠建議為 {sleep_today['recommended_need_hk']}。")
    if latest_w.get("rhr"):
        recovery_tips.append(f"今日靜息心率 {latest_w['rhr']} bpm，全天平均壓力 {stress_today if stress_today is not None else '—'}。")

    technique_tips = []
    if activity:
        technique_tips.append(
            f"最近一課「{activity['name']}」（{activity['distance_km']} km · 均速 {activity['pace']}/km · 均心 {activity['avg_hr']} bpm）"
            + (f"，Z1–Z2 佔 {activity['z1_z2_pct']}%，有氧控制非常自律。" if activity.get("z1_z2_pct") else "。")
        )
        if activity.get("water_ml"):
            technique_tips.append(f"該課氣溫 {activity.get('temp_min') or '—'}–{activity.get('temp_max') or '—'}°C，估計流汗 {activity['water_ml']} ml，記得補充足夠水份同電解質。")
        if activity.get("cadence_spm"):
            technique_tips.append(
                f"跑姿平均步頻 {activity['cadence_spm']} spm、觸地 {activity.get('gct_ms') or '—'} ms、垂直比 {activity.get('vertical_ratio_pct') or '—'}%，"
                "平路輕鬆跑可維持輕快細步頻以減輕下肢負荷。"
            )
    else:
        technique_tips.append("過去 24–48 小時未有新運動紀錄，正好讓肌肉同神經系統完全修復。")

    return {
        "readiness_score": score,
        "badges": badges[:3],
        "headline": headline,
        "training_tips": training_tips,
        "recovery_tips": recovery_tips,
        "technique_tips": technique_tips,
    }


def build_dashboard_payload(
    intervals_raw: dict[str, Any],
    garmin_raw: dict[str, Any],
    anonymous: bool = False,
) -> dict[str, Any]:
    """Combine Intervals.icu and Garmin Personal API responses into a clean UI model."""
    tz_name = intervals_raw.get("timezone") or "Asia/Hong_Kong"
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz_name = "Asia/Hong_Kong"
        tz = ZoneInfo(tz_name)

    now_local = dt.datetime.now(tz)
    today_str = intervals_raw.get("today") or now_local.date().isoformat()
    yest_str = intervals_raw.get("yesterday") or (now_local.date() - dt.timedelta(days=1)).isoformat()

    garmin_ok = bool(garmin_raw.get("ok"))
    intervals_ok = bool(intervals_raw.get("ok"))

    ds_map = _extract_daily_summaries_map(garmin_raw.get("daily_summaries")) if garmin_ok else {}
    bb_map = _normalize_body_battery(garmin_raw.get("body_battery"), tz) if garmin_ok else {}
    sleep_today = _normalize_sleep(garmin_raw.get("sleep_today"), tz) if garmin_ok else None
    sleep_yest = _normalize_sleep(garmin_raw.get("sleep_yesterday"), tz) if garmin_ok else None
    hrv_today = _normalize_hrv(garmin_raw.get("hrv_today")) if garmin_ok else None
    hrv_yest = _normalize_hrv(garmin_raw.get("hrv_yesterday")) if garmin_ok else None

    # Normalize 3-day wellness timeline
    wellness_rows = []
    for w in sorted(intervals_raw.get("wellness") or [], key=lambda x: x.get("id") or ""):
        d_str = str(w.get("id") or "")
        if not d_str:
            continue
        ctl = round(float(w.get("ctl") or 0.0), 1)
        atl = round(float(w.get("atl") or 0.0), 1)
        tsb = round(ctl - atl, 1)
        acwr = round(atl / ctl, 2) if ctl > 0 else 0.0
        ds = ds_map.get(d_str) or {}
        bb = bb_map.get(d_str) or {}
        stress_val = (ds.get("stress") or {}).get("avgLevel")
        spo2_val = (ds.get("pulseOx") or {}).get("avgValue")
        spo2_min = (ds.get("pulseOx") or {}).get("minValue")
        steps_val = ((ds.get("movement") or {}).get("steps") or {}).get("value") or w.get("steps")
        floors_val = ((ds.get("movement") or {}).get("floorsAscended") or {}).get("value") or w.get("floorsClimbed")

        wellness_rows.append({
            "date": d_str,
            "short_date": d_str[5:].replace("-", "/"),
            "ctl": ctl,
            "atl": atl,
            "tsb": tsb,
            "acwr": acwr,
            "ramp_rate": round(float(w.get("rampRate") or 0.0), 2),
            "hrv": w.get("hrv"),
            "rhr": w.get("restingHR") or (ds.get("heartRate") or {}).get("restingValue"),
            "sleep_seconds": w.get("sleepSecs"),
            "sleep_hk": fmt_duration_hk(w.get("sleepSecs")),
            "sleep_score": w.get("sleepScore"),
            "steps": steps_val,
            "floors": floors_val,
            "vo2max": w.get("vo2max"),
            "stress": stress_val,
            "spo2_avg": spo2_val,
            "spo2_min": spo2_min,
            "bb_max": bb.get("max") or (ds.get("bodyBattery") or {}).get("maxValue"),
            "bb_latest": bb.get("latest") or (ds.get("bodyBattery") or {}).get("latestValue"),
            "bb_charged": bb.get("charged") or (ds.get("bodyBattery") or {}).get("chargedValue"),
            "bb_drained": bb.get("drained") or (ds.get("bodyBattery") or {}).get("drainedValue"),
        })

    # Fallback if Intervals wellness hasn't populated today's row yet, synthesize from Garmin
    if not wellness_rows and ds_map:
        for d_str, ds in sorted(ds_map.items()):
            wellness_rows.append({
                "date": d_str,
                "short_date": d_str[5:].replace("-", "/"),
                "ctl": 0.0,
                "atl": 0.0,
                "tsb": 0.0,
                "acwr": 0.0,
                "ramp_rate": 0.0,
                "hrv": (hrv_today or {}).get("last_night_avg") if d_str == today_str else (hrv_yest or {}).get("last_night_avg"),
                "rhr": (ds.get("heartRate") or {}).get("restingValue"),
                "sleep_seconds": None,
                "sleep_hk": "—",
                "sleep_score": None,
                "steps": ((ds.get("movement") or {}).get("steps") or {}).get("value"),
                "floors": ((ds.get("movement") or {}).get("floorsAscended") or {}).get("value"),
                "vo2max": None,
                "stress": (ds.get("stress") or {}).get("avgLevel"),
                "spo2_avg": (ds.get("pulseOx") or {}).get("avgValue"),
                "spo2_min": (ds.get("pulseOx") or {}).get("minValue"),
                "bb_max": (ds.get("bodyBattery") or {}).get("maxValue"),
                "bb_latest": (ds.get("bodyBattery") or {}).get("latestValue"),
                "bb_charged": (ds.get("bodyBattery") or {}).get("chargedValue"),
                "bb_drained": (ds.get("bodyBattery") or {}).get("drainedValue"),
            })

    latest_w = wellness_rows[-1] if wellness_rows else {}
    prev_w = wellness_rows[-2] if len(wellness_rows) >= 2 else None

    # VO2 Max & Fitness Age
    vo2_precise = None
    vo2_raw = garmin_raw.get("vo2_max") if garmin_ok else None
    if isinstance(vo2_raw, list) and vo2_raw:
        gen = (vo2_raw[-1] or {}).get("generic") or {}
        vo2_precise = gen.get("vo2MaxPreciseValue") or gen.get("vo2MaxValue")
    if not vo2_precise:
        for row in reversed(wellness_rows):
            if row.get("vo2max"):
                vo2_precise = row["vo2max"]
                break

    fit_age_raw = garmin_raw.get("fitness_age") if garmin_ok and isinstance(garmin_raw.get("fitness_age"), dict) else {}
    fitness_age = round(float(fit_age_raw["fitnessAge"]), 1) if fit_age_raw.get("fitnessAge") else None
    chrono_age = fit_age_raw.get("chronologicalAge") if not anonymous else None

    # Latest sync timestamp
    ds_today = ds_map.get(today_str) or {}
    last_sync_local = ((ds_today.get("wellnessChronology") or {}).get("endTimestampLocal") or "")[:16].replace("T", " ")

    # Activity normalization
    iv_acts = intervals_raw.get("activities") or []
    g_acts = garmin_raw.get("activities") if (garmin_ok and isinstance(garmin_raw.get("activities"), list)) else []
    primary_activity = _normalize_activity(iv_acts[0] if iv_acts else None, g_acts)
    if anonymous and primary_activity:
        primary_activity["name"] = "戶外有氧訓練"

    bb_today = bb_map.get(today_str)
    bb_yest = bb_map.get(yest_str)
    stress_today = latest_w.get("stress")
    rest_prop = round(float(((ds_today.get("stress") or {}).get("restProportion") or 0)) * 100)

    coaching = _generate_cantonese_coaching(
        latest_w=latest_w,
        prev_w=prev_w,
        hrv_today=hrv_today,
        sleep_today=sleep_today,
        bb_today=bb_today,
        stress_today=stress_today,
        activity=primary_activity,
    )

    profile = intervals_raw.get("profile") or {}
    athlete_name = "運動員（匿名分享）" if anonymous else (profile.get("name") or "Athlete")

    return {
        "meta": {
            "fetched_at_local": now_local.strftime("%Y-%m-%d %H:%M:%S"),
            "last_watch_sync": last_sync_local or now_local.strftime("%Y-%m-%d %H:%M"),
            "timezone": tz_name,
            "window": {"yesterday": yest_str, "today": today_str},
            "athlete_name": athlete_name,
            "device": (primary_activity or {}).get("device") or "Garmin Watch",
            "anonymous": anonymous,
            "read_only": True,
            "sources": {
                "intervals": {"ok": intervals_ok, "error": intervals_raw.get("error")},
                "garmin": {"ok": garmin_ok, "error": garmin_raw.get("error")},
            },
        },
        "coaching": coaching,
        "vitals": {
            "latest": latest_w,
            "previous": prev_w,
            "vo2_max": vo2_precise,
            "fitness_age": fitness_age,
            "chronological_age": chrono_age,
            "stress_today": stress_today,
            "stress_yesterday": (prev_w or {}).get("stress"),
            "stress_rest_pct": rest_prop or None,
            "rhr_7d_avg": (garmin_raw.get("heart_rate_today") or {}).get("lastSevenDaysAvgRestingHeartRate") if garmin_ok and isinstance(garmin_raw.get("heart_rate_today"), dict) else None,
            "spo2_sleep_avg": (sleep_today or {}).get("avg_spo2") or latest_w.get("spo2_avg"),
            "spo2_sleep_min": (sleep_today or {}).get("lowest_spo2") or latest_w.get("spo2_min"),
        },
        "timeline": wellness_rows,
        "hrv": {
            "today": hrv_today,
            "yesterday": hrv_yest,
        },
        "sleep": {
            "today": sleep_today,
            "yesterday": sleep_yest,
        },
        "body_battery": {
            "today": bb_today,
            "yesterday": bb_yest,
        },
        "activity": primary_activity,
    }
