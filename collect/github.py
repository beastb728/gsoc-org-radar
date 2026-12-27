"""Measure how newcomer-friendly each GSoC org's GitHub is, over the last 90 days.

Reads data/gsoc_orgs.json, writes data/github_metrics.json.
Needs a GitHub token in GITHUB_TOKEN (falls back to `gh auth token`).
"""
import json
import os
import statistics
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "gsoc_orgs.json"
OUT = ROOT / "data" / "github_metrics.json"
WINDOW_DAYS = 90
OUTSIDE = {"CONTRIBUTOR", "FIRST_TIME_CONTRIBUTOR", "FIRST_TIMER", "NONE"}
GFI_LABELS = '"good first issue","good-first-issue","good first issues","beginner","easy","first-timers-only"'


def token():
    tok = os.environ.get("GITHUB_TOKEN")
    if not tok:
        run = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True)
        tok = run.stdout.strip() if run.returncode == 0 else ""
    if not tok:  # older gh versions have no `auth token`; read its config instead
        hosts = Path.home() / ".config" / "gh" / "hosts.yml"
        if hosts.exists():
            for line in hosts.read_text().splitlines():
                if line.strip().startswith("oauth_token:"):
                    tok = line.split(":", 1)[1].strip()
                    break
    if not tok:
        sys.exit("Set GITHUB_TOKEN or log in with `gh auth login`.")
    return tok


def graphql(tok, query, variables, retries=6):
    body = json.dumps({"query": query, "variables": variables}).encode()
    for attempt in range(retries):
        req = urllib.request.Request("https://api.github.com/graphql", data=body, headers={
            "Authorization": f"bearer {tok}", "User-Agent": "gsoc-org-radar"})
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read())
        except urllib.error.HTTPError as e:
            if e.code in (502, 503, 403, 429) and attempt < retries - 1:
                wait = int(e.headers.get("Retry-After") or 20 * (attempt + 1))
                print(f"  GitHub said {e.code}, waiting {wait}s", file=sys.stderr, flush=True)
                time.sleep(wait)
                continue
            raise
        except (urllib.error.URLError, TimeoutError):
            if attempt < retries - 1:
                time.sleep(10)
                continue
            raise
        if data.get("errors") and not data.get("data"):
            if attempt < retries - 1:
                time.sleep(10 * (attempt + 1))
                continue
        return data
    return data


OWNER_Q = "query($login:String!){ repositoryOwner(login:$login){ __typename login } }"

METRICS_Q = """
query($gfi:String!, $gfiFree:String!, $merged:String!, $opened:String!) {
  gfi: search(type:ISSUE, query:$gfi, first:0) { issueCount }
  gfiFree: search(type:ISSUE, query:$gfiFree, first:0) { issueCount }
  opened: search(type:ISSUE, query:$opened, first:0) { issueCount }
  merged: search(type:ISSUE, query:$merged, first:100) {
    issueCount
    nodes { ... on PullRequest {
      authorAssociation createdAt mergedAt
      author { __typename login }
      mergedBy { login }
    } }
  }
  rateLimit { remaining resetAt }
}"""


MEMBERS_Q = """
query($login:String!){ organization(login:$login){ membersWithRole(first:100){ nodes { login } } } }"""


def insiders_for(tok, scope, prs):
    """Logins that belong to the core team: public org members, the owning user,
    and anyone who merged a PR in the sample (only maintainers can merge).

    GitHub's authorAssociation alone labels many maintainers CONTRIBUTOR
    (private org membership), which made some orgs look faster than they are.
    """
    kind, login = scope.split(":", 1)
    people = {login.lower()}
    if kind == "org":
        data = graphql(tok, MEMBERS_Q, {"login": login})
        org = (data.get("data") or {}).get("organization") or {}
        people |= {n["login"].lower() for n in (org.get("membersWithRole") or {}).get("nodes", [])}
    people |= {pr["mergedBy"]["login"].lower() for pr in prs if pr.get("mergedBy")}
    return people


def scope_for(tok, gh):
    """Search qualifier for the org: a named repo is narrower than the whole owner."""
    data = graphql(tok, OWNER_Q, {"login": gh["owner"]})
    owner = (data.get("data") or {}).get("repositoryOwner")
    if not owner:
        return None
    kind = "org" if owner["__typename"] == "Organization" else "user"
    return f"{kind}:{owner['login']}"


def measure(tok, scope):
    since = (datetime.now(timezone.utc) - timedelta(days=WINDOW_DAYS)).date().isoformat()
    v = {
        "gfi": f"{scope} is:issue is:open archived:false label:{GFI_LABELS}",
        "gfiFree": f"{scope} is:issue is:open archived:false no:assignee label:{GFI_LABELS}",
        "merged": f"{scope} is:pr is:merged merged:>={since} sort:updated-desc",
        "opened": f"{scope} is:pr created:>={since}",
    }
    data = graphql(tok, METRICS_Q, v)
    d = data.get("data")
    if not d:
        return {"error": str(data.get("errors"))[:200]}

    prs = [pr for pr in d["merged"]["nodes"] if pr]
    insiders = insiders_for(tok, scope, prs)
    humans, outside_hours, outside_authors = 0, [], set()
    for pr in prs:
        author = pr.get("author") or {}
        if author.get("__typename") == "Bot" or author.get("login", "").endswith("[bot]"):
            continue
        humans += 1
        if pr["authorAssociation"] in OUTSIDE and author.get("login", "").lower() not in insiders:
            outside_authors.add(author.get("login"))
            created = datetime.fromisoformat(pr["createdAt"].replace("Z", "+00:00"))
            merged = datetime.fromisoformat(pr["mergedAt"].replace("Z", "+00:00"))
            outside_hours.append((merged - created).total_seconds() / 3600)

    return {
        "scope": scope,
        "gfi_open": d["gfi"]["issueCount"],
        "gfi_unassigned": d["gfiFree"]["issueCount"],
        "prs_opened_90d": d["opened"]["issueCount"],
        "prs_merged_90d": d["merged"]["issueCount"],
        "sample_size": humans,
        "outside_share": round(len(outside_hours) / humans, 3) if humans else None,
        "outside_authors": len(outside_authors),
        "median_merge_hours": round(statistics.median(outside_hours), 1) if outside_hours else None,
        "rate_remaining": d["rateLimit"]["remaining"],
    }


def main():
    tok = token()
    src = json.loads(SRC.read_text())
    targets = [o for o in src["orgs"] if o["in_latest"] and o.get("github")]
    old = json.loads(OUT.read_text()) if OUT.exists() else {}
    partial = OUT.with_suffix(".partial.json")
    results = json.loads(partial.read_text()) if partial.exists() else {}
    for i, org in enumerate(targets, 1):
        if org["slug"] in results and "error" not in results[org["slug"]]:
            continue  # resume an interrupted run
        scope = scope_for(tok, org["github"])
        if not scope:
            results[org["slug"]] = {"error": f"GitHub owner {org['github']['owner']} not found"}
        else:
            try:
                results[org["slug"]] = measure(tok, scope)
            except Exception as e:  # keep going; reuse last good data for this org
                results[org["slug"]] = old.get("orgs", {}).get(org["slug"]) or {"error": str(e)[:200]}
        r = results[org["slug"]]
        print(f"[{i}/{len(targets)}] {org['name']}: {r.get('error') or (r['gfi_unassigned'], r['outside_authors'], r['median_merge_hours'])}",
              file=sys.stderr, flush=True)
        partial.write_text(json.dumps(results))
        time.sleep(7)  # 4 searches per org; GitHub allows about 30 searches a minute

    OUT.write_text(json.dumps({"measured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                               "window_days": WINDOW_DAYS, "orgs": results}, indent=1))
    partial.unlink(missing_ok=True)
    print(f"wrote {OUT}", file=sys.stderr)


if __name__ == "__main__":
    main()
