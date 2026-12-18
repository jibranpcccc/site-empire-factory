#!/usr/bin/env python3
"""
Bulk-injects the self-hosted Empire traffic tracker into all 250 hubs,
pushes all repos to GitHub (auto-deploying 160 GitHub Pages hubs),
and deploys all 70 Netlify hubs live via Netlify CLI with throttling & retries.
"""
import concurrent.futures
import datetime
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request

FACTORY_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(FACTORY_DIR)
NICHES_FILE = os.path.join(FACTORY_DIR, "niches.json")
REPORT_FILE = os.path.join(FACTORY_DIR, "tracker_rollout_report.json")
HTML_PAGES = ["index.html", "about.html", "submit.html", "contact.html", "privacy.html", "terms.html"]

NETLIFY_SEM = threading.Semaphore(2)

sys.path.insert(0, FACTORY_DIR)
from tracker_snippet import get_tracker_snippet, get_tracker_url, inject_tracker_into_html


def find_site_dir(slug):
    d_out = os.path.join(FACTORY_DIR, "output", slug)
    if os.path.isdir(d_out):
        return d_out
    d_root = os.path.join(BASE_DIR, slug)
    if os.path.isdir(d_root):
        return d_root
    return None


def fetch_netlify_site_map():
    net_cmd = shutil.which("netlify") or "netlify"
    last_err = ""
    for attempt in range(3):
        res = subprocess.run(
            [net_cmd, "api", "listSites"],
            capture_output=True,
            text=True,
            shell=(os.name == "nt"),
            timeout=30,
        )
        if res.returncode == 0:
            sites = json.loads(res.stdout)
            lookup = {}
            for s in sites:
                sid = s.get("id")
                if not sid:
                    continue
                name = str(s.get("name") or "").strip().lower()
                if name:
                    lookup[name] = sid
                for ukey in ("ssl_url", "url"):
                    u = s.get(ukey) or ""
                    netloc = urllib.parse.urlparse(u).netloc.lower()
                    if netloc:
                        lookup[netloc] = sid
                        lookup[netloc.split(".")[0]] = sid
            return lookup
        last_err = res.stderr or res.stdout
        time.sleep(3)
    raise RuntimeError(f"netlify api listSites failed: {last_err}")


def inject_pages(site_dir, slug, live_url):
    pages_updated = 0
    for fname in HTML_PAGES:
        fpath = os.path.join(site_dir, fname)
        if os.path.exists(fpath):
            with open(fpath, "r", encoding="utf-8", errors="ignore") as f:
                orig = f.read()
            updated = inject_tracker_into_html(orig, slug, live_url)
            if updated != orig:
                with open(fpath, "w", encoding="utf-8") as f:
                    f.write(updated)
            pages_updated += 1
    return pages_updated


def git_sync_repo(site_dir, slug, live_url):
    if not os.path.isdir(os.path.join(site_dir, ".git")):
        return False, "no .git directory"

    st = subprocess.run(["git", "status", "--porcelain"], cwd=site_dir, capture_output=True, text=True, timeout=20)
    if st.stdout.strip():
        subprocess.run(["git", "add", "-A"], cwd=site_dir, capture_output=True, text=True, timeout=20)
        cm = subprocess.run(
            ["git", "commit", "-m", "feat(analytics): add self-hosted empire traffic tracker [skip ci]"],
            cwd=site_dir,
            capture_output=True,
            text=True,
            timeout=25,
        )
        if cm.returncode != 0 and "nothing to commit" not in (cm.stdout + cm.stderr).lower():
            return False, f"git commit failed: {cm.stderr.strip() or cm.stdout.strip()}"

    ahead = subprocess.run(
        ["git", "rev-list", "--count", "origin/main..HEAD"],
        cwd=site_dir,
        capture_output=True,
        text=True,
        timeout=15,
    )
    if ahead.returncode == 0 and ahead.stdout.strip() == "0" and not st.stdout.strip():
        return True, ""

    last_err = ""
    recovered = False
    for delay in (3, 6, 12):
        ps = subprocess.run(["git", "push", "origin", "main"], cwd=site_dir, capture_output=True, text=True, timeout=45)
        if ps.returncode == 0:
            return True, ""
        err_txt = (ps.stderr or ps.stdout).strip()
        last_err = err_txt
        if not recovered and ("fetch first" in err_txt.lower() or "rejected" in err_txt.lower()):
            recovered = True
            build_py = os.path.join(site_dir, "build_site.py")
            saved_build = open(build_py, "r", encoding="utf-8").read() if os.path.exists(build_py) else None
            subprocess.run(["git", "fetch", "origin", "main"], cwd=site_dir, capture_output=True, text=True, timeout=30)
            subprocess.run(["git", "reset", "--hard", "origin/main"], cwd=site_dir, capture_output=True, text=True, timeout=30)
            if saved_build is not None and os.path.exists(build_py):
                remote_b = open(build_py, "r", encoding="utf-8").read()
                if "<!-- EMPIRE-OWN-TRACKER -->" not in remote_b and "</head>" in remote_b:
                    escaped = get_tracker_snippet(slug, live_url).replace("{", "{{").replace("}", "}}")
                    with open(build_py, "w", encoding="utf-8") as bf:
                        bf.write(remote_b.replace("</head>", f"{escaped}\n</head>", 1))
                subprocess.run([sys.executable, "build_site.py"], cwd=site_dir, capture_output=True, text=True, timeout=30)
            inject_pages(site_dir, slug, live_url)
            subprocess.run(["git", "add", "-A"], cwd=site_dir, capture_output=True, text=True, timeout=20)
            subprocess.run(
                ["git", "commit", "-m", "feat(analytics): add self-hosted empire traffic tracker [skip ci]"],
                cwd=site_dir,
                capture_output=True,
                text=True,
                timeout=25,
            )
            continue
        time.sleep(delay)

    return False, f"git push failed: {last_err}"


def live_has_copy_invite_tracker(live_url):
    if not live_url:
        return False
    try:
        req = urllib.request.Request(f"{live_url}?_cb={int(time.time())}", headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=8) as r:
            if r.status != 200:
                return False
            body = r.read().decode("utf-8", "ignore")
            return ("<!-- EMPIRE-OWN-TRACKER -->" in body) and (".btn-copy-invite" in body)
    except Exception:
        return False


def deploy_netlify_site(site_dir, site_id, live_url):
    if live_has_copy_invite_tracker(live_url):
        return True, ""

    net_cmd = shutil.which("netlify") or "netlify"
    cmd = [net_cmd, "deploy", "--site", site_id, "--prod", "--dir", "."]
    last_err = ""
    with NETLIFY_SEM:
        for delay in (3, 6, 12):
            try:
                res = subprocess.run(
                    cmd,
                    cwd=site_dir,
                    capture_output=True,
                    text=True,
                    shell=(os.name == "nt"),
                    timeout=120,
                )
                if res.returncode == 0 or "Deploy is live!" in res.stdout or "Production deploy is live" in res.stdout:
                    return True, ""
                last_err = (res.stderr or res.stdout).strip()[:300]
            except Exception as e:
                last_err = str(e)
            time.sleep(delay)
    return False, last_err


def process_hub(niche, netlify_map):
    slug = niche.get("slug", "")
    live_url = niche.get("live_url", "")
    platform = niche.get("hosting_platform", "")
    netloc = urllib.parse.urlparse(live_url).netloc.lower()

    site_dir = find_site_dir(slug)
    if not site_dir:
        return {"slug": slug, "platform": platform, "status": "error", "error": "site directory not found"}

    pages_updated = inject_pages(site_dir, slug, live_url)
    git_ok, git_err = git_sync_repo(site_dir, slug, live_url)

    deploy_state = "github_pages_live"
    deploy_err = ""
    if "netlify.app" in netloc or platform == "netlify":
        sub = netloc.split(".")[0] if netloc else slug
        site_id = netlify_map.get(netloc) or netlify_map.get(sub) or netlify_map.get(slug)
        if not site_id:
            deploy_state = "netlify_missing_site_id"
            deploy_err = f"no Netlify site_id for {netloc or slug}"
        else:
            ok, err = deploy_netlify_site(site_dir, site_id, live_url)
            if ok:
                deploy_state = "netlify_live"
            else:
                deploy_state = "netlify_failed"
                deploy_err = err
    elif "vercel.app" in netloc or platform == "vercel":
        deploy_state = "repo_updated_vercel_logged_out"

    return {
        "slug": slug,
        "live_url": live_url,
        "platform": platform,
        "pages_updated": pages_updated,
        "git_pushed": git_ok,
        "git_error": git_err,
        "deploy_state": deploy_state,
        "deploy_error": deploy_err,
        "status": "ok" if (pages_updated > 0 and git_ok and deploy_state not in ("netlify_failed", "netlify_missing_site_id")) else "partial",
    }


def main():
    tracker_url = get_tracker_url()
    if not tracker_url:
        raise RuntimeError("tracker_config.json missing or empty tracker_url")
    print(f"Using tracker endpoint: {tracker_url}", flush=True)

    with open(NICHES_FILE, "r", encoding="utf-8") as f:
        niches = [n for n in json.load(f) if n.get("status") == "deployed"]

    print("Fetching Netlify site map...", flush=True)
    netlify_map = fetch_netlify_site_map()
    print(f"Loaded {len(netlify_map)} Netlify lookup keys for {len(niches)} deployed hubs.", flush=True)

    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
        futs = {executor.submit(process_hub, n, netlify_map): n["slug"] for n in niches}
        done = 0
        for fut in concurrent.futures.as_completed(futs):
            done += 1
            slug = futs[fut]
            try:
                res = fut.result()
            except Exception as e:
                res = {"slug": slug, "status": "error", "error": str(e)}
            results.append(res)
            if done % 25 == 0 or res.get("status") != "ok":
                print(
                    f"[{done}/{len(niches)}] {slug} -> {res.get('deploy_state', res.get('status'))} "
                    f"git={res.get('git_pushed')} {res.get('git_error', '')} {res.get('deploy_error', '')}",
                    flush=True,
                )

    summary = {
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "tracker_url": tracker_url,
        "total_hubs": len(niches),
        "html_updated": sum(1 for r in results if r.get("pages_updated", 0) > 0),
        "git_pushed": sum(1 for r in results if r.get("git_pushed")),
        "github_pages_live": sum(1 for r in results if r.get("deploy_state") == "github_pages_live" and r.get("git_pushed")),
        "netlify_live": sum(1 for r in results if r.get("deploy_state") == "netlify_live"),
        "netlify_failed": sum(1 for r in results if r.get("deploy_state") in ("netlify_failed", "netlify_missing_site_id")),
        "vercel_pending": sum(1 for r in results if r.get("deploy_state") == "repo_updated_vercel_logged_out"),
        "errors": [
            r for r in results
            if r.get("status") == "error"
            or r.get("deploy_state") in ("netlify_failed", "netlify_missing_site_id")
            or not r.get("git_pushed")
        ],
        "results": sorted(results, key=lambda x: x.get("slug", "")),
    }

    with open(REPORT_FILE, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    print("\n=== ROLLOUT SUMMARY ===", flush=True)
    for k in ("total_hubs", "html_updated", "git_pushed", "github_pages_live", "netlify_live", "netlify_failed", "vercel_pending"):
        print(f"  {k}: {summary[k]}", flush=True)
    print(f"  errors_count: {len(summary['errors'])}", flush=True)
    print(f"Saved report: {REPORT_FILE}", flush=True)


if __name__ == "__main__":
    main()
