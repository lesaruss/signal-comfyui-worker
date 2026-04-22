#!/usr/bin/env python3
"""
run_panels.py — Signal production agent driver for Shamanic Resin Chapter 01.

Reads a story_plan JSON (smoketest or full), loads each panel's hero + uniform
reference images as base64, substitutes placeholders in the ComfyUI workflow
template, POSTs /runsync to the RunPod Serverless endpoint, and saves each
returned panel PNG to ROSTER/Roster/Shamanic Resin/Panels/.

Endpoint id and API key come from environment. Never commit either.

Env vars:
  RUNPOD_ENDPOINT_ID     e.g. g2p3qyozw3fg4u
  RUNPOD_API_KEY         rpa_... (read+write, scoped to this endpoint)
  SHAMANIC_ROOT          path to "ROSTER/Roster/Shamanic Resin" (defaults to
                         ../../Roster/Shamanic Resin relative to this file)
  WORKFLOW_TEMPLATE      path to workflows/shamanic_resin.json (defaults to
                         ../workflows/shamanic_resin.json)

Usage:
  python run_panels.py --plan "Chapter 01 - story_plan-smoketest.json"
  python run_panels.py --plan "Chapter 01 - story_plan.json" --only p2_2,p6_1
  python run_panels.py --plan "..." --steps 30 --cfg 6.0 --dry-run
"""

import argparse
import base64
import json
import os
import random
import sys
import time
from pathlib import Path
from urllib import request as urlrequest
from urllib.error import HTTPError, URLError

# ---------- config ----------

ENDPOINT_ID = os.environ.get("RUNPOD_ENDPOINT_ID", "g2p3qyozw3fg4u")
API_KEY = os.environ.get("RUNPOD_API_KEY", "")
HERE = Path(__file__).resolve().parent
DEFAULT_ROOT = (HERE / ".." / ".." / ".." / "Roster" / "Shamanic Resin").resolve()
DEFAULT_WORKFLOW = (HERE / ".." / "workflows" / "shamanic_resin.json").resolve()

PANEL_SIZE_TO_WH = {
    # All 3:4. Multiples of 64, SDXL-safe.
    "QUARTER": (832, 1216),
    "HALF":    (832, 1216),
    "FULL":    (896, 1216),
    "SPLASH":  (960, 1280),
}

# ---------- helpers ----------

def die(msg: str, code: int = 1) -> None:
    print(f"[run_panels] FATAL: {msg}", file=sys.stderr)
    sys.exit(code)


def info(msg: str) -> None:
    print(f"[run_panels] {msg}", flush=True)


def b64_image(path: Path) -> str:
    with path.open("rb") as f:
        return base64.b64encode(f.read()).decode("ascii")


def load_workflow(template_path: Path) -> dict:
    # Strip the "_comment" key, keep everything else.
    raw = json.loads(template_path.read_text())
    return {k: v for k, v in raw.items() if k != "_comment"}


def fill_workflow(
    template: dict,
    prompt: str,
    negative: str,
    hero_name: str,
    uniform_name: str,
    hero_weight: float,
    uniform_weight: float,
    width: int,
    height: int,
    seed: int,
    steps: int,
    cfg: float,
) -> dict:
    """Deep-copy-free string substitution pass over the workflow template."""
    wf = json.loads(json.dumps(template))
    wf["5"]["inputs"]["image"] = hero_name
    wf["6"]["inputs"]["image"] = uniform_name
    wf["7"]["inputs"]["weight"] = float(hero_weight)
    wf["8"]["inputs"]["weight"] = float(uniform_weight)
    wf["9"]["inputs"]["text"] = prompt
    wf["10"]["inputs"]["text"] = negative
    wf["11"]["inputs"]["width"] = int(width)
    wf["11"]["inputs"]["height"] = int(height)
    wf["12"]["inputs"]["seed"] = int(seed)
    wf["12"]["inputs"]["steps"] = int(steps)
    wf["12"]["inputs"]["cfg"] = float(cfg)
    return wf


def pick_refs(panel: dict) -> tuple[Path, Path]:
    """Return (hero_ref_path, uniform_ref_path) relative to SHAMANIC_ROOT."""
    hero = None
    uniform = None
    for ref in panel.get("references", []):
        kind = ref.get("kind")
        if kind == "hero" and hero is None:
            hero = ref["image"]
        elif kind == "uniform" and uniform is None:
            uniform = ref["image"]
    if not hero or not uniform:
        raise ValueError(f"Panel {panel.get('id')} missing hero or uniform ref")
    return Path(hero), Path(uniform)


def ref_weights(panel: dict) -> tuple[float, float]:
    """
    Pull weights from refs' `role`/`primary` flags, else defaults.
    Primary hero -> 0.85 face lock. Primary uniform -> 0.70 outfit lock.
    Non-primary gets knocked down.
    """
    hero_w = 0.70
    uniform_w = 0.55
    for ref in panel.get("references", []):
        if ref.get("kind") == "hero":
            hero_w = 0.85 if ref.get("primary") else 0.70
        elif ref.get("kind") == "uniform":
            uniform_w = 0.70 if ref.get("primary") else 0.55
    return hero_w, uniform_w


def runsync(payload: dict, timeout: int = 600) -> dict:
    url = f"https://api.runpod.ai/v2/{ENDPOINT_ID}/runsync"
    body = json.dumps(payload).encode("utf-8")
    req = urlrequest.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {API_KEY}",
            "Content-Type": "application/json",
        },
    )
    with urlrequest.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def save_panel_png(out_dir: Path, panel_id: str, index: int, b64: str) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    dest = out_dir / f"{panel_id}__v{index:02d}.png"
    dest.write_bytes(base64.b64decode(b64))
    return dest


# ---------- main ----------

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True,
                    help="Filename of story_plan JSON, relative to SHAMANIC_ROOT.")
    ap.add_argument("--only", default="",
                    help="Comma-separated panel ids to run (empty = all).")
    ap.add_argument("--steps", type=int, default=30)
    ap.add_argument("--cfg", type=float, default=5.5)
    ap.add_argument("--seed", type=int, default=-1,
                    help="Fixed seed, or -1 for a per-panel random seed.")
    ap.add_argument("--dry-run", action="store_true",
                    help="Print payload summaries without calling the endpoint.")
    args = ap.parse_args()

    root = Path(os.environ.get("SHAMANIC_ROOT", str(DEFAULT_ROOT))).resolve()
    if not root.is_dir():
        die(f"SHAMANIC_ROOT not a directory: {root}")

    template_path = Path(os.environ.get("WORKFLOW_TEMPLATE", str(DEFAULT_WORKFLOW))).resolve()
    if not template_path.is_file():
        die(f"Workflow template not found: {template_path}")

    plan_path = (root / args.plan).resolve()
    if not plan_path.is_file():
        die(f"Story plan not found: {plan_path}")

    if not args.dry_run:
        if not API_KEY:
            die("RUNPOD_API_KEY not set in env.")

    template = load_workflow(template_path)
    plan = json.loads(plan_path.read_text())
    panels = plan.get("panels", [])
    if args.only:
        wanted = {p.strip() for p in args.only.split(",") if p.strip()}
        panels = [p for p in panels if p.get("id") in wanted]
        if not panels:
            die(f"--only filter matched zero panels: {wanted}")

    out_dir = root / "Panels"
    info(f"plan: {plan_path.name}")
    info(f"panels to run: {len(panels)}")
    info(f"output: {out_dir}")
    info(f"endpoint: {ENDPOINT_ID} ({'DRY-RUN' if args.dry_run else 'LIVE'})")
    info("-" * 60)

    for i, panel in enumerate(panels, start=1):
        pid = panel.get("id", f"panel_{i}")
        size = panel.get("panel_size", "QUARTER")
        w, h = PANEL_SIZE_TO_WH.get(size, PANEL_SIZE_TO_WH["QUARTER"])
        seed = args.seed if args.seed >= 0 else random.randint(1, 2**31 - 1)

        try:
            hero_rel, uniform_rel = pick_refs(panel)
        except ValueError as e:
            info(f"[{i}/{len(panels)}] SKIP {pid}: {e}")
            continue

        hero_abs = (root / hero_rel).resolve()
        uniform_abs = (root / uniform_rel).resolve()
        if not hero_abs.is_file():
            info(f"[{i}/{len(panels)}] SKIP {pid}: hero ref missing {hero_abs}")
            continue
        if not uniform_abs.is_file():
            info(f"[{i}/{len(panels)}] SKIP {pid}: uniform ref missing {uniform_abs}")
            continue

        hero_w, uniform_w = ref_weights(panel)

        wf = fill_workflow(
            template=template,
            prompt=panel.get("full_prompt") or panel.get("scene", ""),
            negative=panel.get("negative_prompt", ""),
            hero_name=hero_abs.name,
            uniform_name=uniform_abs.name,
            hero_weight=hero_w,
            uniform_weight=uniform_w,
            width=w,
            height=h,
            seed=seed,
            steps=args.steps,
            cfg=args.cfg,
        )

        payload = {
            "input": {
                "workflow": wf,
                "images": [
                    {"name": hero_abs.name, "image": b64_image(hero_abs)},
                    {"name": uniform_abs.name, "image": b64_image(uniform_abs)},
                ],
            }
        }

        info(f"[{i}/{len(panels)}] {pid}  size={size} {w}x{h}  hero_w={hero_w} uni_w={uniform_w}  seed={seed}")

        if args.dry_run:
            info(f"    refs: {hero_abs.name}, {uniform_abs.name}")
            info(f"    prompt head: {panel.get('full_prompt','')[:100]}...")
            continue

        t0 = time.time()
        try:
            result = runsync(payload, timeout=600)
        except HTTPError as e:
            info(f"    HTTP {e.code}: {e.read()[:300].decode(errors='replace')}")
            continue
        except URLError as e:
            info(f"    URL error: {e}")
            continue

        dur = time.time() - t0
        status = result.get("status")
        if status != "COMPLETED":
            info(f"    status={status}  id={result.get('id')}  err={str(result)[:300]}")
            continue

        images = (result.get("output") or {}).get("images") or []
        if not images:
            info(f"    status=COMPLETED but no images in output: {str(result)[:300]}")
            continue

        for j, img in enumerate(images):
            b64 = img.get("data") or img.get("image") or ""
            if not b64:
                info(f"    image {j} has no data")
                continue
            saved = save_panel_png(out_dir, pid, j, b64)
            info(f"    saved {saved.relative_to(root)}  ({dur:.1f}s)")

    return 0


if __name__ == "__main__":
    sys.exit(main())
