"""Generate 6 Multi-Style Horror Frames via Cloudflare FLUX.1-schnell (3-Account Auto-Failover + Transient 429 Retry + Safe Scenery)."""

from __future__ import annotations

import base64
import json
import os
import random
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

from src.utils import get_logger

logger = get_logger("horror_art")

DEFAULT_HORROR_STYLE = (
    "dark atmospheric graphic novel illustration, moody noir horror cinema still, "
    "deep shadows, subtle crimson and cold moonlight rim lighting, eerie fog, high contrast, "
    "vertical 9:16 composition, strictly no text, no letters, no watermark, no gore"
)

SAFE_DARK_FALLBACKS = [
    "long dimly lit empty apartment corridor at 2 AM with a flickering overhead fluorescent tube and deep shadows",
    "misty empty subway platform late at night with cold blue light and a distant glowing red signal lamp",
    "rain-streaked bedroom window overlooking a foggy midnight street illuminated by one lonely amber streetlamp",
    "quiet empty elevator interior with brushed steel walls, dim flickering ceiling light, and eerie reflections",
    "fog-covered empty parking garage at midnight with dramatic pillars and pale moonlight casting long shadows",
    "dark quiet doorway slightly ajar in a dimly lit hallway with faint crimson glow spilling from inside",
]


def _get_cf_accounts() -> list[tuple[str, str, str]]:
    accs: list[tuple[str, str, str]] = []
    for idx, suffix in enumerate(("", "_2", "_3"), start=1):
        aid = os.environ.get(f"CLOUDFLARE_ACCOUNT_ID{suffix}", "").strip()
        tok = os.environ.get(f"CLOUDFLARE_API_TOKEN{suffix}", "").strip()
        if aid and tok:
            accs.append((f"CF#{idx}", aid, tok))
    return accs


def _clean_prompt(raw: str) -> str:
    txt = re.sub(r"[\r\n\t\"`]+", " ", str(raw or "")).strip()
    txt = re.sub(r"\s{2,}", " ", txt)
    if len(txt) < 12:
        return random.choice(SAFE_DARK_FALLBACKS)
    return txt[:750]


def _call_flux(acc_id: str, tok: str, prompt: str, steps: int = 5) -> bytes:
    url = f"https://api.cloudflare.com/client/v4/accounts/{acc_id}/ai/run/@cf/black-forest-labs/flux-1-schnell"
    req = urllib.request.Request(
        url,
        data=json.dumps({"prompt": prompt[:1200], "steps": steps}).encode("utf-8"),
        headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json", "User-Agent": "horror-stories-bot/5.0"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        raw = resp.read()
        if "image/" in resp.headers.get("Content-Type", ""):
            return raw
        b64 = (json.loads(raw.decode("utf-8")).get("result") or {}).get("image")
        if not b64:
            raise RuntimeError("No image returned")
        return base64.b64decode(b64)


def generate_horror_frames(
    prompts: list[str],
    art_dir: Path,
    visual_style: dict[str, str] | None = None,
) -> list[str]:
    art_dir.mkdir(parents=True, exist_ok=True)
    accounts = _get_cf_accounts()
    if not accounts:
        raise RuntimeError("CLOUDFLARE_ACCOUNT_ID / CLOUDFLARE_API_TOKEN missing.")

    style_suffix = (visual_style or {}).get("prompt_suffix") or DEFAULT_HORROR_STYLE
    logger.info("Generating %d horror frames with style='%s' across %d CF account(s)", len(prompts), (visual_style or {}).get("id", "default"), len(accounts))

    paths: list[str] = []
    active = 0
    for idx, p in enumerate(prompts, start=1):
        full_p = f"{_clean_prompt(p)}, {style_suffix}"
        fname = f"scene_{idx}.jpg"
        dest = art_dir / fname
        img_bytes: bytes | None = None

        while active < len(accounts) and img_bytes is None:
            label, aid, tok = accounts[active]
            if idx > 1:
                time.sleep(1.5)

            switched = False
            for retry_try in range(2):
                try:
                    img_bytes = _call_flux(aid, tok, full_p, steps=5 if retry_try == 0 else 4)
                    logger.info("Horror Frame %d/%d ready via %s (%.1f KB)", idx, len(prompts), label, len(img_bytes) / 1024.0)
                    break
                except urllib.error.HTTPError as err:
                    body = err.read().decode("utf-8", errors="ignore")[:220].lower()
                    if err.code == 429:
                        is_daily = "10,000" in body or "daily free allocation" in body or "4006" in body or "3036" in body
                        if not is_daily and retry_try == 0:
                            logger.warning("[%s] Transient 429 on frame %d — waiting 8s before retry...", label, idx)
                            time.sleep(8.0)
                            continue
                        logger.warning("[%s] 429 on frame %d — switching to next Cloudflare backup account...", label, idx)
                        active += 1
                        switched = True
                        break
                    elif err.code in (400, 422):
                        safe_p = f"{SAFE_DARK_FALLBACKS[(idx - 1) % len(SAFE_DARK_FALLBACKS)]}, {style_suffix}"
                        logger.warning("[%s] HTTP %d on frame %d — retrying safe dark scenery...", label, err.code, idx)
                        time.sleep(1.5)
                        img_bytes = _call_flux(aid, tok, safe_p, steps=4)
                        logger.info("Horror Frame %d/%d ready via %s safe-retry (%.1f KB)", idx, len(prompts), label, len(img_bytes) / 1024.0)
                        break
                    else:
                        raise
            if not switched:
                break

        if not img_bytes:
            raise RuntimeError(f"Failed to generate horror frame {idx} across all {len(accounts)} Cloudflare account(s).")
        dest.write_bytes(img_bytes)
        paths.append(f"art/{fname}")
    return paths
