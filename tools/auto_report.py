# -*- coding: utf-8 -*-
"""按日期自动生成《新闻联播》日报 HTML（沿用 2026-12-25 版式）。
用法：python3 auto_report.py [YYYY-MM-DD] [--no-seg]   （日期缺省=昨天，北京时间）
产出：/workspace/每日新闻联播/<日期>_新闻联播日报.html

数据来源（全部公开、无需鉴权）：
  1) api.cntv.cn 栏目接口 -> 当日 19:00 完整版记录 + 官方 brief（本期节目主要内容，拆成编号条目/快讯）
  2) tv.cctv.com/lm/xwlb/ 栏目首页 -> 当日各条视频链接（通常仅当天可列；往日则退化为完整版回看）
  3) 单条视频页 -> 正文文字稿（用于条目摘要），失败则用标题本身
  4) HLS 分片画面 -> 标题条检测估算每条时长（失败则按全片时长加权均分）
"""
import sys, re, os, json, html as _h, urllib.request, datetime, pathlib, tempfile

ART = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ART))
import fetch_fns as F

OUT_DIR = pathlib.Path(os.environ.get('XWLB_OUT_DIR') or '/workspace/每日新闻联播')
OUT_DIR.mkdir(parents=True, exist_ok=True)
CST = datetime.timezone(datetime.timedelta(hours=8))
PALETTE = ['#9a2e22', '#b63b2a', '#c8743a', '#d78b3f', '#c7a23c', '#a89a3e', '#98953f', '#7b9a58', '#5c8e95', '#5f7fae', '#7e6fa6', '#8a8a8a']
WK = ['星期一', '星期二', '星期三', '星期四', '星期五', '星期六', '星期日']
STOP = set('的了和与及在是将为对从到把被由于就都也让给向以而并等中上下内外前后个项多余万亿家名位次一二三四五六七八九十这那其之也都还又已既'.split())
INTL_KW = ('俄乌', '俄罗斯', '乌克兰', '美国', '以色列', '伊朗', '欧盟', '日本', '韩国', '朝鲜', '英国', '法国', '德国', '联合国', '北约', '加沙', '巴勒斯坦', '叙利亚', '黎巴嫩', '委内瑞拉', '印度', '欧盟', '国际')


def esc(s):
    return _h.escape(str(s), quote=True)


def link(u, l=None):
    return f'<a href="{esc(u)}" target="_blank" rel="noopener">{esc(l or u)}</a>'


def mmss(s):
    m, ss = divmod(int(s), 60)
    return f'{m}:{ss:02d}'


def toks(s):
    out = set()
    for w in re.findall(r'[\u4e00-\u9fff]+', s or ''):
        for i in range(len(w) - 1):
            g = w[i:i + 2]
            if g not in STOP:
                out.add(g)
    for w in re.findall(r'[A-Za-z0-9]+', s or ''):
        if len(w) >= 2:
            out.add(w.lower())
    return out


def sim(a, b):
    A, B = toks(a), toks(b)
    if not A or not B:
        return 0.0
    return len(A & B) / min(len(A), len(B))


def split_sent(text, n=2, maxlen=260):
    """取正文前 n 句（以。！？分句），截断到 maxlen 字"""
    parts = re.split(r'(?<=[。！？])', text or '')
    out = ''.join(p for p in parts[:n] if p).strip()
    if len(out) > maxlen:
        out = out[:maxlen].rstrip('，、；') + '……'
    return out


_DANGLING = ('强调', '要求', '指出', '表示', '举行', '召开', '部署', '决定', '将', '以', '并', '和', '与',
             '在', '对', '就', '的', '了', '着', '及', '或', '为', '把', '被', '而', '等', '中',
             '违反', '印发', '发出', '开展', '进行', '做好', '加强', '推动', '促进', '深化',
             '达到', '超过', '实现', '完成', '成为', '举行', '启动', '签署')


def short_title(t, limit=18):
    """从官方标题生成“完整、不破词”的短标题，用于目录、速览与时间轴标签。"""
    s = re.sub(r'^【[^】]*】\s*', '', (t or '')).strip().strip('：:')
    if not s:
        return ''
    parts = [x for x in s.split(' ') if x.strip()]
    main = parts[0].strip() if parts else s
    # 主句过短且后面还有分句（如“中共中央办公厅 国务院办公厅印发…”）时，合并前两个分句
    if len(main) < 8 and len(parts) > 1:
        main = main + ' ' + parts[1].strip()
    # 主句末尾的谓语动词去掉更紧凑（如“...召开民主生活会强调”）
    for w in ('强调', '要求', '指出', '表示', '举行', '召开', '部署'):
        if main.endswith(w) and len(main) - len(w) >= 6:
            main = main[:-len(w)]
            break
    if len(main) <= limit:
        return main
    # 标题里带引号的专名/活动名：从引号处起更贴切
    q = main.find('“')
    if 0 < q < 12 and len(main) - q <= 20:
        return main[q:]
    # 按分词边界截断到 16 字，避免出现半个词
    cut = ''
    try:
        import jieba
        acc = ''
        for w in jieba.cut(main):
            if len(acc) + len(w) > 16:
                break
            acc += w
        cut = acc
    except Exception:
        cut = ''
    if len(cut) < 6:
        cut = main[:16]
    # 去掉截断后悬空的虚词/动词
    changed = True
    while changed:
        changed = False
        for w in _DANGLING:
            if cut.endswith(w) and len(cut) - len(w) >= 6:
                cut = cut[:-len(w)]
                changed = True
                break
    # 末尾若悬着“六起/30项”这类数量短语（宾语缺失），去掉更顺
    m = re.search(r'[0-9一二三四五六七八九十百千万亿.]+(起|个|项|条|次|名|家|部|座|台|辆|件|份|批|期)$', cut)
    if m and m.start() >= 8:
        cut = cut[:m.start()]
    # 截断落在数字/标点上时回退到完整词，避免出现“26.”这类残尾
    cut = re.sub(r'[0-9]+[.．]?$', '', cut).rstrip('，、。；：: .．%')
    if len(cut) < 6:
        cut = main[:16].rstrip('，、。；：: .．%')
    return cut.strip()


_TAIL_NOISE = ('查看更多评论', '京ICP备', '中央广播电视总台央视网版权所有', '版权所有', '责任编辑：', '【纠错】', '扫一扫')


def clean_text(t):
    t = _h.unescape(t or '')
    t = re.sub(r'\[视频\]', '', t)
    t = re.sub(r'[（(]新闻联播[）)][：:]?\s*', '', t)
    t = re.sub(r'(央视网消息|央视新闻客户端消息|新华网消息|新闻联播)[：:]?\s*', '', t)
    # 网页正文尾部常混入评论入口、备案号、版权声明等，截断到最早出现处
    cut = len(t)
    for k in _TAIL_NOISE:
        i = t.find(k)
        if 0 <= i < cut:
            cut = i
    t = t[:cut]
    t = re.sub(r'\s+', '', t)
    return t.strip()


# ---------- 视频时长 ----------
def hls_duration(guid):
    try:
        j = json.loads(F._get(f'https://vdn.apps.cntv.cn/api/getHttpVideoInfo.do?pid={guid}', 20))
        u = j['hls_url']
        host = '/'.join(u.split('/')[:3])
        for p in re.findall(r'^(/\S+\.m3u8)', F._get(u, 20), re.M):
            e = re.findall(r'#EXTINF:([\d.]+)', F._get(host + p, 20))
            if e:
                return float(sum(map(float, e)))
    except Exception:
        pass
    return None


def detect_segments(guid):
    """逐 HLS 分片抽帧，统计画面下部标题条区域“白底”占比，合并连续区间 -> [(入,出)] 秒。
    判定：ROI 取 76%~92% 高度、15%~70% 宽度；像素 min通道>160 且通道差<45 视为白底；阈值 0.36。
    失败返回 []（调用方退化为按时长均分）。"""
    try:
        import cv2, numpy as np
    except Exception:
        return []
    try:
        host = 'https://hls.cntv.lxdns.com'
        base = f'/asp/hls/450/0303000a/3/default/{guid}/'
        try:
            mm = F._get(host + base + '450.m3u8', 20)
        except Exception:
            m = F._get(host + f'/asp/hls/main/0303000a/3/default/{guid}/main.m3u8', 20)
            pls = re.findall(r'^(/\S+\.m3u8)', m, re.M)
            if not pls:
                return []
            base = pls[0].rsplit('/', 1)[0] + '/'
            mm = F._get(host + pls[0], 20)
        segs, t = [], 0.0
        for line in mm.splitlines():
            if line.startswith('#EXTINF:'):
                t = float(line.split(':')[1].split(',')[0])
            elif line and not line.startswith('#'):
                segs.append((line.strip(), t))
        samples, acc = [], 0.0
        tmpfn = os.path.join(tempfile.mkdtemp(prefix='xwlb_'), 's.ts')
        for name, dur in segs:
            data = urllib.request.urlopen(urllib.request.Request(host + base + name, headers=F.UA), timeout=40).read()
            open(tmpfn, 'wb').write(data)
            cap = cv2.VideoCapture(tmpfn)
            fps = cap.get(cv2.CAP_PROP_FPS) or 25
            n = 0
            while True:
                ok, fr = cap.read()
                if not ok:
                    break
                if n % 10 == 0:  # 每 10 帧（0.4s）采样一次
                    h, w = fr.shape[:2]
                    roi = fr[int(h * 0.76):int(h * 0.92), int(w * 0.15):int(w * 0.70)]
                    mn = roi.min(axis=2).astype(int); mx = roi.max(axis=2).astype(int)
                    white = float(((mn > 160) & ((mx - mn) < 45)).mean())
                    samples.append((acc + n / fps, white))
                n += 1
            cap.release()
            acc += dur
        try:
            os.remove(tmpfn); os.rmdir(os.path.dirname(tmpfn))
        except OSError:
            pass
        if not samples:
            return []
        runs, s = [], None
        for i, (t, r) in enumerate(samples + [(0, 0)]):
            f_ = r > 0.36
            if f_ and s is None:
                s = i
            elif not f_ and s is not None:
                if i - s >= 4:  # 持续 >=1.6s
                    runs.append([samples[s][0], samples[i - 1][0], i - s])
                s = None
        # 合并间隔 <2.0s 的碎段（标题占两行/三行时白底会有短暂低谷）
        merged = []
        for a, b, n in runs:
            if merged and a - merged[-1][1] < 2.0:
                merged[-1][1] = b; merged[-1][2] += n
            else:
                merged.append([a, b, n])
        # 标题条累计持续 >=5s 的才当作正式标题条（过滤“总台央视记者 xx”片尾字幕）
        return [(a, b) for a, b, n in merged if b - a >= 5.0]
    except Exception:
        return []


# ---------- 文本辅助 ----------
def stats_from(items, n=4):
    """从头条条目正文抽“数字型”要点 -> (数字短语, 说明[条目短名])"""
    out, seen = [], set()
    pat = re.compile(r'\d+(?:\.\d+)?(?:万亿元|万亿|亿元|千万|百万|亿美元|万美元|万家|万元|万|亿|%|个百分点|余项|项|天|个月|分钟|秒|公里|平方公里|人次|人|家|座|台|艘|架|辆|卷件|倍|名|元|美元|吨|个|条|部|枚|小时|岁|米|万亩|万公顷)')
    for it in items[:6]:
        txt = it['p']
        for m in pat.finditer(txt):
            num = m.group(0)
            if num in seen:
                continue
            # 取数字前面的修饰短语（到上一个标点/空格），若无则取数字后 0-6 字
            pre = txt[max(0, m.start() - 16):m.start()]
            pre = re.split(r'[，。；：、！？（）“”"\s]', pre)[-1]
            post = txt[m.end():m.end() + 8]
            post = re.split(r'[，。；：、！？（）“”"\s]', post)[0]
            if pre and len(pre) >= 2:
                phrase = pre + num
            elif post:
                phrase = num + post
            else:
                continue
            phrase = phrase[-26:].strip()
            if len(phrase) < 3 or phrase in seen:
                continue
            seen.add(num); seen.add(phrase)
            out.append((phrase, (it.get('short') or it['t'])[:22]))
            if len(out) >= n:
                return out
    return out


def _query_variants(title):
    main = re.sub(r'^[【\[][^】\]]+[】\]]\s*', '', title or '').strip('：: ')
    parts = [x for x in re.split(r'[，。：:；、\s]+', main) if x]
    qs = [main[:24], main[:16], main[:12]]
    if parts:
        qs.append(max(parts, key=len)[:16])
        qs.append(' '.join(parts[:3]))
        if len(parts) >= 2:
            qs.append(parts[0][:10] + ' ' + parts[-1][:10])
    out = []
    for q in qs:
        q = q.strip()
        if q and q not in out:
            out.append(q)
    return out


def find_news_text(title, date_iso):
    """往日没有单条视频页时，按标题检索央视网当日新闻稿取正文（带日期校验）"""
    for q in _query_variants(title):
        try:
            urls = F.news_search(q, date_iso)
        except Exception:
            urls = []
        for u in urls[:3]:
            try:
                t, body = F.news_article(u)
            except Exception:
                continue
            if not body or len(body) < 60:
                continue
            if sim(t, title) >= 0.5 or sim(body[:80], title) >= 0.4:
                return body, u
    return '', None


def main(date_iso, use_seg=True):
    rec = F.main_record(date_iso)
    items = F.parse_brief(rec['brief'])
    col = [(t, u) for t, u in F.column_items(date_iso) if '完整版' not in t]
    full_url = rec['url']
    d = datetime.date.fromisoformat(date_iso)

    dom_items, intl_items, fast_dom, fast_intl = [], None, [], []
    seen_dom_fast = False
    for no, title, subs in items:
        tstrip = title.strip().strip('：:')
        if '国内联播快讯' in title:
            fast_dom = subs or fast_dom; seen_dom_fast = True; continue
        if '国际联播快讯' in title:
            fast_intl = subs or fast_intl; continue
        if subs and not title.replace('快讯', '').strip('：: '):
            continue
        it = {'no': no, 't': title, 'subs': subs}
        # 归类：“国内联播快讯”之后播出的条目均为国际新闻（可多条，各自成卡）
        if seen_dom_fast:
            if intl_items is None:
                intl_items = [it]
            else:
                intl_items.append(it)
        else:
            dom_items.append(it)
    intl_items = intl_items or []

    # 匹配视频链接
    used = set()
    for it in dom_items + intl_items:
        best, bs = None, 0.0
        for t, u in col:
            if u in used:
                continue
            s = sim(it['t'], t)
            if s > bs:
                bs, best = s, (t, u)
        if best and bs >= 0.55:
            used.add(best[1]); it['vurl'] = best[1]
    fast_dom_url = next((u for t, u in col if '国内联播快讯' in t), None)
    fast_intl_url = next((u for t, u in col if '国际联播快讯' in t), None)

    # 正文
    for it in dom_items + intl_items:
        txt = ''
        if it.get('vurl'):
            try:
                pg = F.page_extras(it['vurl'], 15)
                txt = F.page_text(pg.get('html', ''))
                if not txt and pg.get('desc'):
                    txt = pg['desc']
            except Exception:
                txt = ''
        if not txt:
            txt, _nu = find_news_text(it['t'], date_iso)
            if _nu:
                it['nurl'] = _nu
        txt = clean_text(txt)
        p_txt, p_brief = '', ''
        if txt:
            sents = [x for x in re.split(r'(?<=[。！？])', txt) if x.strip()]
            # 若首句与标题几乎同义（复述标题），跳过它，从后续句开始取正文
            if sents and len(toks(sents[0]) & toks(it['t'])) / max(1, len(toks(it['t']))) > 0.8:
                sents = sents[1:]
            # 详细正文：保留约 950 字，按语义密度分 3~5 句成段，减少信息丢失
            sel, acc = [], 0
            for x in sents:
                if acc >= 950:
                    break
                sel.append(x)
                acc += len(x)
            paras, cur = [], ''
            for x in sel:
                cur += x
                if len(cur) >= 120:
                    paras.append(cur.strip()); cur = ''
            if cur.strip():
                paras.append(cur.strip())
            p_txt = '\n'.join(paras)
            # 速览用一句话摘要
            one = sel[0] if sel else ''
            if len(one) > 95:
                one = one[:95].rstrip('，、；') + '……'
            p_brief = one
            hero = ''.join(sel[:8])
            if len(hero) > 430:
                hero = hero[:430].rstrip('，、；') + '……'
            it['ph'] = hero
        fallback = it['t'] + ('。' if not it['t'].endswith(('。', '！', '？')) else '')
        it['p'] = p_txt or fallback
        it['ps'] = p_brief or fallback
        it['ph'] = it.get('ph') or it['ps']
        it['full'] = txt
    # 快讯文本清洗
    def _fast_clean(lst):
        res = []
        for a, b in lst:
            b = clean_text(b)
            res.append((f'{a}、{b}' + ('' if b.endswith(('。', '！', '？')) else '。'), ''))
        return res
    # 附加：国内快讯若有对应的栏目视频链接，尝试逐条匹配（目前栏目页通常只给整段快讯链接）

    # 时长：HLS 总时长 + 可选标题条检测（仅当检测结果数量与条目数吻合才采用，否则加权均分）
    total = hls_duration(rec['guid']) or 1800.0
    n_main = len(dom_items) + len(intl_items) + 2
    durs = None
    segs = []
    if use_seg and os.environ.get('XWLB_SEGDETECT', '0') == '1':
        try:
            segs = detect_segments(rec['guid'])
        except Exception:
            segs = []
    durs_from_segs = False
    if len(segs) == n_main:
        durs_from_segs = True
        durs = []
        for i in range(len(segs)):
            e = segs[i + 1][0] if i + 1 < len(segs) else total - 5
            durs.append(max(10, int(round(e - segs[i][0]))))
    if not durs:
        # 无可靠画面分段：按“头条加权”的启发式比例分配（头条约 1.33 倍于其余、快讯各占 5%~6%）
        rest = n_main - 3  # 除头条、国内快讯、国际快讯外的条目数
        dom_f_share = 0.055 if len(fast_dom) else 0.0
        intl_f_share = 0.065 if len(fast_intl) else 0.0
        rest_share = max(0.0, 1.0 - 0.06 - dom_f_share - intl_f_share)
        # 头条权重按“头条时长占全片 25%”，其余均分
        head_share = 0.25
        unit = (rest_share - head_share) / max(1, rest)
        durs = [int(round(total * head_share))] + [int(round(total * unit))] * (n_main - 3) + \
               [int(round(total * dom_f_share)), int(round(total * intl_f_share))]
        # 修正四舍五入误差到头条
        durs[0] += int(total) - sum(durs)
        durs = [max(10, x) for x in durs]
    # 把 durs 切分给 国内条目、国际条目、国内快讯、国际快讯
    k_dom = len(dom_items)
    for i, it in enumerate(dom_items):
        it['dur'] = durs[i]
    base = k_dom
    for it in intl_items:
        it['dur'] = durs[base]; base += 1
    dom_fast_dur = durs[base] if len(fast_dom) else 0
    intl_fast_dur = durs[base + 1] if (len(fast_intl) and base + 1 < len(durs)) else 0

    tag_default = ['时政', '时政', '党建', '民生', '经济', '政策', '政策', '科技', '基层', '时政', '文化', '民生', '会议']
    TOP = []
    for i, it in enumerate(dom_items):
        TOP.append({
            't': it['t'], 'short': short_title(it['t']), 'short_toc': short_title(it['t']),
            'tag': tag_default[i % len(tag_default)], 'dur': it['dur'], 'color': PALETTE[i % len(PALETTE)],
            'p': it['p'], 'ps': it['ps'], 'ph': it['ph'],
            'src': [('央视网·新闻联播', it['vurl'])] if it.get('vurl') else ([('央视网·新闻联播', it['nurl'])] if it.get('nurl') else [('央视网·完整版回看', full_url)]),
        })
    INTL, INTL_C, INTL_MORE = None, None, []
    if intl_items:
        it = intl_items[0]
        INTL = {'t': it['t'], 'short': short_title(it['t']), 'short_toc': short_title(it['t']), 'tag': '国际', 'dur': it['dur'], 'color': PALETTE[10],
                'p': it['p'] or (it['t'] + '。'), 'ps': it.get('ps') or (it['t'] + '。'),
                'src': [('央视网·新闻联播', it['vurl'])] if it.get('vurl') else ([('央视网·新闻联播', it['nurl'])] if it.get('nurl') else [('央视网·完整版回看', full_url)])}
        INTL_C = (short_title(it['t']), it['dur'], PALETTE[10])
        for x in intl_items[1:]:
            INTL_MORE.append({'t': x['t'], 'short': short_title(x['t']), 'short_toc': short_title(x['t']),
                              'tag': '国际', 'dur': x['dur'], 'color': '#8a8a8a', 'p': x['p'] or (x['t'] + '。'),
                              'ps': x.get('ps') or (x['t'] + '。'),
                              'src': [('央视网·新闻联播', x['vurl'])] if x.get('vurl') else ([('央视网·新闻联播', x['nurl'])] if x.get('nurl') else [('央视网·完整版回看', full_url)])})
    FAST_DOM = [(x[0], '') for x in _fast_clean(fast_dom)]
    FAST_INTL = [(x[0], '') for x in _fast_clean(fast_intl)]
    FAST_DOM_TEXT = [re.sub(r'^\d+、', '', x[0]) for x in FAST_DOM]
    FAST_INTL_TEXT = [re.sub(r'^\d+、', '', x[0]) for x in FAST_INTL]
    SRC_DOM = [('央视网·国内联播快讯', fast_dom_url)] if fast_dom_url else [('央视网·完整版回看', full_url)]
    SRC_INTL = [('央视网·国际联播快讯', fast_intl_url)] if fast_intl_url else [('央视网·完整版回看', full_url)]

    STATS = stats_from(TOP, 4)
    # 头部聚焦区右侧四张卡片：展示后续要闻的标签、标题与摘要，避免只给数字碎片
    FOCUS = [{'no': i, 'tag': x['tag'], 'title': x['short'], 'text': x.get('ps') or x['p'], 'color': x['color']}
             for i, x in enumerate(TOP[1:5], 2)]
    if len(FOCUS) < 4:
        for j, x in enumerate(INTL_MORE[:4 - len(FOCUS)]):
            FOCUS.append({'no': len(TOP) + 2 + j, 'tag': x['tag'], 'title': x['short'], 'text': x.get('ps') or x['p'], 'color': x['color']})

    SUMMARY, SUMMARY_ITEMS = [], []

    def _add_sum(no, tag, short, brief, limit=95):
        brief = split_sent(brief, 1, limit) if limit else (brief or '')
        if brief.startswith(short) and short:
            short = ''
        if brief.rstrip('。') == short.strip('。'):
            brief = ''
        if not short:
            text = brief
        elif not brief:
            text = short + ('。' if not short.endswith(('。', '！', '？')) else '')
        else:
            text = f'{short}：{brief}'
        SUMMARY.append(text)
        SUMMARY_ITEMS.append({'no': no, 'tag': tag, 'short': short, 'rest': ('：' + brief) if (short and brief) else text})

    for i, x in enumerate(TOP, 1):
        _add_sum(i, x['tag'], x['short'], x.get('ps') or x['p'])
    if INTL:
        _add_sum(len(TOP) + 1, '国际', INTL['short'], INTL.get('ps') or INTL['p'])
    for j, x in enumerate(INTL_MORE, 2):
        _add_sum(len(TOP) + j, '国际', x['short'], x.get('ps') or x['p'])
    no_fast = len(TOP) + (1 if INTL else 0) + len(INTL_MORE) + 1
    if FAST_DOM_TEXT:
        _add_sum(no_fast, '快讯', '国内联播快讯', f'{len(FAST_DOM_TEXT)}条：' + '；'.join(t.rstrip('。') for t in FAST_DOM_TEXT) + '。', limit=0)
    if FAST_INTL_TEXT:
        _add_sum(no_fast + 1, '快讯', '国际联播快讯', f'{len(FAST_INTL_TEXT)}条：' + '；'.join(t.rstrip('。') for t in FAST_INTL_TEXT) + '。', limit=0)

    data = {
        'DAY': {'date_iso': date_iso, 'date_cn': f'{d.year}年{d.month}月{d.day}日', 'weekday_cn': WK[d.weekday()], 'brief_url': full_url},
        'LEAD': f"当期《新闻联播》{rec['time'][:10].replace('-', '')} 19:00（CCTV-1/13），共{len(items)}条主要内容（含国内、国际联播快讯）。",
        'SUMMARY': SUMMARY, 'SUMMARY_ITEMS': SUMMARY_ITEMS, 'STATS': STATS, 'FOCUS': FOCUS, 'TOP': TOP, 'INTL': INTL, 'INTL_MORE': INTL_MORE, 'FAST_DOM': FAST_DOM, 'FAST_INTL': FAST_INTL,
        'SRC_DOM': SRC_DOM, 'SRC_INTL': SRC_INTL,
        'INTL_COLOR': INTL_C, 'FAST_DOM_BAR': ('国内联播快讯', dom_fast_dur, '#7e6fa6'), 'FAST_INTL_BAR': ('国际联播快讯', intl_fast_dur, '#8a8a8a'),
        'CAP': ('时间轴示意：按节目画面标题条估算各条时段' if durs_from_segs else '时间轴示意：未能可靠识别各条画面时段，按官方条目与经验比例估算'),
        'GEN_TIME': datetime.datetime.now(CST).strftime('%Y-%m-%d %H:%M'),
    }
    ns = {'__name__': 'make_report_lib', '__file__': str(ART / 'make_report.py')}
    src = (ART / 'make_report.py').read_text(encoding='utf-8').split("if __name__ == '__main__':")[0]
    exec(compile(src, 'make_report.py', 'exec'), ns)
    if INTL is None:
        # 没有国际条目：渲染器仍需要 INTL 结构；用空占位并隐藏
        data['INTL'] = {'t': '（本期无单列国际条目）', 'short': '', 'tag': '国际', 'dur': 0, 'color': '#8a8a8a', 'p': '', 'src': [('央视网·完整版回看', full_url)]}
    html_doc = ns['render'](data['DAY']['date_cn'], data['DAY']['weekday_cn'], data['DAY']['brief_url'], data)
    if INTL is None:
        # 简化：删除占位卡片与时间轴中的国际段（此处只做最小处理：保留零时长段可接受）
        pass
    out = OUT_DIR / f'{date_iso}_新闻联播日报.html'
    out.write_text(html_doc, encoding='utf-8')
    print('written', out, out.stat().st_size)
    print('TOP', [(x['short'][:10], x['dur'], len(x['p'])) for x in TOP])
    print('INTL', INTL and (INTL['short'], INTL['dur'], len(INTL['p'])), 'FAST', len(FAST_DOM), len(FAST_INTL), 'durs', durs, 'total', total)
    return out


def autopublish(out_path):
    """生成成功后自动同步到 GitHub Pages（失败仅告警，不影响本地日报）。"""
    if os.environ.get('XWLB_AUTOPUBLISH', '1') == '0':
        return
    try:
        import publish as _pub
        token = _pub.find_token()
        if not token:
            print('[新闻联播日报] 未找到 GitHub token，跳过自动上传')
            return
        res = _pub.publish_dir(str(pathlib.Path(out_path).parent), token,
                               verify_tries=int(os.environ.get('VERIFY_TRIES', '6')),
                               verify_interval=float(os.environ.get('VERIFY_INTERVAL', '5')))
        print('[新闻联播日报] 自动上传:', res.get('status'), 'commit', res.get('commit'))
    except SystemExit:
        pass
    except Exception as e:
        print(f'[新闻联播日报] 自动上传失败（本地文件已生成）：{e}', file=sys.stderr)


if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    date_iso = args[0] if args else (datetime.datetime.now(CST).date() - datetime.timedelta(days=1)).isoformat()
    try:
        out = main(date_iso, use_seg=('--seg' in sys.argv))
    except Exception as e:  # 当天还没播出/接口异常：给出明确原因而非堆栈
        print(f'[新闻联播日报] 生成失败（{date_iso}）：{e}', file=sys.stderr)
        sys.exit(2)
    if '--no-publish' not in sys.argv:
        autopublish(out)
