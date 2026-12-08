#!/usr/bin/env python3
"""Generate a standalone shareable static build (dist/) by pulling live read-only API data.

Ideal for:
- GitHub Actions + GitHub Pages (`--out dist --anon`)
- Exporting a single self-contained `index.html` (`--single-file`) to send via WhatsApp / Email
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.analyzer import build_dashboard_payload  # noqa: E402
from app.clients import (  # noqa: E402
    fetch_garmin_bundle,
    fetch_intervals_bundle,
    load_dotenv_if_present,
    resolve_garmin_key,
    resolve_intervals_key,
)
from app.crypto_box import encrypt_payload  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Build static read-only Intervals.icu × Garmin dashboard.")
    parser.add_argument("--out", default=str(ROOT / "dist"), help="Output directory (default: ./dist)")
    parser.add_argument("--anon", action="store_true", help="Enable anonymous privacy mode by default")
    parser.add_argument("--single-file", action="store_true", help="Inline CSS, JS, and JSON into a single standalone index.html")
    parser.add_argument("--password", default="", help="Optional AES-256-GCM password (defaults to DASHBOARD_PASSWORD env var)")
    args = parser.parse_args()

    load_dotenv_if_present(str(ROOT / ".env"))
    password = (args.password or os.environ.get("DASHBOARD_PASSWORD", "")).strip()

    raw_default_anon = os.environ.get("DEFAULT_ANONYMOUS", "").strip().lower()
    if raw_default_anon:
        default_anon = raw_default_anon in ("1", "true", "yes")
    else:
        default_anon = False
    use_anon = args.anon or default_anon

    iv_key = resolve_intervals_key()
    gm_key = resolve_garmin_key()
    if not iv_key and not gm_key:
        print("ERROR: Neither INTERVALS_ICU_API_KEY nor GARMIN_PERSONAL_API_KEY is set.", file=sys.stderr)
        return 1

    iv_raw = fetch_intervals_bundle(iv_key)
    today_str = iv_raw.get("today") or dt.date.today().isoformat()
    yest_str = iv_raw.get("yesterday") or (dt.date.today() - dt.timedelta(days=1)).isoformat()
    gm_raw = fetch_garmin_bundle(gm_key, yesterday=yest_str, today=today_str)

    payload = build_dashboard_payload(iv_raw, gm_raw, anonymous=use_anon)
    output_obj = encrypt_payload(payload, password) if password else payload

    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    static_src = ROOT / "app" / "static"

    html = (static_src / "index.html").read_text(encoding="utf-8")
    css = (static_src / "styles.css").read_text(encoding="utf-8")
    js = (static_src / "app.js").read_text(encoding="utf-8")

    if args.single_file:
        embedded_json = json.dumps(output_obj, ensure_ascii=False).replace("</", "<\\/")
        html = html.replace(
            '<link rel="stylesheet" href="./static/styles.css" id="external-css-link" />',
            f"<style>\n{css}\n</style>",
        )
        html = html.replace(
            "window.__PRELOADED_DATA__ = window.__PRELOADED_DATA__ || null;",
            f"window.__PRELOADED_DATA__ = {embedded_json};",
        )
        html = html.replace(
            '<script src="./static/app.js" id="external-js-script"></script>',
            f"<script>\n{js}\n</script>",
        )
        (out_dir / "index.html").write_text(html, encoding="utf-8")
    else:
        static_dst = out_dir / "static"
        static_dst.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(static_src / "styles.css", static_dst / "styles.css")
        shutil.copyfile(static_src / "app.js", static_dst / "app.js")
        (out_dir / "index.html").write_text(html, encoding="utf-8")
        (out_dir / "data.json").write_text(
            json.dumps(output_obj, ensure_ascii=False, indent=2 if not password else None),
            encoding="utf-8",
        )

    print(
        f"Built static dashboard in {out_dir} "
        f"(encrypted={bool(password)}, anonymous={use_anon}, single_file={args.single_file})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
