# Daily repository metrics

Run from this directory with Python 3.9+, curl and GitHub CLI authenticated for
`paarths-collab/hstack`. The optional TRAFFIC_TOKEN applies only to traffic endpoints.
The default Actions token lacks the required administration read permission.

```sh
python3 -B test_daily.py
python3 -B daily.py hstack "$HOME/.local/share/repository-metrics/hstack"
```

Schedule the second command once per day on an operator machine. Reuse the same
private output directory. The collector only reads APIs. It never checks out
the project, executes repository contents, pushes reports or records visitor IDs.
Keep a backup of history.json outside the checkout.

## Reading the reports

- daily.csv has one row per UTC date. Blanks mean missing or inapplicable data.
  GitHub can delay traffic. The collector refreshes overlapping dates by key,
  omits the current incomplete UTC day for traffic and leaves gaps unfilled.
- history.json retains asset counters by ID, API windows, failed checks and
  delayed feeds. Each window has its own GitHub unique count. Daily uniques
  count a returning cloner again on a different date. Never sum them as people.
- GitHub file totals cover eligible assets on published releases. The daily
  change is between collection times, not a UTC event log. Missing baselines,
  removed files and decreasing counters leave the change blank. An empty
  release inventory says nothing about source ZIPs, plugins or hosted usage.
- GitHub provides no bot flag on clones or release downloads. Actions runs
  started per UTC day are context only. A run can perform zero or many clones.
  We do not subtract runs from clones or label any counter as human users.
- Optional columns apply only where a verified feed exists. PyPI raw counts
  and the conservative pip/uv subset with CI explicitly false come from
  ClickPy. Flagged CI and known mirror/proxy categories can overlap. Browser,
  unknown and scripted clients are excluded from that subset. Automation can
  still use pip or uv. Skills CLI installs are separate from Git traffic.
  The Homebrew count is a rolling 365-day indicator and can overlap releases.

A feed failure leaves prior data intact, records the failed feed and exits
nonzero after saving the other results. A delayed feed is reported separately.
