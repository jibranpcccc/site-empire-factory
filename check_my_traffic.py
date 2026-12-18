#!/usr/bin/env python3
"""
One-Command Local Traffic CLI for the Self-Hosted Empire Tracker.
Fetches live traffic stats from https://empire-pulse-stats.netlify.app/api/stats
and generates site-empire-factory/OWN_TRAFFIC_REPORT.md.
"""
import datetime
import json
import os
import sys
import urllib.request

FACTORY_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(FACTORY_DIR, "tracker_config.json")
NICHES_FILE = os.path.join(FACTORY_DIR, "niches.json")
REPORT_MD = os.path.join(FACTORY_DIR, "OWN_TRAFFIC_REPORT.md")


def top_entry(mapping):
    if not mapping:
        return "-"
    entries = sorted(mapping.items(), key=lambda x: -x[1])
    for k, v in entries:
        if k != "direct":
            return f"{k} ({v})"
    k, v = entries[0]
    return f"{k} ({v})"


def fmt_map(mapping, limit=6):
    if not mapping:
        return "none"
    return ", ".join(f"{k}:{v}" for k, v in list(mapping.items())[:limit])


def main():
    if not os.path.exists(CONFIG_FILE):
        print("Error: tracker_config.json not found.")
        sys.exit(1)

    with open(CONFIG_FILE, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    tracker_url = cfg["tracker_url"].rstrip("/")
    stats_key = cfg["stats_key"]

    with open(NICHES_FILE, "r", encoding="utf-8") as f:
        niches = [n for n in json.load(f) if n.get("status") == "deployed"]

    req = urllib.request.Request(
        f"{tracker_url}/api/stats?key={stats_key}",
        headers={"User-Agent": "EmpireTrafficCLI/1.0"},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    totals = data.get("totals", {})
    today = data.get("today", datetime.date.today().isoformat())
    net_refs = data.get("network_referrers", {})
    net_countries = data.get("network_countries", {})
    by_slug = {s["slug"]: s for s in data.get("sites", []) if s.get("slug")}

    active_rows = []
    zero_count = 0
    for n in niches:
        slug = n["slug"]
        st = by_slug.get(slug)
        if st and (st.get("total_views", 0) > 0 or st.get("clicks", 0) > 0):
            bots = st.get("search_bot_views", 0) + st.get("ai_bot_views", 0) + st.get("other_bot_views", 0)
            active_rows.append({
                "slug": slug,
                "name": n.get("name", slug),
                "platform": n.get("hosting_platform", ""),
                "live_url": n.get("live_url", ""),
                "unique_visitors": st.get("unique_visitors", 0),
                "human_views": st.get("human_views", 0),
                "today_views": (st.get("days", {}).get(today, {}) or {}).get("views", 0),
                "clicks": st.get("clicks", 0),
                "ai_referrals": st.get("ai_referrals", 0),
                "bots": bots,
                "total_views": st.get("total_views", 0),
                "top_ref": top_entry(st.get("referrers")),
                "last_seen": st.get("last_seen", ""),
            })
        else:
            zero_count += 1

    active_rows.sort(key=lambda r: (-r["unique_visitors"], -r["human_views"], -r["total_views"], -r["clicks"], r["slug"]))

    print("\n============================================================================")
    print("  EMPIRE SELF-HOSTED TRAFFIC REPORT (ZERO GOOGLE ANALYTICS)")
    print("============================================================================")
    print(f"  Dashboard URL    : {cfg.get('dashboard_url')}")
    print(f"  Active Hubs      : {len(active_rows)} / {len(niches)}  ({zero_count} with 0 hits yet)")
    print(f"  Unique Visitors  : {totals.get('unique_visitors', 0)}  (Today: {totals.get('today_uniques', 0)})")
    print(f"  Human Views      : {totals.get('human_views', 0)}  (Today: {totals.get('today_humans', 0)})")
    print(f"  Total Views      : {totals.get('total_views', 0)}  (Today: {totals.get('today_views', 0)})")
    print(f"  Outbound Clicks  : {totals.get('clicks', 0)}  (Today: {totals.get('today_clicks', 0)})")
    print(f"  AI Referrals     : {totals.get('ai_referrals', 0)}")
    print(f"  Bot Crawls       : Search={totals.get('search_bot_views', 0)} | AI={totals.get('ai_bot_views', 0)} | Other={totals.get('other_bot_views', 0)}")
    print(f"  Top Referrers    : {fmt_map(net_refs)}")
    print(f"  Top Countries    : {fmt_map(net_countries)}")
    print("----------------------------------------------------------------------------")

    if active_rows:
        print(f"  {'HUB SLUG':<40} {'UNIQ':>5} {'HUMANS':>6} {'CLICKS':>6} {'AI':>4} {'BOTS':>5} {'TOP REF':<16}")
        for r in active_rows[:30]:
            print(f"  {r['slug'][:39]:<40} {r['unique_visitors']:>5} {r['human_views']:>6} {r['clicks']:>6} {r['ai_referrals']:>4} {r['bots']:>5} {r['top_ref'][:16]:<16}")
    else:
        print("  No visits recorded yet. Traffic will appear here automatically as visitors or bots hit your hubs.")
    print("============================================================================\n")

    lines = [
        "# Empire Self-Hosted Traffic Report",
        "",
        f"**Generated:** {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  ",
        f"**Tracker Endpoint:** `{tracker_url}`  ",
        f"**Active Hubs:** **{len(active_rows)} / {len(niches)}** (`{zero_count}` with 0 hits yet)  ",
        "",
        "## Network Totals",
        "",
        "| Metric | Value |",
        "|---|---:|",
        f"| Unique Visitors (Cookieless) | {totals.get('unique_visitors', 0)} |",
        f"| Today's Unique Visitors ({today}) | {totals.get('today_uniques', 0)} |",
        f"| Human Views | {totals.get('human_views', 0)} |",
        f"| Today's Human Views ({today}) | {totals.get('today_humans', 0)} |",
        f"| Outbound & Copy Clicks | {totals.get('clicks', 0)} |",
        f"| AI Referrals (ChatGPT/Gemini/Perplexity/Claude) | {totals.get('ai_referrals', 0)} |",
        f"| Search Bot Crawls | {totals.get('search_bot_views', 0)} |",
        f"| AI Bot Crawls | {totals.get('ai_bot_views', 0)} |",
        f"| Other Bot Crawls | {totals.get('other_bot_views', 0)} |",
        f"| Total Views (All) | {totals.get('total_views', 0)} |",
        "",
        f"**Top Network Referrers:** {fmt_map(net_refs, 10)}  ",
        f"**Top Network Countries:** {fmt_map(net_countries, 10)}  ",
        "",
        "## Hubs Getting Traffic",
        "",
    ]

    if active_rows:
        lines.extend([
            "| Hub | Platform | Uniques | Human Views | Today | Clicks | AI Refs | Bots | Top Referrer | Last Seen |",
            "|---|---|---:|---:|---:|---:|---:|---:|---|---|",
        ])
        for r in active_rows:
            lines.append(
                f"| [{r['name']}]({r['live_url']}) | {r['platform']} | {r['unique_visitors']} | {r['human_views']} | {r['today_views']} | {r['clicks']} | {r['ai_referrals']} | {r['bots']} | {r['top_ref']} | {r['last_seen']} |"
            )
    else:
        lines.append("_No traffic recorded yet._")

    with open(REPORT_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"Saved markdown report: {REPORT_MD}")


if __name__ == "__main__":
    main()
