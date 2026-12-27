(function () {
  'use strict';
  var s = document.currentScript;
  if (!s || window.__xwlbCalLoaded) return;
  window.__xwlbCalLoaded = true;

  var ROOT = (s.src || '').replace(/assets\/calendar\.js(?:\?.*)?$/i, '');
  var ACCENT = '#8c1d18';
  var ACCENT2 = '#b5651d';

  var css = ''
    + '.wrap{position:fixed;right:18px;bottom:18px;z-index:2147483000;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;color:#1d2126;font-size:13px;line-height:1.4;text-align:left}'
    + '.wrap *{box-sizing:border-box;margin:0;padding:0;font-family:inherit}'
    + '.fab{display:flex;align-items:center;gap:7px;height:42px;padding:0 15px 0 12px;border-radius:21px;border:1px solid rgba(140,29,24,.28);background:#fffdf9;color:#8c1d18;font-size:13px;font-weight:600;cursor:pointer;box-shadow:0 6px 20px rgba(90,40,20,.16);transition:transform .15s ease,border-color .15s ease}'
    + '.fab:hover{transform:translateY(-1px);border-color:' + ACCENT + '}'
    + '.fab svg{width:16px;height:16px;display:block;flex:none}'
    + '.panel{display:none;position:absolute;right:0;bottom:54px;width:292px;padding:14px;border-radius:14px;border:1px solid rgba(140,29,24,.18);background:#fffdf9;box-shadow:0 18px 46px rgba(70,30,15,.22)}'
    + '.panel.open{display:block}'
    + '.hd{display:flex;align-items:center;justify-content:space-between;margin-bottom:10px}'
    + '.ttl{font-size:14px;font-weight:700;letter-spacing:.02em;color:#3a1a12}'
    + '.nav{display:flex;gap:6px}'
    + '.nav button{width:26px;height:26px;border-radius:7px;border:1px solid #e3dcd1;background:#fff;color:#5a4034;cursor:pointer;font-size:15px;line-height:1}'
    + '.nav button:hover{border-color:#b5651d;color:#8c1d18}'
    + '.week,.grid{display:grid;grid-template-columns:repeat(7,1fr);gap:3px}'
    + '.week span{height:24px;line-height:24px;text-align:center;font-size:11px;color:#8a7d70}'
    + '.d{height:32px;border-radius:8px;border:0;background:transparent;color:#c3b8aa;font-size:12.5px;cursor:default;position:relative}'
    + '.d.empty{visibility:hidden}'
    + '.d.has{color:#6f1a14;background:rgba(140,29,24,.08);cursor:pointer;font-weight:600}'
    + '.d.has:hover{background:rgba(181,101,29,.22)}'
    + '.d.today{box-shadow:inset 0 0 0 1px rgba(181,101,29,.65)}'
    + '.d.cur,.d.cur:hover{background:' + ACCENT + ';color:#fff;font-weight:700}'
    + '.ft{display:flex;align-items:center;justify-content:space-between;margin-top:11px;padding-top:10px;border-top:1px solid #eee4d6;font-size:12px;color:#7a6c5d}'
    + '.ft button{border:0;background:transparent;color:' + ACCENT2 + ';cursor:pointer;font-size:12px;padding:0;font-weight:600}'
    + '.ft button:hover{text-decoration:underline}'
    + '.msg{grid-column:1/-1;padding:18px 4px 10px;text-align:center;color:#8a7d70;font-size:12px;cursor:pointer}'
    + '.dot{display:inline-block;width:7px;height:7px;border-radius:50%;background:' + ACCENT2 + ';margin-right:6px;vertical-align:1px}'
    + '@media (max-width:360px){.panel{width:calc(100vw - 36px)}}';

  var icon = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3.5" y="5" width="17" height="15.5" rx="2.5"/><path d="M3.5 9.8h17M8 3.2v3.4M16 3.2v3.4"/></svg>';

  var html = ''
    + '<div class="wrap">'
    + '<div class="panel" id="p" role="dialog" aria-label="日报日历">'
    + '<div class="hd"><div class="ttl" id="ttl"></div><div class="nav"><button type="button" id="prev" aria-label="上个月">&#8249;</button><button type="button" id="next" aria-label="下个月">&#8250;</button></div></div>'
    + '<div class="week"><span>一</span><span>二</span><span>三</span><span>四</span><span>五</span><span>六</span><span>日</span></div>'
    + '<div class="grid" id="grid"></div>'
    + '<div class="ft"><span><i class="dot"></i>高亮日期有日报</span><button type="button" id="latest">查看最新一期 &#8594;</button></div>'
    + '</div>'
    + '<button type="button" class="fab" id="fab" aria-haspopup="dialog" aria-expanded="false">' + icon + '<span>日报日历</span></button>'
    + '</div>';

  var host = document.createElement('div');
  host.id = 'xwlb-cal-host';
  (document.body || document.documentElement).appendChild(host);
  var sh = host.attachShadow ? host.attachShadow({ mode: 'open' }) : host;
  sh.innerHTML = '<style>' + css + '</style>' + html;

  function $(id) { return sh.getElementById(id); }

  function pad(n) { return n < 10 ? '0' + n : '' + n; }
  function ymd(y, m, d) { return y + '-' + pad(m + 1) + '-' + pad(d); }
  function todayStr() { var t = new Date(); return ymd(t.getFullYear(), t.getMonth(), t.getDate()); }

  var dates = [];
  var dateSet = {};
  var loaded = false;
  var loading = false;
  var viewing = '';

  var mm = location.pathname.match(/(\d{4}-\d{2}-\d{2})\.html$/i);
  if (mm) viewing = mm[1];

  var baseDate = viewing ? new Date(viewing + 'T00:00:00') : new Date();
  var viewY = baseDate.getFullYear();
  var viewM = baseDate.getMonth();

  function load() {
    if (loading || loaded) return;
    loading = true;
    fetch(ROOT + 'dates.json?t=' + Date.now(), { cache: 'no-store' })
      .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
      .then(function (arr) {
        dates = Array.isArray(arr) ? arr.filter(function (x) { return /^\d{4}-\d{2}-\d{2}$/.test(x); }).sort() : [];
        dateSet = {};
        dates.forEach(function (d) { dateSet[d] = 1; });
        loaded = true;
        loading = false;
        if (!viewing) viewing = dates.length ? dates[dates.length - 1] : todayStr();
        if ($('p').classList.contains('open')) render();
      })
      .catch(function () {
        loading = false;
        loaded = false;
        if ($('p').classList.contains('open')) render();
      });
  }

  function render() {
    var grid = $('grid');
    $('ttl').textContent = viewY + ' 年 ' + (viewM + 1) + ' 月';
    grid.innerHTML = '';

    if (!loaded) {
      var msg = document.createElement('div');
      msg.className = 'msg';
      msg.textContent = loading ? '正在加载日期…' : '日期列表加载失败，点击此处重试';
      if (!loading) msg.addEventListener('click', function () { load(); });
      grid.appendChild(msg);
      return;
    }

    var first = (new Date(viewY, viewM, 1).getDay() + 6) % 7;
    var dim = new Date(viewY, viewM + 1, 0).getDate();
    var today = todayStr();

    for (var i = 0; i < 42; i++) {
      var dayNum = i - first + 1;
      if (dayNum < 1 || dayNum > dim) {
        var blank = document.createElement('span');
        blank.className = 'd empty';
        grid.appendChild(blank);
        continue;
      }
      var ds = ymd(viewY, viewM, dayNum);
      var el = document.createElement('button');
      el.type = 'button';
      el.className = 'd';
      el.textContent = dayNum;
      el.setAttribute('data-date', ds);
      if (dateSet[ds]) {
        el.classList.add('has');
        el.setAttribute('aria-label', ds + ' 有日报，点击查看');
        el.title = ds + ' 日报';
      } else {
        el.disabled = true;
        el.title = ds + ' 暂无日报';
      }
      if (ds === today) el.classList.add('today');
      if (ds === viewing) el.classList.add('cur');
      grid.appendChild(el);
    }
  }

  function setOpen(open) {
    $('p').classList.toggle('open', open);
    $('fab').setAttribute('aria-expanded', open ? 'true' : 'false');
    if (open) {
      if (!loaded) load();
      render();
    }
  }

  $('fab').addEventListener('click', function (e) {
    e.stopPropagation();
    setOpen(!$('p').classList.contains('open'));
  });

  $('prev').addEventListener('click', function (e) {
    e.stopPropagation();
    viewM -= 1;
    if (viewM < 0) { viewM = 11; viewY -= 1; }
    render();
  });

  $('next').addEventListener('click', function (e) {
    e.stopPropagation();
    viewM += 1;
    if (viewM > 11) { viewM = 0; viewY += 1; }
    render();
  });

  $('grid').addEventListener('click', function (e) {
    var btn = e.target && e.target.closest ? e.target.closest('button.has') : null;
    if (!btn) return;
    var d = btn.getAttribute('data-date');
    if (!d) return;
    location.href = ROOT + 'archive/' + d + '.html';
  });

  $('latest').addEventListener('click', function (e) {
    e.stopPropagation();
    location.href = ROOT || './';
  });

  document.addEventListener('click', function (e) {
    if (!$('p').classList.contains('open')) return;
    var path = e.composedPath ? e.composedPath() : [];
    if (path.indexOf(host) === -1 && path.indexOf(sh) === -1) setOpen(false);
  });

  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && $('p').classList.contains('open')) setOpen(false);
  });
})();
