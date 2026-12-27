# -*- coding: utf-8 -*-
"""抓取央视网《新闻联播》栏目接口与辅助工具（无鉴权公开接口）。"""
import json, urllib.request, re, socket

API = ("https://api.cntv.cn/NewVideo/getVideoListByColumn?serviceId=tvcctv&mode=0&pub=1&sort=desc"
       "&id=TOPC1451528971114112&n=100&p=1")
LM_URL = "https://tv.cctv.com/lm/xwlb/"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"}
socket.setdefaulttimeout(30)


def _get(url, timeout=30):
    req = urllib.request.Request(url, headers=UA)
    return urllib.request.urlopen(req, timeout=timeout).read().decode('utf-8', 'ignore')


def day_records(date_iso, pages=2):
    """date_iso: YYYY-MM-DD -> 该日期的完整版节目列表（含19:00/21:00重播）"""
    recs = []
    for p in range(1, pages + 1):
        url = API.replace('&p=1', f'&p={p}')
        try:
            data = json.loads(_get(url))['data']['list']
        except Exception:
            break
        recs += [x for x in data if x['time'].startswith(date_iso)]
        if data and data[-1]['time'][:10] < date_iso:
            break
    seen, out = set(), []
    for r in sorted(recs, key=lambda x: x['time']):
        if r['guid'] not in seen:
            seen.add(r['guid']); out.append(r)
    return out


def main_record(date_iso):
    recs = day_records(date_iso)
    if not recs:
        raise RuntimeError(f'接口未返回 {date_iso} 的《新闻联播》记录')
    for r in recs:  # 优先19:00首播，其次最早的一条
        if r['time'].startswith(date_iso + ' 19:'):
            return r
    return recs[0]


def parse_brief(brief):
    """把官方'本期节目主要内容'拆成 [(序号, 标题, [(子序号, 快讯标题), ...])]"""
    out, cur = [], None
    for line in (brief or '').splitlines():
        s = line.strip()
        if not s or s.startswith('本期节目'):
            continue
        m = re.match(r'^\s*(\d+)[.、]\s*(.+)$', s)
        if m:
            title = m.group(2).rstrip('；;').strip()
            cur = [int(m.group(1)), title, []]
            out.append(cur); continue
        m2 = re.match(r'^\s*[（(](\d+)[）)]\s*(.+)$', s)
        if m2 and cur is not None:
            cur[2].append((int(m2.group(1)), m2.group(2).rstrip('；;').strip())); continue
        if s.startswith('（《新闻联播》') or s.startswith('(《新闻联播》'):
            continue
        if cur is not None and not cur[2]:
            cur[1] += s.strip('；;')
    return out


def column_items(date_iso):
    """从栏目首页 https://tv.cctv.com/lm/xwlb/ 解析当日各条视频 [(title, url)]，无则 []"""
    try:
        h = _get(LM_URL)
    except Exception:
        return []
    dd = date_iso.replace('-', '/')
    res, seen = [], set()
    # 每条 <li> ... <a href=url alt="title"><img ...></a><span></span></div><a href=url ...><i class="sqlN">完整版</i>标题</a>
    for m in re.finditer(r'<a href="(https?://tv\.cctv\.com/' + dd + r'/[A-Za-z0-9]+\.shtml)"[^>]*alt="([^"]*)"[^>]*>.*?<i class="sql\d+">[^<]*</i>([^<]*)</a>', h, re.S):
        url, title = m.group(1), (m.group(2) or m.group(3) or '').strip()
        title = re.sub(r'^\[视频\]\s*', '', title).strip()
        if url in seen or not title:
            continue
        seen.add(url); res.append((title, url))
    return res


def page_extras(url, timeout=20):
    """单条视频页：标题、简介(meta description)、正文片段(文字稿)。"""
    try:
        h = _get(url, timeout)
    except Exception:
        return {}
    t = re.search(r'<title>(.*?)</title>', h, re.S)
    title = re.sub(r'\[视频\]\s*', '', (t.group(1) if t else '')).strip()
    title = re.sub(r'_央视网.*$', '', title).strip()
    d = re.search(r'<meta name="description" content="([^"]*)"', h) or re.search(r'property="og:description" content="([^"]*)"', h)
    desc = (d.group(1).strip() if d else '')
    desc = re.sub(r'^《新闻联播》\s*\d{8}\s*\d{2}:\d{2}\s*', '', desc).strip()
    return {'title': title, 'desc': desc, 'html': h}


def page_text(html, lo=120, hi=1500):
    """从单条页 HTML 中取正文段落文字（去标签），找不到返回 ''"""
    if not html:
        return ''
    body = html
    for m in re.finditer(r'<div[^>]+(?:id|class)="[^"]*(?:content_area|contentArea|text_area|article_content|content|main)[^"]*"[^>]*>', body):
        seg = body[m.end():m.end() + 40000]
        ps = re.findall(r'<p[^>]*>(.*?)</p>', seg, re.S)
        txt = ' '.join(re.sub(r'<[^>]+>', ' ', p).replace('&nbsp;', ' ').strip() for p in ps)
        txt = re.sub(r'\s+', '', txt)
        if len(txt) >= lo:
            return txt[:hi]
    ps = re.findall(r'<p[^>]*>(.*?)</p>', body, re.S)
    txt = re.sub(r'\s+', '', ' '.join(re.sub(r'<[^>]+>', '', p) for p in ps))
    # 去掉站点版权类噪声
    txt = re.sub(r'(央视网|CCTV).{0,20}(消息|讯)[：:]?', '', txt)
    return txt[:hi] if len(txt) >= lo else ''


def _fetch(url, timeout=25):
    req = urllib.request.Request(url, headers=UA)
    return urllib.request.urlopen(req, timeout=timeout).read().decode('utf-8', 'ignore')


def news_search(q, date_iso, limit=4):
    """央视网新闻搜索：返回指定日期(YYYY-MM-DD)的新闻稿链接列表"""
    import urllib.parse
    dd = date_iso.replace('-', '/')
    url = 'https://search.cctv.com/search.php?qtext=' + urllib.parse.quote(q) + '&type=web'
    try:
        h = _fetch(url, 20)
    except Exception:
        return []
    out = []
    for m in re.finditer(r'lanmu1="([^"]+)"', h):
        u = m.group(1)
        if ('news.cctv.com' in u or 'news.cntv.cn' in u) and dd in u and u not in out:
            out.append(u)
    return out[:limit]


def news_article(url, timeout=20):
    """抓取新闻稿正文纯文本"""
    try:
        h = _fetch(url, timeout)
    except Exception:
        return ''
    t = re.search(r'<title>(.*?)</title>', h, re.S)
    title = __import__('html').unescape(t.group(1)).split('_')[0].strip() if t else ''
    # 仅在正文容器内取段落，避免误抓页面模板/播放器脚本
    m = re.search(r'<div[^>]+class="[^"]*(?:content_area|contentArea|text_area|article_content)[^"]*"[^>]*>', h)
    seg = h[m.end():m.end() + 60000] if m else h
    paras = re.findall(r'<p[^>]*>(.*?)</p>', seg, re.S)
    body = []
    for p in paras:
        x = re.sub(r'<script[^>]*>.*?</script>', '', p, flags=re.S)
        x = re.sub(r'<[^>]+>', '', x)
        x = __import__('html').unescape(x).replace('\u3000', ' ').strip()
        if not x or x.startswith('[!--'):
            continue
        if 'var ' in x[:40] or 'function(' in x[:60] or 'location.href' in x:
            continue
        body.append(x)
    text = ''.join(body)
    if len(text) > 12000:
        text = text[:12000]
    return title, text
