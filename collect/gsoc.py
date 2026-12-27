"""Collect GSoC organisation history from Google's public GSoC archive.

Writes data/gsoc_orgs.json: one record per organisation (merged across years)
with the years it took part, accepted projects per year, tags and links.
"""
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

BASE = "https://summerofcode.withgoogle.com/api"
FIRST_YEAR = 2016
ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "cache"
OUT = ROOT / "data" / "gsoc_orgs.json"


def fetch_json(url, cache_name=None, max_age_h=24):
    """GET a JSON URL, caching it on disk so reruns are fast and polite."""
    if cache_name:
        path = CACHE / cache_name
        if path.exists() and time.time() - path.stat().st_mtime < max_age_h * 3600:
            return json.loads(path.read_text())
    req = urllib.request.Request(url, headers={"User-Agent": "gsoc-org-radar"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read())
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 404):
            return None
        raise
    if cache_name:
        CACHE.mkdir(exist_ok=True)
        (CACHE / cache_name).write_text(json.dumps(data))
    return data


GITHUB_RE = re.compile(r"github\.com/([A-Za-z0-9-]+)(?:/([A-Za-z0-9._-]+))?", re.I)
IGNORED_OWNERS = {"search", "orgs", "topics", "features", "sponsors", "apps"}


def github_target(*urls):
    """Find the GitHub owner (and repo, if one is named) in any of the given URLs."""
    for url in urls:
        if not url:
            continue
        # Handle search links like github.com/search?q=...+org%3Amandiant
        m = re.search(r"org(?:%3A|:)([A-Za-z0-9-]+)", url)
        if "github.com/search" in url and m:
            return {"owner": m.group(1), "repo": None}
        m = GITHUB_RE.search(url)
        if m and m.group(1).lower() not in IGNORED_OWNERS:
            repo = m.group(2)
            if repo and repo.endswith(".git"):
                repo = repo[:-4]
            return {"owner": m.group(1), "repo": repo or None}
    return None


TAG_ALIASES = {"golang": "go", "nodejs": "node.js", "node": "node.js", "artificial intelligence": "ai",
               "ml": "machine learning", "vue": "vue.js", "vuejs": "vue.js", "reactjs": "react",
               "react.js": "react", "cpp": "c++", "js": "javascript", "postgres": "postgresql",
               "python3": "python", "python 3": "python", "k8s": "kubernetes"}


def clean_tags(tags):
    out = []
    for t in tags or []:
        t = TAG_ALIASES.get(t.strip().lower(), t.strip().lower())
        if t and t not in out:
            out.append(t)
    return out


def name_key(name):
    """Pre-2022 archive slugs are numeric ids, so orgs are matched across years by name."""
    n = re.sub(r"[^a-z0-9 ]", "", name.lower())
    n = re.sub(r"^the ", "", n)
    n = re.sub(r"\b(foundation|inc|project|organization|community)\b", "", n)
    return " ".join(n.split())


def main():
    this_year = time.gmtime().tm_year
    orgs = {}
    years_seen = []

    for year in range(FIRST_YEAR, this_year + 2):
        listing = fetch_json(f"{BASE}/archive/programs/{year}/organizations/", f"orgs_{year}.json")
        current = fetch_json(f"{BASE}/program/{year}/organizations/", f"current_{year}.json")
        if not listing and not current:
            continue
        years_seen.append(year)
        projects = fetch_json(f"{BASE}/archive/programs/{year}/projects/", f"projects_{year}.json") or []
        per_org = {}
        for p in projects:
            stats = per_org.setdefault(p["organization_slug"], {"total": 0, "passed": 0})
            stats["total"] += 1
            stats["passed"] += p.get("status") == "passed"

        detail = {o["slug"]: o for o in (current or [])}
        for o in (listing or current):
            slug = o["slug"]
            d = detail.get(slug, {})
            rec = orgs.setdefault(name_key(o["name"]), {"years": [], "projects": {}})
            rec["slug"] = slug
            rec["years"].append(year)
            if slug in per_org:
                rec["projects"][str(year)] = per_org[slug]
            # Newer years overwrite older info, so the record ends up current.
            rec.update({
                "name": o["name"],
                "tagline": o.get("tagline"),
                "logo_url": o.get("logo_url"),
                "website_url": o.get("website_url"),
                "categories": o.get("categories") or [],
                "tech_tags": clean_tags(o.get("tech_tags")),
                "topic_tags": clean_tags(o.get("topic_tags")),
                "ideas_url": d.get("ideas_link") or o.get("ideas_list_url") or o.get("ideas_link"),
                "guidance_url": d.get("contributor_guidance_url"),
                "source_code": d.get("source_code") or rec.get("source_code"),
            })
            links = [c.get("value") for c in o.get("contact_links") or []]
            links += [c.get("value") for c in (d.get("direct_comm_methods") or []) + (d.get("social_comm_methods") or [])]
            rec["github"] = github_target(rec.get("source_code"), o.get("website_url"), *links) or rec.get("github")
        print(f"{year}: {len(listing or current)} orgs, {len(projects)} projects", file=sys.stderr)

    latest = max(years_seen)
    for rec in orgs.values():
        rec["years"] = sorted(set(rec["years"]))
        rec["in_latest"] = latest in rec["years"]
        rec["total_projects"] = sum(p["total"] for p in rec["projects"].values())

    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps({"latest_year": latest, "years": years_seen,
                               "orgs": sorted(orgs.values(), key=lambda r: r["name"].lower())}, indent=1))
    with_gh = sum(1 for r in orgs.values() if r.get("github") and r["in_latest"])
    print(f"{len(orgs)} orgs total, {sum(r['in_latest'] for r in orgs.values())} in {latest}, "
          f"{with_gh} of those with a GitHub owner -> {OUT}", file=sys.stderr)


if __name__ == "__main__":
    main()
