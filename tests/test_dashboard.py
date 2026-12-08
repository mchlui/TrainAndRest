"""Unit tests verifying read-only guarantees, Cantonese analyzer normalization, and privacy redaction."""

from __future__ import annotations

import unittest

from app.analyzer import build_dashboard_payload, fmt_duration_hk, fmt_pace
from app.clients import GARMIN_TOKEN_PATH, _http_request


class DashboardUnitTests(unittest.TestCase):
    def test_formatting_helpers(self):
        self.assertEqual(fmt_pace(2.0429), "8:10")
        self.assertEqual(fmt_pace(None), "—")
        self.assertEqual(fmt_duration_hk(24524), "6小時48分")
        self.assertEqual(fmt_duration_hk(1800), "30分鐘")

    def test_strict_read_only_http_guard(self):
        with self.assertRaisesRegex(ValueError, "Disallowed HTTP method"):
            _http_request("PUT", "https://intervals.icu/api/v1/athlete/0/wellness", {})
        with self.assertRaisesRegex(ValueError, "Disallowed HTTP method"):
            _http_request("DELETE", "https://intervals.icu/api/v1/activity/i123", {})
        with self.assertRaisesRegex(ValueError, "strictly restricted"):
            _http_request("POST", "https://intervals.icu/api/v1/athlete/0/activities", {})
        self.assertTrue(GARMIN_TOKEN_PATH.endswith("/token"))

    def test_build_dashboard_payload_and_anonymous_redaction(self):
        intervals_mock = {
            "ok": True,
            "timezone": "Asia/Hong_Kong",
            "today": "2026-12-07",
            "yesterday": "2026-12-06",
            "profile": {"name": "mchlui"},
            "wellness": [
                {"id": "2026-12-06", "ctl": 40.2, "atl": 54.0, "rampRate": 2.9, "hrv": 55.0, "restingHR": 50, "sleepSecs": 24540, "sleepScore": 63.0, "steps": 13555, "floorsClimbed": 21},
                {"id": "2026-12-07", "ctl": 39.2, "atl": 46.8, "rampRate": 0.96, "hrv": 58.0, "restingHR": 52, "sleepSecs": 24524, "sleepScore": 81.0, "steps": 2154, "floorsClimbed": 2},
            ],
            "activities": [
                {
                    "id": "i218991024",
                    "name": "香港 跑步",
                    "type": "Run",
                    "start_date_local": "2026-12-06T18:28:45",
                    "device_name": "Garmin Forerunner 955",
                    "distance": 7765.22,
                    "moving_time": 3801,
                    "pace": 2.0429,
                    "average_heartrate": 133,
                    "max_heartrate": 147,
                    "icu_training_load": 51,
                    "total_elevation_gain": 289.0,
                    "icu_hr_zones": [137, 145, 153, 162, 166],
                    "icu_hr_zone_times": [2285, 1405, 105, 0, 0],
                    "icu_intervals": [
                        {"distance": 1000.0, "average_speed": 2.03, "gap": 2.2, "average_heartrate": 130, "max_heartrate": 138, "average_cadence": 80.0, "zone": 1}
                    ],
                }
            ],
        }
        garmin_mock = {
            "ok": True,
            "daily_summaries": {
                "data": [
                    {
                        "calendarDate": "2026-12-07",
                        "stress": {"avgLevel": 15, "restProportion": 0.63},
                        "pulseOx": {"avgValue": 94, "minValue": 85},
                        "bodyBattery": {"maxValue": 91, "latestValue": 66, "chargedValue": 62, "drainedValue": 4},
                    }
                ]
            },
            "hrv_today": {
                "hrvSummary": {
                    "calendarDate": "2026-12-07",
                    "lastNightAvg": 58,
                    "weeklyAvg": 57,
                    "lastNight5MinHigh": 81,
                    "status": "UNBALANCED",
                    "baseline": {"lowUpper": 56, "balancedLow": 60, "balancedUpper": 80},
                },
                "hrvReadings": [1, 2, 3],
            },
            "sleep_today": {
                "calendarDate": "2026-12-07",
                "sleepTimeSeconds": 24524,
                "deepSleepSeconds": 4980,
                "lightSleepSeconds": 16260,
                "remSleepSeconds": 3300,
                "awakeSleepSeconds": 60,
                "awakeCount": 0,
                "sleepScores": {"overall": {"value": 81, "qualifierKey": "GOOD"}},
                "nextSleepNeed": {"actual": 510, "baseline": 470},
            },
            "fitness_age": {"chronologicalAge": 43, "fitnessAge": 40.2},
            "activities": [
                {
                    "activityId": 1,
                    "startTimeLocal": "2026-12-06 18:28:45",
                    "elevationGain": 48.0,
                    "elevationLoss": 80.0,
                    "avgPower": 255.0,
                    "normPower": 267.0,
                    "aerobicTrainingEffect": 2.7,
                    "anaerobicTrainingEffect": 0.0,
                    "waterEstimated": 1068.0,
                }
            ],
        }

        normal = build_dashboard_payload(intervals_mock, garmin_mock, anonymous=False)
        self.assertEqual(normal["meta"]["athlete_name"], "mchlui")
        self.assertEqual(normal["vitals"]["chronological_age"], 43)
        self.assertEqual(normal["activity"]["elev_gain_m"], 48.0)
        self.assertEqual(normal["activity"]["name"], "香港 跑步")
        self.assertGreater(normal["coaching"]["readiness_score"], 50)

        anon = build_dashboard_payload(intervals_mock, garmin_mock, anonymous=True)
        self.assertEqual(anon["meta"]["athlete_name"], "運動員（匿名分享）")
        self.assertIsNone(anon["vitals"]["chronological_age"])
        self.assertEqual(anon["activity"]["name"], "戶外有氧訓練")

    def test_byok_needs_keys_when_server_unconfigured(self):
        import os
        from unittest.mock import patch
        from app.main import get_live_dashboard

        with patch.dict(os.environ, {"INTERVALS_ICU_API_KEY": "", "GARMIN_PERSONAL_API_KEY": "", "GARMIN_CONNECT_PERSONAL_KEY": ""}, clear=False):
            resp = get_live_dashboard(
                refresh=False,
                anon=False,
                token=None,
                x_access_token=None,
                x_intervals_api_key=None,
                x_garmin_api_key=None,
            )
            import json
            body = json.loads(resp.body.decode("utf-8"))
            self.assertTrue(body.get("needs_keys"))

    def test_aes256_gcm_encryption_and_webcrypto_compat(self):
        import json
        import shutil
        import subprocess
        from app.crypto_box import decrypt_payload, encrypt_payload

        sample = {
            "meta": {"athlete_name": "mchlui", "timezone": "Asia/Hong_Kong"},
            "coaching": {"headline": "昨晚深睡充足，Body Battery 充到 92！"},
            "vitals": {"latest": {"hrv": 61.5, "rhr": 49}},
        }
        envelope = encrypt_payload(sample, "MySecretPass#2026", iterations=10_000)
        self.assertTrue(envelope["encrypted"])
        self.assertEqual(envelope["alg"], "AES-256-GCM")

        # Ensure zero plaintext leaks in serialized JSON envelope
        serialized = json.dumps(envelope, ensure_ascii=False)
        self.assertNotIn("mchlui", serialized)
        self.assertNotIn("Body Battery", serialized)
        self.assertNotIn("61.5", serialized)

        # Round-trip in Python
        recovered = decrypt_payload(envelope, "MySecretPass#2026")
        self.assertEqual(recovered, sample)

        # Wrong password must fail authentication tag verification
        with self.assertRaises(Exception):
            decrypt_payload(envelope, "WrongPassword")

        # Cross-verify against W3C standard Web Crypto API (identical to browser crypto.subtle)
        if shutil.which("node"):
            node_script = """
            const env = JSON.parse(process.argv[1]);
            const pw = process.argv[2];
            (async () => {
              const b64 = (s) => Uint8Array.from(Buffer.from(s, "base64"));
              const baseKey = await globalThis.crypto.subtle.importKey(
                "raw", new TextEncoder().encode(pw), "PBKDF2", false, ["deriveKey"]
              );
              const aesKey = await globalThis.crypto.subtle.deriveKey(
                { name: "PBKDF2", salt: b64(env.salt), iterations: env.iter, hash: "SHA-256" },
                baseKey,
                { name: "AES-GCM", length: 256 },
                false,
                ["decrypt"]
              );
              const plain = await globalThis.crypto.subtle.decrypt(
                { name: "AES-GCM", iv: b64(env.iv) }, aesKey, b64(env.ct)
              );
              process.stdout.write(new TextDecoder("utf-8").decode(plain));
            })().catch((e) => { console.error(e); process.exit(1); });
            """
            proc = subprocess.run(
                ["node", "-e", node_script, serialized, "MySecretPass#2026"],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertEqual(json.loads(proc.stdout), sample)


if __name__ == "__main__":
    unittest.main()
