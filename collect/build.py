"""Merge GSoC history and GitHub metrics into site/data.json, with a newcomer score.

The score (0-100) is a weighted average of percentile ranks across all measured orgs:
  30% outside contributors merged recently   (more people like you get merged)
  25% median time to merge outside PRs      (faster feedback)
  20% unassigned good-first-issues           (somewhere to start)
  15% share of merged PRs from outsiders     (not only the core team)
  10% GSoC years in the last five            (reliably returns)
"""
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEIGHTS = {"outside_authors": .30, "median_merge_hours": .25, "gfi_unassigned": .20,
           "outside_share": .15, "recent_years": .10}
LOWER_IS_BETTER = {"median_merge_hours"}


def percentile_ranks(values, lower_better=False):
    """Map each non-None value to its percentile (0..1) among the others; ties share a rank."""
    present = sorted(v for v in values if v is not None)
    n = len(present)
    out = []
    for v in values:
        if v is None or n < 2:
            out.append(None)
            continue
        below = sum(1 for x in present if x < v)
        equal = sum(1 for x in present if x == v)
        p = (below + (equal - 1) / 2) / (n - 1)
        out.append(1 - p if lower_better else p)
    return out


MAX_STREAK = 6


def streak(years, upto):
    """Consecutive GSoC years ending at `upto`, capped at MAX_STREAK."""
    k = 0
    while upto - k in years and k < MAX_STREAK:
        k += 1
    return k


def return_rates(gsoc_orgs, all_years):
    """How often an org on an n-year streak came back the next year, from GSoC history.

    Only years with MAX_STREAK years of archive before them count, so a long
    streak is never cut short by the archive's first year.
    """
    first = min(all_years)
    counts = {}
    for y in all_years[:-1]:
        if y - MAX_STREAK < first - 1:
            continue
        for o in gsoc_orgs:
            yrs = set(o["years"])
            if y in yrs:
                c = counts.setdefault(streak(yrs, y), [0, 0])
                c[0] += 1
                c[1] += (y + 1) in yrs
    return {k: round(back / n, 2) for k, (n, back) in sorted(counts.items())}


def main():
    gsoc = json.loads((ROOT / "data" / "gsoc_orgs.json").read_text())
    gh_path = ROOT / "data" / "github_metrics.json"
    gh = json.loads(gh_path.read_text()) if gh_path.exists() else {"orgs": {}}
    latest = gsoc["latest_year"]
    last5 = set(range(latest - 4, latest + 1))
    rates = return_rates(gsoc["orgs"], gsoc["years"])
    now = datetime.now(timezone.utc)
    upcoming = now.year + 1 if now.month >= 9 else now.year  # the GSoC people are preparing for

    orgs = []
    for o in gsoc["orgs"]:
        if not o["in_latest"]:
            continue
        m = dict(gh["orgs"].get(o["slug"], {}))
        outside_prs = (m.get("outside_share") or 0) * (m.get("sample_size") or 0)
        if m.get("median_merge_hours") is not None and outside_prs < 3:
            m["median_merge_hours"] = None  # too few outside PRs for a typical merge time
        recent = {y: o["projects"].get(str(y), {}).get("total", 0) for y in sorted(last5)}
        orgs.append({
            "slug": o["slug"], "name": o["name"], "tagline": o["tagline"], "logo": o["logo_url"],
            "website": o["website_url"], "ideas": o["ideas_url"], "guidance": o.get("guidance_url"),
            "categories": o["categories"], "tech": o["tech_tags"], "topics": o["topic_tags"],
            "years": o["years"], "recent_years": len(last5 & set(o["years"])),
            "projects_by_year": recent, "total_projects": o["total_projects"],
            "streak": streak(set(o["years"]), latest),
            "return_rate": rates.get(streak(set(o["years"]), latest)),
            "github": o.get("github"), "gh": {k: v for k, v in m.items() if k != "rate_remaining"},
        })

    columns = {}
    for key in WEIGHTS:
        vals = [o["recent_years"] if key == "recent_years" else o["gh"].get(key) for o in orgs]
        columns[key] = percentile_ranks(vals, key in LOWER_IS_BETTER)
    for i, o in enumerate(orgs):
        parts = {k: columns[k][i] for k in WEIGHTS}
        if all(parts[k] is None for k in WEIGHTS if k != "recent_years"):
            o["score"], o["score_parts"] = None, None  # no GitHub data, so no fair score
            continue
        total_w = sum(WEIGHTS[k] for k, v in parts.items() if v is not None)
        o["score"] = round(100 * sum(WEIGHTS[k] * v for k, v in parts.items() if v is not None) / total_w)
        o["score_parts"] = {k: (round(100 * v) if v is not None else None) for k, v in parts.items()}

    prev = [o for o in gsoc["orgs"] if latest - 1 in o["years"]]
    overall = round(sum(latest in o["years"] for o in prev) / len(prev), 2) if prev else None
    out = {"program_year": latest, "upcoming_year": upcoming, "announced": latest >= upcoming,
           "return_rates": rates, "overall_return_rate": overall, "measured_at": gh.get("measured_at"),
           "window_days": gh.get("window_days", 90), "weights": WEIGHTS, "orgs": orgs}
    (ROOT / "site").mkdir(exist_ok=True)
    (ROOT / "site" / "data.json").write_text(json.dumps(out, separators=(",", ":")))
    scored = sum(o["score"] is not None for o in orgs)
    print(f"{len(orgs)} orgs, {scored} scored -> site/data.json")


if __name__ == "__main__":
    main()
