# -*- coding: utf-8 -*-
"""生成《新闻联播》每日日报 HTML。用法：python3 make_report.py <日期 2026-12-25>"""
import json, html as _h, sys, os, pathlib, urllib.request, datetime

ART = pathlib.Path(__file__).resolve().parent
OUT_DIR = pathlib.Path(os.environ.get('XWLB_OUT_DIR') or '/workspace/每日新闻联播')
OUT_DIR.mkdir(parents=True, exist_ok=True)

CSS = (ART / 'report.css').read_text(encoding='utf-8')

def esc(s): return _h.escape(str(s), quote=True)
# 分类标签配色：不同主题使用不同颜色，便于一眼区分
TAG_COLORS = {
    '时政': '#b23a2e',
    '党建': '#9c2a54',
    '政策': '#a06a16',
    '经济': '#1f7f6e',
    '民生': '#2e6fbd',
    '科技': '#6d4cc4',
    '基层': '#5b7c22',
    '国际': '#4f6478',
    '快讯': '#b5651d',
    '文化': '#b0526b',
    '会议': '#7a5c3e',
}


def tcol(tag):
    return TAG_COLORS.get(str(tag).strip(), '#b5651d')


def link(u, l=None): return f'<a href="{esc(u)}" target="_blank" rel="noopener">{esc(l or u)}</a>'
def mmss(s):
    m, ss = divmod(int(s), 60); return f'{m}:{ss:02d}'

def render(date_cn, weekday_cn, brief_url, data):
    TOP, FAST_DOM, INTL, FAST_INTL, STATS, LEAD = (data[k] for k in ('TOP','FAST_DOM','INTL','FAST_INTL','STATS','LEAD'))
    INTLC = data.get('INTL_COLOR', '#8a8a8a')
    DOMF = data.get('FAST_DOM_BAR', ('国内联播快讯', 50, '#7e6fa6'))
    INTF = data.get('FAST_INTL_BAR', ('国际联播快讯', 55, '#8a8a8a'))
    INTL_MORE = data.get('INTL_MORE', [])
    if INTLC is None:
        seq = [(x['short'], x['dur'], x['color']) for x in TOP] + [DOMF, INTF]
    else:
        seq = [(x['short'], x['dur'], x['color']) for x in TOP] + [(INTLC[0], INTLC[1], INTLC[2])] + \
              [(x['short'], x['dur'], x['color']) for x in INTL_MORE] + [DOMF, INTF]
    total = sum(d for _, d, _ in seq)
    segs = ''.join(
        f'<span class="seg" style="flex:{d};background:{c}" title="{esc(n)}·约{d}秒"><b>{esc(n)}</b><i>{d}s</i></span>'
        for n, d, c in seq)
    cap = data.get('CAP', '时间轴示意：按节目中各条新闻标题条出现时段估算')
    timeline = f'<div class="bar">{segs}</div><p class="cap">{esc(cap)}，总时长约{total//60}分钟（{total}秒），用于比较各条比重。</p>'

    def body_html(p):
        paras = [x.strip() for x in str(p).split('\n') if x.strip()] or ['']
        out = []
        for k, x in enumerate(paras):
            style = ' style="clear:both"' if k == 0 else ''
            out.append(f'<p{style}>{esc(x)}</p>')
        return ''.join(out)

    cards = ''
    for i, it in enumerate(TOP, 1):
        src = ' · '.join(link(u, l) for l, u in it['src'])
        cards += f'''<article class="card" id="n{i}">
  <div class="no" style="background:{esc(it.get('color', '#8c1d18'))}">{i:02d}</div>
  <h3><span class="tag" style="background:{tcol(it['tag'])}">{esc(it['tag'])}</span>{esc(it['t'])}<span class="dur">约{mmss(it['dur'])}</span></h3>
  {body_html(it['p'])}
  <p class="src">来源：{src}</p>
</article>'''

    def fastblock(title, lst):
        rows = ''.join((f'<li><b>{esc(t)}</b><p>{esc(p)}</p></li>' if p else f'<li><b>{esc(t)}</b></li>') for t, p in lst)
        return f'<section class="fast"><h3>{esc(title)}</h3><ul>{rows}</ul></section>'

    intl_src = ' · '.join(link(u, l) for l, u in INTL['src'])
    IN_NO = len(TOP) + 1
    intl_card = f'''<article class="card" id="n{IN_NO}">
  <div class="no" style="background:{esc(INTL.get('color', '#8c1d18'))}">{IN_NO:02d}</div>
  <h3><span class="tag" style="background:{tcol(INTL['tag'])}">{esc(INTL['tag'])}</span>{esc(INTL['t'])}<span class="dur">约{mmss(INTL['dur'])}</span></h3>
  {body_html(INTL['p'])}
  <p class="src">来源：{intl_src}</p>
</article>'''
    for j, x in enumerate(INTL_MORE, 2):
        xsrc = ' · '.join(link(u, l) for l, u in x['src'])
        intl_card += f'''<article class="card" id="n{IN_NO + j - 1}">
  <div class="no" style="background:{esc(x.get('color', '#8c1d18'))}">{IN_NO + j - 1:02d}</div>
  <h3><span class="tag" style="background:{tcol(x['tag'])}">{esc(x['tag'])}</span>{esc(x['t'])}<span class="dur">约{mmss(x['dur'])}</span></h3>
  {body_html(x['p'])}
  <p class="src">来源：{xsrc}</p>
</article>'''

    fast_dom_src = ' · '.join(link(u, l) for l, u in data['SRC_DOM'])
    fast_intl_src = ' · '.join(link(u, l) for l, u in data['SRC_INTL'])

    focus = data.get('FOCUS')
    if focus:
        stats_html = ''.join(
            f'<div class="stat"><div class="stat-h"><i class="dot" style="background:{esc(x["color"])}">{x["no"]:02d}</i>'
            f'<em class="tag" style="background:{tcol(x["tag"])}">{esc(x["tag"])}</em><b>{esc(x["title"])}</b></div>'
            f'<p class="stat-p">{esc(x["text"])}</p></div>' for x in focus)
    else:
        stats_html = ''.join(f'<div class="stat"><b>{esc(b)}</b><span>{esc(s)}</span></div>' for b, s in STATS)

    # 头部主入口：三条导航同一行、大字号、各自配色
    main_nav = ('<nav class="navmain">'
                '<a class="nv-sum" href="#summary">速览</a>'
                '<a class="nv-hero" href="#hero">头条</a>'
                '<a class="nv-top" href="#n1">重点条目</a>'
                '</nav>')
    # 编号条目：回到头部下方原来的位置，每条一行
    toc = []
    for i, it in enumerate(TOP, 1):
        toc.append(f'<a href="#n{i}">{i:02d} <em class="tg" style="background:{tcol(it["tag"])}">{esc(it["tag"])}</em> {esc(it["short_toc"])}</a>')
    in_no = len(TOP) + 1
    toc.append(f'<a href="#n{in_no}">{in_no:02d} <em class="tg" style="background:{tcol(INTL["tag"])}">{esc(INTL["tag"])}</em> {esc(INTL.get("short_toc", INTL["short"]))}</a>')
    for j, x in enumerate(INTL_MORE, 1):
        toc.append(f'<a href="#n{in_no + j}">{in_no + j:02d} <em class="tg" style="background:{tcol(x["tag"])}">{esc(x["tag"])}</em> {esc(x["short_toc"])}</a>')
    toc.append(f'<a href="#fast-dom">{in_no + len(INTL_MORE) + 1:02d} <em class="tg" style="background:{tcol("快讯")}">快讯</em> 国内联播快讯</a>')
    toc.append(f'<a href="#fast-intl">{in_no + len(INTL_MORE) + 2:02d} <em class="tg" style="background:{tcol("快讯")}">快讯</em> 国际联播快讯</a>')
    toc = ''.join(toc)

    lead = TOP[0]
    hero_src = ' · '.join(link(u, l) for l, u in lead['src'])
    hero = f'''<div class="hero" id="hero">
  <div class="lead">
    <div style="font-size:12px;letter-spacing:3px;opacity:.85">头 条 聚 焦</div>
    <h3>{esc(lead['t'])}</h3>
    <p>{esc(lead.get('ph') or lead.get('ps') or lead['p'])}</p>
    <p class="src">来源：{hero_src}</p>
  </div>
  <div class="stats">{stats_html}</div>
</div>'''

    sitems = data.get('SUMMARY_ITEMS')
    if sitems:
        summary_html = '<div class="sum-list">' + ''.join(
            f'<div class="sum-item"><span class="sum-no">{esc(x["no"])}</span><span class="tag" style="background:{tcol(x["tag"])}">{esc(x["tag"])}</span>'
            f'<p><b>{esc(x["short"])}</b>{esc(x["rest"])}</p></div>' for x in sitems) + '</div>'
    else:
        summary_html = ''.join(f'<p style="margin:6px 0">{esc(x)}</p>' for x in data['SUMMARY'])

    html_doc = f'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>《新闻联播》日报 · {esc(date_cn)}</title>
<style>{CSS}</style>
</head>
<body>
<div class="wrap">
<header class="top">
  <div class="kicker">CCTV《新闻联播》 · 每日整理</div>
  <h1>{esc(date_cn)} {esc(weekday_cn)} 新闻联播</h1>
  <div class="sub">整理内容：{esc(LEAD)}</div>
  <div class="meta">
    <span class="chip">播出：19:00（CCTV-1/13）</span>
    <span class="chip">完整版：{link(brief_url, '央视网回看')}</span>
    <span class="chip">重点条目：{len(TOP) + (0 if INTLC is None else 1) + len(INTL_MORE) + len(FAST_DOM) + len(FAST_INTL)} 条（含快讯 {len(FAST_DOM) + len(FAST_INTL)} 条）</span>
  </div>
  {main_nav}
</header>

<nav class="toc">{toc}</nav>

<section id="summary">
  <h2>今日速览</h2>
  {summary_html}
</section>

{hero}

<h2 id="top">重点条目</h2>
{cards}

{intl_card}

<div id="fast-dom"></div>
{fastblock('国内联播快讯', FAST_DOM)}
<p class="src">来源：{fast_dom_src}</p>

<div id="fast-intl"></div>
{fastblock('国际联播快讯', FAST_INTL)}
<p class="src">来源：{fast_intl_src}</p>

<footer>
  本日报由自动化整理生成，内容来源：央视网（CCTV）《新闻联播》官方页面及新华社、人民网等公开报道；时长为按节目画面估算的近似值；仅作个人学习参考。<br>
  日期：{esc(date_cn)} · 生成时间：{data.get('GEN_TIME','')}（北京时间）
</footer>
</div>
</body>
</html>'''
    return html_doc
