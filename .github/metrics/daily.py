"""Collect aggregate counts. Never infer identities from IPs or subtract CI jobs from people."""
import csv
import datetime as dt
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

OWNER = 'paarths-collab'
NAMES = ('hstack',)
TODAY = dt.datetime.now(dt.timezone.utc).date()
DAY = TODAY.isoformat()
YESTERDAY = (TODAY - dt.timedelta(days=1)).isoformat()


def run(*args, traffic=False):
    env = os.environ.copy()
    if traffic and env.get('TRAFFIC_TOKEN'):
        env['GH_TOKEN'] = env['TRAFFIC_TOKEN']
    for attempt in range(3):
        p = subprocess.run(args, capture_output=True, env=env, timeout=100)
        if not p.returncode:
            return p.stdout.decode()
        if attempt < 2:
            time.sleep(2 ** attempt)
    raise RuntimeError(p.stderr.decode()[:180])


def api(repo, endpoint, pages=False):
    flags = ['--paginate', '--slurp'] if pages else []
    result = json.loads(run('gh', 'api', f'repos/{OWNER}/{repo}/{endpoint}', *flags,
                            traffic=endpoint.startswith('traffic/')))
    return [obj for page in result for obj in page] if pages else result


def public(url, *args):
    return run('curl', '-fsSL', '--max-time', '45', url, *args)


def number(value):
    if type(value) is not int or value < 0:
        raise ValueError('Expected nonnegative integer')
    return value


def merge_traffic(state, repo, kind):
    data = api(repo, 'traffic/' + kind)
    days = {}
    for x in data[kind]:
        date = dt.date.fromisoformat(x['timestamp'][:10])
        if date >= TODAY:
            continue
        count, unique = number(x['count']), number(x['uniques'])
        if unique > count:
            raise ValueError('More uniques than events')
        days[date.isoformat()] = [count, unique]
    if not days:
        raise ValueError('No complete UTC dates returned')
    state.setdefault(kind, {}).update(days)
    state.setdefault('windows', {}).setdefault(DAY, {})[kind] = {
        'from': min(x['timestamp'][:10] for x in data[kind]),
        'to': max(x['timestamp'][:10] for x in data[kind]),
        'total': number(data['count']), 'unique': number(data['uniques'])}


def included(repo, filename):
    f = filename.lower()
    if repo == 'handoff':
        return f.endswith(('.zip', '.dmg'))
    if repo == 'killport':
        return f.endswith(('.zip', '.tar.gz'))
    return not re.search(r'checksums?|sha(256|512)sums?|\.(asc|sig|sha256|sha512|sbom|pem|intoto\.jsonl)$', f)


def asset_counts(repo, releases):
    counts = {}
    for r in releases:
        if r['draft']:
            continue
        for a in r['assets']:
            if included(repo, a['name']):
                counts[str(a['id'])] = number(a['download_count'])
    return counts


def delta(previous, current):
    if previous is None:
        return None
    # Counter decreases or removed files make the interval incomplete.
    if any(k not in current or current[k] < v for k, v in previous.items()):
        return None
    return sum(current.values()) - sum(previous.values())


def release_snapshot(state, repo):
    releases = api(repo, 'releases?per_page=100', True)
    for r in releases:
        if not r['draft'] and len(r['assets']) >= 30:
            r['assets'] = api(repo, f"releases/{int(r['id'])}/assets?per_page=100", True)
    counts = asset_counts(repo, releases)
    state.setdefault('assets', {})[DAY] = counts


def actions(state, repo):
    # No per-clone attribution. Report workflow runs as context, never as a correction.
    runs = state.setdefault('actions', {})
    for age in range(1, 15):
        day = (TODAY - dt.timedelta(days=age)).isoformat()
        if day in runs and age > 2:
            continue
        data = api(repo, f'actions/runs?created={day}&per_page=1')
        runs[day] = number(data['total_count'])


def pypi(state):
    sql = """SELECT date, count() AS raw,
        countIf(installer IN ('pip','uv') AND ci='false') AS non_ci_pip_uv,
        countIf(ci='true') AS ci_flagged,
        countIf(installer IN ('bandersnatch','devpi','Nexus')) AS mirrors_proxies
        FROM pypi.pypi WHERE project='github-pr-context-mcp'
        AND date < today() GROUP BY date ORDER BY date FORMAT JSON"""
    result = json.loads(public('https://sql-clickhouse.clickhouse.com/', '-G',
                               '--data-urlencode', 'user=demo', '--data-urlencode', 'query=' + sql))
    rows = {dt.date.fromisoformat(r['date']).isoformat():
            {k: number(int(v)) for k, v in r.items() if k != 'date'} for r in result['data']}
    if not rows:
        raise ValueError('PyPI response empty')
    state.setdefault('pypi', {}).update(rows)


def skills(state):
    html = public('https://skills.sh/paarths-collab/hstack')
    text = re.sub('<[^>]+>', ' ', re.sub('<script.*?</script>', '', html, flags=re.S))
    m = re.search(r'\b([\d,]+)\s+total installs\b', text, re.I)
    if not m:
        raise ValueError('Skills count unavailable')
    state.setdefault('skills_sh', {})[DAY] = int(m[1].replace(',', ''))


def brew(state):
    data = json.loads(public('https://formulae.brew.sh/api/analytics/install/365d.json'))
    match = next((r for r in data['items'] if r['formula'] == OWNER + '/tap/killport'), None)
    if not match:
        raise ValueError('Tap absent from analytics')
    state.setdefault('brew_365d', {})[DAY] = int(match['count'].replace(',', ''))


def write_reports(folder, state):
    columns = ['utc_date', 'clones', 'unique_cloners', 'views', 'unique_visitors',
               'github_files_cumulative', 'github_files_since_prior_day',
               'actions_runs', 'pypi_raw', 'pypi_non_ci_pip_uv', 'pypi_ci_flagged',
               'pypi_mirrors_proxies', 'skills_sh_cumulative', 'brew_365d', 'skills_sh_since_prior_day']
    days = sorted({d for key in ('clones','views','assets','actions','pypi','skills_sh','brew_365d')
                   for d in state.get(key, {})})
    assets = state.get('assets', {})
    with (folder / 'daily.csv.tmp').open('w', newline='') as file:
        writer = csv.writer(file)
        writer.writerow(columns)
        for day in days:
            previous = (dt.date.fromisoformat(day) - dt.timedelta(days=1)).isoformat()
            files = assets.get(day)
            py = state.get('pypi', {}).get(day, {})
            skills_totals = state.get('skills_sh', {})
            new_skills = None
            if day in skills_totals and previous in skills_totals and skills_totals[day] >= skills_totals[previous]:
                new_skills = skills_totals[day] - skills_totals[previous]
            writer.writerow([day, *state.get('clones', {}).get(day, [None,None]),
                             *state.get('views', {}).get(day, [None,None]),
                             sum(files.values()) if files is not None else None,
                             delta(assets.get(previous), files) if files is not None else None,
                             state.get('actions', {}).get(day),
                             *[py.get(k) for k in ['raw','non_ci_pip_uv','ci_flagged','mirrors_proxies']],
                             state.get('skills_sh', {}).get(day), state.get('brew_365d', {}).get(day), new_skills])
    (folder / 'daily.csv.tmp').replace(folder / 'daily.csv')
    (folder / 'history.json.tmp').write_text(json.dumps(state, sort_keys=True, indent=2)+'\n')
    (folder / 'history.json.tmp').replace(folder / 'history.json')


def collect(repo, folder):
    if repo not in NAMES:
        raise ValueError('Unexpected repository')
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / 'history.json'
    state = json.loads(path.read_text()) if path.exists() else {'repo':repo}
    if state['repo'] != repo:
        raise ValueError('Repository mismatch')
    tasks = {'clones': lambda: merge_traffic(state, repo, 'clones'),
             'views': lambda: merge_traffic(state, repo, 'views'),
             'releases': lambda: release_snapshot(state, repo),
             'actions': lambda: actions(state, repo)}
    extra = {'pitfall':pypi,'killport':brew,'hstack':skills}.get(repo)
    if extra:
        tasks[extra.__name__] = lambda: extra(state)
    failed = []
    for name, task in tasks.items():
        try:
            task()
        except Exception as exc:
            print(repo, name, type(exc).__name__, str(exc)[:180], file=sys.stderr)
            failed.append(name)
    latest = {key: max(state.get(key, {}), default=None) for key in ('clones','views','pypi') if key in tasks}
    delayed = [key for key, date in latest.items() if not date or date < YESTERDAY]
    if delayed:
        print(repo, 'delayed feeds', delayed, latest, file=sys.stderr)
    state.setdefault('checks', {})[DAY] = {'failed': failed, 'latest': latest, 'delayed': delayed}
    write_reports(folder, state)
    print(repo, 'latest clone data', max(state.get('clones',{}), default='unavailable'),
          'GitHub files', sum(state['assets'][DAY].values()) if 'releases' not in failed else 'unavailable',
          'failed', failed, flush=True)
    return not failed


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('repo', choices=NAMES)
    parser.add_argument('folder', type=Path, help='Private report directory outside the checkout')
    args = parser.parse_args()
    os.umask(0o077)
    sys.exit(0 if collect(args.repo, args.folder) else 1)
