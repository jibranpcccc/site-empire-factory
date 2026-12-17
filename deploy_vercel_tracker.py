#!/usr/bin/env python3
"""
Redeploys the 20 Vercel-hosted hubs once `vercel login` (or VERCEL_TOKEN) is active.
The tracker HTML is already committed to all 20 local directories & GitHub repos.
"""
import json
import os
import shutil
import subprocess

FACTORY_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(FACTORY_DIR)
NICHES_FILE = os.path.join(FACTORY_DIR, "niches.json")


def find_site_dir(slug):
    d_out = os.path.join(FACTORY_DIR, "output", slug)
    if os.path.isdir(d_out):
        return d_out
    d_root = os.path.join(BASE_DIR, slug)
    if os.path.isdir(d_root):
        return d_root
    return None


def main():
    vc = shutil.which("vercel") or "vercel"
    with open(NICHES_FILE, "r", encoding="utf-8") as f:
        vercel_hubs = [n for n in json.load(f) if n.get("hosting_platform") == "vercel"]
    print(f"Deploying {len(vercel_hubs)} Vercel hubs...")
    ok = 0
    for n in vercel_hubs:
        slug = n["slug"]
        sdir = find_site_dir(slug)
        if not sdir:
            print(f"  MISSING: {slug}")
            continue
        res = subprocess.run([vc, "deploy", "--prod", "--yes"], cwd=sdir, capture_output=True, text=True, shell=(os.name == "nt"), timeout=180)
        if res.returncode == 0:
            ok += 1
            print(f"  OK: {n['live_url']}")
        else:
            print(f"  FAIL: {slug} -> {(res.stderr or res.stdout).strip()[:200]}")
    print(f"Done: {ok}/{len(vercel_hubs)} Vercel hubs deployed.")


if __name__ == "__main__":
    main()
