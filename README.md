# GSoC Org Radar

Find Google Summer of Code organisations where newcomers actually get merged.

The official org list tells you what each org does. It doesn't tell you whether an outside contributor's pull request gets reviewed in two days or sits for two months, or whether there's a beginner issue left for you. This site answers that for every GSoC org on GitHub, refreshed daily.

Pick your language and how fast you want feedback, and the list re-ranks:

> I write **python** and want my PR merged in **a week**

## What it measures

For each org, from the GitHub owner it links to, over the last 90 days:

| Measure | Why it matters |
|---|---|
| Outside contributors in the last 100 merged PRs | People outside the core team are getting merged |
| Median time from opening to merge for outside PRs | How fast you'll get feedback |
| Open good-first-issues with nobody assigned | Somewhere to start today |
| Share of merged PRs from outsiders | The project isn't only its own maintainers |
| GSoC years in the last five | It reliably comes back |

These become a **newcomer score** out of 100 (a weighted average of percentile ranks). The weights are in [`collect/build.py`](collect/build.py). An outside contributor is anyone who isn't a public org member and didn't merge any PR in the sample (GitHub's own "contributor" label often includes maintainers with private membership). Bots are excluded. Orgs hosted outside GitHub are listed without a score.

GSoC history (years, accepted projects per year, tags, ideas lists) comes from Google's public GSoC archive, back to 2016.

## Run it locally

Needs Python 3.10+ and no extra packages.

```bash
python3 collect/gsoc.py      # GSoC history -> data/gsoc_orgs.json
python3 collect/github.py    # GitHub measures -> data/github_metrics.json (needs a token)
python3 collect/build.py     # merge + score -> site/data.json
python3 -m http.server 8765 --directory site
```

`collect/github.py` reads a token from `GITHUB_TOKEN`, or from your `gh` login. A run over ~150 orgs takes about 10 minutes.

## Deploy

`.github/workflows/refresh.yml` rebuilds the data daily and publishes `site/` to GitHub Pages. Turn on Pages with source "GitHub Actions" in the repo settings.

## Caveats

- A high score means newcomers are being merged, not that you'll be selected. Read the ideas list and talk to mentors.
- Until Google announces the 2027 orgs (around 18 February 2027), the list shows the 2026 orgs. The collector picks up the new year automatically. Meanwhile each org shows how likely it is to return, from GSoC history: about 4 in 5 orgs come back each year, a first-year org about half the time, and an org on a 6+ year streak about 90% of the time.
- Measures are per GitHub owner, so a big umbrella org (Apache, say) is measured across all its repos.

## License

MIT
