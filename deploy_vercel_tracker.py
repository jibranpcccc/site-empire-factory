#!/usr/bin/env python3
"""
Redeploys the 20 Vercel-hosted hubs once `vercel login` (or VERCEL_TOKEN) is active.
Copies files to a clean temp dir without `.git` so Vercel never skips builds due to
git commit author or `[skip ci]` commit messages.
"""
import argparse
import concurrent.futures
import json
import os
import re
import shutil
import subprocess
import tempfile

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


def deploy_one(vc, n):
    slug = n["slug"]
    sdir = find_site_dir(slug)
    if not sdir:
        return slug, False, "missing local directory", ""

    if not os.path.exists(os.path.join(sdir, ".vercel", "project.json")):
        lk = subprocess.run(
            [vc, "link", "--yes", "--project", slug],
            cwd=sdir,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            shell=(os.name == "nt"),
            timeout=45,
        )
        if lk.returncode != 0:
            subprocess.run(
                [vc, "link", "--yes", "--project", slug, "--scope", "team_W2qBCGbBuFkKv7WMmUGVmHSZ"],
                cwd=sdir,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                shell=(os.name == "nt"),
                timeout=45,
            )

    tmp_dir = tempfile.mkdtemp(prefix=f"vc_{slug}_")
    try:
        dest = os.path.join(tmp_dir, "site")
        shutil.copytree(sdir, dest, ignore=shutil.ignore_patterns(".git"))

        res = subprocess.run(
            [vc, "deploy", "--prod", "--yes"],
            cwd=dest,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            shell=(os.name == "nt"),
            timeout=120,
        )
        out = (res.stdout or "") + "\n" + (res.stderr or "")
        urls = re.findall(r"https://[^\s]+\.vercel\.app", out)
        prod_url = urls[-1] if urls else n.get("live_url", "")
        if res.returncode == 0:
            return slug, True, "", prod_url
        return slug, False, out.strip()[:300], prod_url
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser(description="Deploy Vercel hubs without .git metadata")
    parser.add_argument("--slug", help="Deploy only a single hub by slug")
    parser.add_argument("--workers", type=int, default=4, help="Parallel workers (default 4)")
    args = parser.parse_args()

    vc = shutil.which("vercel") or "vercel"
    with open(NICHES_FILE, "r", encoding="utf-8") as f:
        vercel_hubs = [n for n in json.load(f) if n.get("hosting_platform") == "vercel"]
    if args.slug:
        vercel_hubs = [n for n in vercel_hubs if n["slug"] == args.slug]

    print(f"Deploying {len(vercel_hubs)} Vercel hub(s) ({args.workers} workers)...", flush=True)

    ok = 0
    fails = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = [ex.submit(deploy_one, vc, n) for n in vercel_hubs]
        for fut in concurrent.futures.as_completed(futs):
            slug, success, err, prod_url = fut.result()
            if success:
                ok += 1
                print(f"  OK [{ok}/{len(vercel_hubs)}]: {slug} -> {prod_url}", flush=True)
            else:
                fails.append((slug, err))
                print(f"  FAIL: {slug} -> {err}", flush=True)

    print(f"Done: {ok}/{len(vercel_hubs)} Vercel hubs deployed ({len(fails)} failed).", flush=True)
    if fails:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
