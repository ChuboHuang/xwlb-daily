#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Publish 《新闻联播》日报 to GitHub Pages through the GitHub REST API.

No git / local clone needed: pure Python standard library only.

Usage:
    GITHUB_TOKEN=<token> python3 tools/publish.py [--src FILE] [--dir DIR]
    GITHUB_TOKEN=<token> python3 tools/publish.py --dir /workspace/每日新闻联播

What it does:
    1. read every <YYYY-MM-DD>_新闻联播日报.html (or YYYY-MM-DD.html) in --dir,
       or the single file given by --src (default: newest in --dir)
    2. inject assets/calendar.js, write archive/YYYY-MM-DD.html + index.html
       (always the latest issue) + dates.json (archive date list)
    3. diff against the remote tree; create blobs/tree/commit and fast-forward
       main via the REST API (nothing is pushed when content is unchanged)
    4. wait for GitHub Pages and verify the live site

Token lookup order: --token, GITHUB_TOKEN, GH_TOKEN, ~/.xwlb_github_token
Status output line: RESULT: PUBLISHED|NO_CHANGE|PUSHED_BUT_UNVERIFIED|FAIL ...
"""
import base64
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime

API = 'https://api.github.com'
DEFAULT_SLUG = 'ChuboHuang/xwlb-daily'
DEFAULT_SITE = 'https://chubohuang.github.io/xwlb-daily/'
UA = 'xwlb-daily-publisher'
OUT_DIR_DEFAULT = '/workspace/每日新闻联播'
ARCHIVE_RE = re.compile(r'^archive/(\d{4}-\d{2}-\d{2})\.html$')
FILE_RE = re.compile(r'(20\d{2}-\d{2}-\d{2})')


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__('HTTP %s: %s' % (status, message))
        self.status = status
        self.message = message


def say(msg):
    print(msg, flush=True)


def finish(status, code=0, **kv):
    parts = ['RESULT: ' + status]
    for k, v in kv.items():
        if v is not None:
            parts.append('%s=%s' % (k, v))
    say(' '.join(parts))
    sys.exit(code)


def find_token():
    for k in ('GITHUB_TOKEN', 'GH_TOKEN'):
        v = (os.environ.get(k) or '').strip()
        if v:
            return v
    for p in (os.path.expanduser('~/.xwlb_github_token'),
              os.path.expanduser('~/.config/xwlb/github_token')):
        try:
            if os.path.isfile(p):
                v = open(p, encoding='utf-8').read().strip()
                if v:
                    return v
        except OSError:
            pass
    return ''


# ------------------------------------------------------------------ http/api

def _open(url, method='GET', headers=None, body=None, timeout=40):
    req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read()


def api(method, path, token, body=None, ok=(200, 201)):
    url = API + path
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode('utf-8')
    headers = {
        'Authorization': 'Bearer ' + token,
        'Accept': 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28',
        'User-Agent': UA,
    }
    if data is not None:
        headers['Content-Type'] = 'application/json; charset=utf-8'

    last = None
    for attempt in range(4):
        try:
            status, raw = _open(url, method, headers, data)
            if status in ok:
                return json.loads(raw.decode('utf-8')) if raw else {}
            last = ApiError(status, raw.decode('utf-8', 'replace')[:300])
        except urllib.error.HTTPError as e:
            detail = ''
            try:
                detail = e.read().decode('utf-8', 'replace')
            except Exception:
                pass
            try:
                detail = str(json.loads(detail).get('message', detail))
            except Exception:
                pass
            detail = ' '.join(detail.split())[:300]
            err = ApiError(e.code, detail)
            low = detail.lower()
            transient = (e.code >= 500 or e.code == 429
                         or (e.code == 403 and ('rate limit' in low or 'abuse' in low)))
            if not transient:
                raise err
            last = err
            time.sleep(2 * (attempt + 1))
            continue
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            last = ApiError(0, 'network error: %s' % e)
            time.sleep(2 * (attempt + 1))
            continue
        time.sleep(2 * (attempt + 1))
    raise last if last else ApiError(0, 'unknown api error')


def blob_sha(data):
    h = hashlib.sha1()
    h.update(b'blob %d\0' % len(data))
    h.update(data)
    return h.hexdigest()


# ------------------------------------------------------------------ html utils

def clean_html(text):
    """Remove previously injected calendar tag and local preview artifacts."""
    text = re.sub(r'<script[^>]*assets/calendar\.js[^>]*>\s*</script>\s*',
                  '', text, flags=re.I)
    text = re.sub(r'https?://127\.0\.0\.1:\d+/[^"\'\s>]*\.html#', '#', text)
    return text


def inject_calendar(text, prefix):
    tag = '<script src="' + prefix + 'assets/calendar.js" defer></script>'
    i = text.lower().rfind('</body>')
    if i >= 0:
        return text[:i] + tag + '\n' + text[i:]
    return text + '\n' + tag + '\n'


def date_of(name):
    m = FILE_RE.search(os.path.basename(name))
    return m.group(1) if m else None


def collect_dir(dir_path):
    """Collect {date: html_text} for every daily report in a directory."""
    out = {}
    for fn in sorted(os.listdir(dir_path)):
        low = fn.lower()
        if not low.endswith('.html'):
            continue
        if '新闻联播日报' not in fn and not re.fullmatch(r'\d{4}-\d{2}-\d{2}\.html', fn):
            continue
        d = date_of(fn)
        if not d:
            continue
        p = os.path.join(dir_path, fn)
        # 同一天若有多个文件，取修改时间最新的
        if d in out and os.path.getmtime(p) < out[d][0]:
            continue
        out[d] = (os.path.getmtime(p), p)
    res = {}
    for d, (_, p) in out.items():
        with open(p, 'r', encoding='utf-8-sig') as f:
            res[d] = f.read()
    return res


# ------------------------------------------------------------------ publish

def publish_bundle(html_by_date, token, slug=None, branch='main', site_url=None,
                   verify=True, verify_tries=8, verify_interval=6.0):
    """Push reports to GitHub Pages. Returns dict(status, date, commit, ...)."""
    if not token:
        raise RuntimeError('GitHub token not set (GITHUB_TOKEN / GH_TOKEN / ~/.xwlb_github_token)')
    if not html_by_date:
        raise RuntimeError('no report html to publish')

    slug = (slug or os.environ.get('XWLB_REPO') or DEFAULT_SLUG).strip()
    site = (site_url or os.environ.get('XWLB_SITE_URL') or DEFAULT_SITE).strip()
    if not site.endswith('/'):
        site += '/'
    branch = branch or 'main'

    new_commit = None
    changed_paths = []
    all_dates = []

    for attempt in range(3):
        ref = api('GET', '/repos/%s/git/ref/heads/%s' % (slug, branch), token)
        base_sha = ref['object']['sha']
        base_commit = api('GET', '/repos/%s/git/commits/%s' % (slug, base_sha), token)
        base_tree = base_commit['tree']['sha']
        tree = api('GET', '/repos/%s/git/trees/%s?recursive=1' % (slug, base_tree), token)
        remote = {t['path']: t['sha'] for t in tree.get('tree', []) if t.get('type') == 'blob'}

        if 'assets/calendar.js' not in remote:
            raise RuntimeError('assets/calendar.js missing in remote repo; refusing to publish')

        existing_dates = {ARCHIVE_RE.match(p).group(1) for p in remote if ARCHIVE_RE.match(p)}
        all_dates = sorted(existing_dates | set(html_by_date))
        latest = all_dates[-1]

        desired = {}
        for d, text in html_by_date.items():
            desired['archive/%s.html' % d] = inject_calendar(clean_html(text), '../').encode('utf-8')
        if latest in html_by_date:
            desired['index.html'] = inject_calendar(clean_html(html_by_date[latest]), '').encode('utf-8')
        elif 'index.html' not in remote:
            desired['index.html'] = inject_calendar(clean_html(html_by_date[latest]), '').encode('utf-8')
        desired['dates.json'] = json.dumps(all_dates, separators=(',', ':')).encode('utf-8')
        if '.nojekyll' not in remote:
            desired['.nojekyll'] = b''

        changed = {p: b for p, b in desired.items() if remote.get(p) != blob_sha(b)}
        changed_paths = sorted(changed)
        if not changed:
            return {'status': 'NO_CHANGE', 'date': latest, 'dates': all_dates,
                    'commit': base_sha, 'changed': []}

        entries = []
        for p in changed_paths:
            blob = api('POST', '/repos/%s/git/blobs' % slug, token, {
                'content': base64.b64encode(changed[p]).decode('ascii'),
                'encoding': 'base64',
            })
            entries.append({'path': p, 'mode': '100644', 'type': 'blob', 'sha': blob['sha']})

        new_tree = api('POST', '/repos/%s/git/trees' % slug, token, {
            'base_tree': base_tree,
            'tree': entries,
        })['sha']
        new_commit = api('POST', '/repos/%s/git/commits' % slug, token, {
            'message': 'Publish 《新闻联播》日报 %s' % latest,
            'tree': new_tree,
            'parents': [base_sha],
        })['sha']
        try:
            api('PATCH', '/repos/%s/git/refs/heads/%s' % (slug, branch), token, {
                'sha': new_commit, 'force': False,
            })
        except ApiError as e:
            if e.status in (409, 422) and attempt < 2:
                say('WARN: branch moved concurrently (%s), retrying' % e)
                time.sleep(2)
                continue
            raise
        break

    if not new_commit:
        raise RuntimeError('could not advance %s after retries' % branch)

    say('pushed commit %s -> %s (%s)' % (new_commit[:7], latest, ', '.join(changed_paths)))

    result = {'status': 'PUBLISHED', 'date': latest, 'dates': all_dates,
              'commit': new_commit[:7], 'changed': changed_paths}

    if not verify:
        return result

    ok = False
    detail = 'timeout'
    for _ in range(max(1, int(verify_tries))):
        time.sleep(max(0.0, float(verify_interval)))
        ts = int(time.time() * 1000)
        try:
            _, b1 = _open('%s?v=%d' % (site, ts), headers={'User-Agent': UA, 'Cache-Control': 'no-cache'})
            _, b2 = _open('%sarchive/%s.html?v=%d' % (site, latest, ts),
                          headers={'User-Agent': UA, 'Cache-Control': 'no-cache'})
            _, b3 = _open('%sdates.json?v=%d' % (site, ts),
                          headers={'User-Agent': UA, 'Cache-Control': 'no-cache'})
            t1 = b1.decode('utf-8', 'replace')
            t2 = b2.decode('utf-8', 'replace')
            t3 = b3.decode('utf-8', 'replace')
            c1 = 'assets/calendar.js' in t1
            c2 = 'calendar.js' in t2
            c3 = ('"%s"' % latest) in t3
            if c1 and c2 and c3:
                ok = True
                break
            detail = 'index=%s archive=%s dates=%s' % (c1, c2, c3)
        except Exception as e:
            detail = '%s: %s' % (type(e).__name__, e)

    if ok:
        say('live site verified: %s' % site)
        return result

    say('WARN: pushed but live check not finished yet (%s)' % detail)
    result['status'] = 'PUSHED_BUT_UNVERIFIED'
    result['detail'] = detail
    return result


def publish_dir(dir_path, token=None, **kw):
    """Publish all daily reports found in dir_path (index = latest date)."""
    token = token or find_token()
    return publish_bundle(collect_dir(dir_path), token, **kw)


# ----------------------------------------------------------------------- cli

def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    token = find_token()
    src = None
    dir_path = None
    verify = True
    tries = int(os.environ.get('VERIFY_TRIES', '10'))
    interval = float(os.environ.get('VERIFY_INTERVAL', '6'))

    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ('-h', '--help'):
            say('usage: [GITHUB_TOKEN=...] python3 publish.py [--src FILE | --dir DIR] [--no-verify]')
            return 0
        if a == '--src' and i + 1 < len(argv):
            src = argv[i + 1]; i += 2; continue
        if a.startswith('--src='):
            src = a[6:]; i += 1; continue
        if a == '--dir' and i + 1 < len(argv):
            dir_path = argv[i + 1]; i += 2; continue
        if a.startswith('--dir='):
            dir_path = a[6:]; i += 1; continue
        if a == '--token' and i + 1 < len(argv):
            token = argv[i + 1]; i += 2; continue
        if a == '--no-verify':
            verify = False; i += 1; continue
        if not a.startswith('-') and src is None and dir_path is None:
            src = a; i += 1; continue
        i += 1

    token = (token or '').strip()
    if not token:
        finish('FAIL', 1, reason='GITHUB_TOKEN not set (env or ~/.xwlb_github_token)')

    if dir_path and not os.path.isdir(dir_path):
        finish('FAIL', 1, reason='directory not found: %s' % dir_path)

    if src:
        if not os.path.isfile(src):
            finish('FAIL', 1, reason='file not found: %s' % src)
        d = date_of(src)
        if not d:
            finish('FAIL', 1, reason='cannot resolve YYYY-MM-DD from filename: %s' % os.path.basename(src))
        with open(src, 'r', encoding='utf-8-sig') as f:
            html = f.read()
        bundle = {d: html}
        if dir_path:
            bundle.update(collect_dir(dir_path))
            bundle[d] = html
    else:
        use_dir = dir_path or os.environ.get('XWLB_OUT_DIR') or OUT_DIR_DEFAULT
        if not os.path.isdir(use_dir):
            finish('FAIL', 1, reason='report directory not found: %s' % use_dir)
        bundle = collect_dir(use_dir)
        if not bundle:
            finish('FAIL', 1, reason='no daily report html found in %s' % use_dir)

    try:
        res = publish_bundle(bundle, token, verify=verify, verify_tries=tries,
                             verify_interval=interval)
    except Exception as e:
        finish('FAIL', 1, reason=str(e)[:300])

    notify = '|'.join(sorted(bundle))
    say('dates in bundle: %s' % notify)
    if res['status'] == 'NO_CHANGE':
        finish('NO_CHANGE', 0, date=res['date'], note='remote-already-up-to-date')
    if res['status'] == 'PUSHED_BUT_UNVERIFIED':
        finish('PUSHED_BUT_UNVERIFIED', 0, date=res['date'], commit=res['commit'])
    finish('PUBLISHED', 0, date=res['date'], commit=res['commit'])
    return 0


if __name__ == '__main__':
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except Exception:
            pass
    sys.exit(main())
