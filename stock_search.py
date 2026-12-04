# -*- coding: utf-8 -*-
"""个股检索页（docs/search.html）—— 全池按代码 / 名称 / 行业即时过滤。

为什么要有这一页
----------------
站点原先只有「按日期」和「按分组」两种入口：想查一只具体的股票，
只能先猜它在哪个榜单里、再在几百行表格里用浏览器自带的 Ctrl+F 找。
380 只 A 股 + 69 只 ETF + 188 只港股，没有任何一处能直接输入代码。

设计取舍
--------
* **静态行，不用 JSON + 前端渲染**：页面自带全部 639 行，JS 只负责
  隐藏/显示。脚本失效时表格仍然可读（只是不能过滤），也不会多一次请求。
* **过滤而不是跳转**：输入 `600519` 时留在本页看它的指标，点名称才进档案页。
  直接跳转会让人看不到「它今天是什么状态」。
* **只承诺池内的标的**：不在 382 只 Top 池里的股票站点根本没有数据，
  页面底部必须把这件事说清楚，而不是让空结果看起来像坏了。
* 数据日期按市场分别标注：某个市场当天采集失败时，检索页不能把
  「A股是今天的、港股是昨天的」混成一个日期。
"""

from __future__ import annotations

import csv
import html
import os

import site_theme

import metric_pages

# 市场键 → (显示名, 输出目录, data-mkt, 是否有个股档案页)
_MARKETS = [
    ("a", "A股", "output", "a", True),
    ("etf", "ETF", "output_etf", "etf", False),
    ("hk", "港股", "output_hk", "hk", False),
]

_PAGE_CSS = """
/* 检索条：整页唯一的输入焦点，要比普通卡片显眼 */
.qbar{display:flex;align-items:center;gap:9px;margin:16px 0 10px;
  padding:8px 14px;background:var(--panel);border:1px solid var(--line);
  border-radius:var(--r-pill);max-width:660px;transition:.16s}
.qbar:focus-within{border-color:rgba(255,210,30,.45);
  box-shadow:0 0 0 3px rgba(255,210,30,.08)}
.qbar .qic{flex:none;color:var(--dim2);display:flex}
.qbar input{flex:1;min-width:0;background:transparent;border:0;outline:0;
  color:var(--tx);font:14px/1.5 inherit;padding:3px 0}
.qbar input::placeholder{color:var(--dim2)}
.qbar input::-webkit-search-cancel-button{display:none}
.qbar button{border:0;background:transparent;color:var(--dim2);cursor:pointer;
  font:12px inherit;padding:3px 6px;border-radius:6px}
.qbar button:hover{color:var(--tx);background:rgba(255,255,255,.06)}
.qchips{display:flex;gap:6px;flex-wrap:wrap;margin:0 0 10px}
.qchip{cursor:pointer;font-family:inherit}
.qchip b{font-family:var(--mono);font-weight:700;color:var(--dim2);margin-left:2px}
.qchip.active{background:rgba(255,210,30,.14);color:var(--acc);
  border-color:rgba(255,210,30,.35)}
.qchip.active b{color:var(--acc)}
.qmeta{font-size:12px;color:var(--dim2);margin:2px 0 8px}
.qmeta b{color:var(--acc);font-family:var(--mono)}
.scroll{overflow:auto;border:1px solid var(--line);border-radius:var(--r-sm);
  max-height:72vh}
.scroll table{margin-top:0}
.scroll thead th{top:0;background:var(--bg);z-index:3}
.qempty{display:none;padding:30px 12px;text-align:center;color:var(--dim2);
  font-size:13px;line-height:2}
.qempty.show{display:block}
.qhot{color:var(--bad)}
.qcold{color:var(--blue)}
@media(max-width:640px){
  .qbar{max-width:none}
  .scroll{max-height:none}
}
"""

_FILTER_JS = """
(function(){
  var q = document.getElementById('q');
  var tbody = document.getElementById('qrows');
  if (!q || !tbody) return;
  var rows = Array.prototype.slice.call(tbody.rows);
  var cnt = document.getElementById('qcnt');
  var empty = document.getElementById('qempty');
  var chips = document.querySelectorAll('.qchip');
  var mkt = 'all';

  function norm(s){ return (s || '').toLowerCase().replace(/[\\s\\u3000]+/g, ''); }

  function apply(){
    var kw = norm(q.value);
    var n = 0, first = null;
    for (var i = 0; i < rows.length; i++) {
      var r = rows[i];
      var okM = (mkt === 'all') || (r.getAttribute('data-mkt') === mkt);
      var okK = !kw || (r.getAttribute('data-k') || '').indexOf(kw) >= 0;
      var show = okM && okK;
      r.style.display = show ? '' : 'none';
      if (show) {
        n++;
        if (!first && r.getAttribute('data-url')) first = r;
      }
    }
    cnt.textContent = n;
    empty.classList.toggle('show', n === 0);
    return first;
  }

  q.addEventListener('input', apply);
  q.addEventListener('keydown', function(e){
    if (e.key === 'Enter') {
      var first = apply();
      if (first) location.href = first.getAttribute('data-url');
    }
  });
  var clr = document.getElementById('qclr');
  if (clr) clr.addEventListener('click', function(){ q.value = ''; apply(); q.focus(); });

  Array.prototype.forEach.call(chips, function(b){
    b.addEventListener('click', function(){
      Array.prototype.forEach.call(chips, function(x){ x.classList.remove('active'); });
      b.classList.add('active');
      mkt = b.getAttribute('data-mkt') || 'all';
      apply();
    });
  });

  // 支持从首页搜索框带 ?q= 进来（以及分享链接）
  try {
    var sp = new URLSearchParams(location.search);
    var pre = sp.get('q') || '';
    var pm = sp.get('mkt') || '';
    if (pre) q.value = pre;
    if (pm) {
      Array.prototype.forEach.call(chips, function(x){
        x.classList.toggle('active', x.getAttribute('data-mkt') === pm);
      });
      mkt = pm;
    }
  } catch (e) {}
  apply();
})();
"""


def _read_rows(path):
    """读 metrics CSV，返回 dict 列表（编码带 BOM，dtype 全按字符串）。"""
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def _num(v):
    try:
        if v is None or str(v).strip() == "":
            return None
        return float(v)
    except (TypeError, ValueError):
        return None


def _fmt(v, digits=2, suffix=""):
    x = _num(v)
    if x is None:
        return "—"
    return f"{x:.{digits}f}{suffix}"


def _j_cell(v):
    x = _num(v)
    if x is None:
        return '<td data-v="">—</td>'
    cls = ""
    if x >= 100:
        cls = ' class="qhot"'
    elif x <= 0:
        cls = ' class="qcold"'
    return f'<td data-v="{x:.1f}"{cls}>{x:.1f}</td>'


def _pct_cell(v):
    x = _num(v)
    if x is None:
        return '<td data-v="">—</td>'
    return f'<td data-v="{x:.1f}">{x:.0f}%</td>'


def _chg_cell(v):
    x = _num(v)
    if x is None:
        return '<td data-v="">—</td>'
    cls = "up" if x > 0 else ("down" if x < 0 else "na")
    return f'<td data-v="{x:.2f}" class="{cls}">{x:+.2f}%</td>'


def _stock_pages(base_dir):
    """A 股代码 → 行业（_fin_cache/codes.csv 是档案页名单的唯一来源）。

    metrics CSV 的「行业」列在 A 股上基本是空的（实测 382 行里 282 行为空），
    行业只存在于 codes.csv。检索页要能按行业过滤，就必须从这里补。
    """
    path = os.path.join(base_dir, "_fin_cache", "codes.csv")
    codes = {}
    try:
        with open(path, encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh):
                code = (r.get("code") or "").strip()
                if code:
                    codes[code] = (r.get("industry") or "").strip()
    except OSError:
        pass
    return codes


def _hk_industry(base_dir):
    """港股代码 → 行业。metrics 里港股「行业」整列为空，只能从池子里补。"""
    path = os.path.join(base_dir, "_pool_cache", "selected_hk.csv")
    out = {}
    try:
        with open(path, encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh):
                code = (r.get("code") or "").strip()
                if code:
                    out[code] = (r.get("ind") or "").strip()
    except OSError:
        pass
    return out


def collect(base_dir, latest_by_market):
    """汇总三个市场的最新指标，返回 (rows, dates)。

    rows 里每项：
        market/code/name/industry/px/chg/j1/j2/j3/pe/pb/url

    url 的三种落点：
        * A 股 → `<代码>.html`（基本面档案页）
        * 港股有财务 → `<代码>.html`（同一个渲染器）
        * ETF / 港股无财务 → `metric/<代码>.html`（行情指标档案页）
    每一行都要能点开 —— 这是检索页存在的前提。没有页面的行不再出现。
    """
    a_pages = _stock_pages(base_dir)
    hk_ind = _hk_industry(base_dir)
    hk_fund = metric_pages.hk_fundamental_codes(base_dir)
    rows = []
    dates = {}
    for key, label, out_dir, mkt, has_page in _MARKETS:
        date = latest_by_market.get(key)
        if not date:
            continue
        path = os.path.join(base_dir, out_dir, date, f"metrics_{date}.csv")
        if not os.path.exists(path):
            continue
        dates[key] = date
        for r in _read_rows(path):
            code = (r.get("代码") or "").strip()
            if not code:
                continue
            if key == "a":
                url = f"{code}.html" if code in a_pages else ""
            elif key == "hk":
                url = f"{code}.html" if code in hk_fund else f"metric/{code}.html"
            else:
                url = f"metric/{code}.html"
            industry = (r.get("行业") or "").strip()
            if not industry:
                industry = a_pages.get(code, "") if key == "a" else (
                    hk_ind.get(code, "") if key == "hk" else "")
            rows.append({
                "market": label,
                "mkt": mkt,
                "code": code,
                "name": (r.get("名称") or "").strip(),
                "industry": industry,
                "px": _num(r.get("最新价")),
                "px_raw": (r.get("最新价") or "").strip(),
                "chg": _num(r.get("涨跌幅")),
                "j1": _num(r.get("日线J")),
                "j2": _num(r.get("周线J")),
                "j3": _num(r.get("月线J")),
                "pe": _num(r.get("PE历史分位%")),
                "pb": _num(r.get("PB历史分位%")),
                "url": url,
                "date": date,
            })
    return rows, dates


def _row_html(r):
    name = html.escape(r["name"])
    if r["url"]:
        name_html = (f'<a href="{html.escape(r["url"])}" '
                     f'title="打开 {name} 的基本面档案">{name}</a>')
    else:
        name_html = name
    px = r["px_raw"] or "—"
    key = (r["code"] + r["name"] + r["industry"] + r["market"]).lower()
    key = key.replace(" ", "").replace("\u3000", "")
    return (
        f'<tr data-mkt="{r["mkt"]}" data-k="{html.escape(key, quote=True)}" '
        f'data-url="{html.escape(r["url"], quote=True)}">'
        f'<td class="k" data-v="{html.escape(r["code"])}">{html.escape(r["code"])}</td>'
        f'<td data-v="{html.escape(r["name"], quote=True)}">{name_html}</td>'
        f'<td data-v="{html.escape(r["market"])}">{html.escape(r["market"])}</td>'
        f'<td data-v="{html.escape(r["industry"], quote=True)}" '
        f'style="text-align:left;color:var(--dim);font-size:12px">'
        f'{html.escape(r["industry"]) or "—"}</td>'
        f'<td data-v="{r["px"] if r["px"] is not None else ""}">{px}</td>'
        + _chg_cell(r["chg"])
        + _j_cell(r["j1"]) + _j_cell(r["j2"]) + _j_cell(r["j3"])
        + _pct_cell(r["pe"]) + _pct_cell(r["pb"])
        + "</tr>"
    )


def build_page(base_dir, latest_by_market):
    """生成 docs/search.html。没有任何数据时返回空串（调用方跳过）。"""
    rows, dates = collect(base_dir, latest_by_market)
    if not rows:
        return ""

    counts = {}
    for r in rows:
        counts[r["mkt"]] = counts.get(r["mkt"], 0) + 1

    date_bits = []
    for key, label, _out, _mkt, _page in _MARKETS:
        if key in dates:
            date_bits.append(f"{label} {dates[key]}")
    date_text = " · ".join(date_bits) if date_bits else "无数据"

    chips = [f'<button class="qchip active" data-mkt="all">全部 <b>{len(rows)}</b></button>']
    for key, label, _out, mkt, _page in _MARKETS:
        if mkt in counts:
            chips.append(f'<button class="qchip" data-mkt="{mkt}">{label} '
                         f'<b>{counts[mkt]}</b></button>')

    nav = site_theme.nav(home="../index.html", current="检索")

    body = [
        '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        '<title>个股检索 · 每日指标</title>',
        f'<style>{site_theme.page_css(_PAGE_CSS)}</style></head><body>',
        '<div class="page">',
        '<header>',
        f'<div class="title">🔍 个股检索<span class="code">全池 {len(rows)} 只</span></div>',
        f'<div class="prow"><span class="meta">{html.escape(date_text)}'
        ' ｜ 输入代码、名称或行业，回车打开第一条 A 股档案</span></div>',
        nav,
        '</header>',
        '<div class="qbar">',
        '<span class="qic"><svg viewBox="0 0 24 24" width="16" height="16" fill="none" '
        'stroke="currentColor" stroke-width="2" stroke-linecap="round">'
        '<circle cx="11" cy="11" r="7"></circle><path d="m21 21-4.35-4.35"></path></svg></span>',
        '<input id="q" type="search" autocomplete="off" autofocus '
        'aria-label="按代码、名称或行业搜索" '
        'placeholder="代码 / 名称 / 行业，如 600519、茅台、银行">',
        '<button id="qclr" type="button">清空</button>',
        '</div>',
        '<div class="qchips">' + "".join(chips) + '</div>',
        '<div class="qmeta">匹配 <b id="qcnt">' + str(len(rows)) + '</b> 只'
        '<span class="muted"> ｜ 点表头排序</span></div>',
        '<div class="scroll"><table data-sort><thead><tr>',
        '<th class="k">代码</th><th>名称</th><th>市场</th><th>行业</th>',
        '<th>最新价</th><th>涨跌幅</th><th>日J</th><th>周J</th><th>月J</th>',
        '<th>PE分位</th><th>PB分位</th>',
        '</tr></thead><tbody id="qrows">',
        "".join(_row_html(r) for r in rows),
        '</tbody></table></div>',
        '<div class="qempty" id="qempty">没有匹配的标的。<br>'
        '本页只覆盖站点跟踪的池子：A股 Top 池、ETF 名单、港股名单；'
        '池外的股票没有数据。</div>',
        '<div class="fn">'
        'A股与有财务数据的港股点名称进入基本面档案页（业绩 / 分红 / 估值 / 格雷厄姆七条）。'
        'ETF 与未收录财务的港股进入行情指标档案页（走势 / KDJ / 均线 / 成交额）。'
        'J 值 &gt;100 标红、&lt;0 标蓝，只是位置描述，不构成买卖建议。'
        '</div>',
        site_theme.SORT_JS,
        f'<script>{_FILTER_JS}</script>',
        '<footer>由 GitHub Actions 每交易日自动构建部署<br>'
        '数据仅供研究参考，不构成任何投资建议</footer>',
        '</div></body></html>',
    ]
    return "\n".join(body)
