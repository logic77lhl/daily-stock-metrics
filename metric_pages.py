# -*- coding: utf-8 -*-
"""ETF / 未收录财务的港股：行情指标档案页（docs/基本面/metric/<代码>.html）。

## 为什么要有这一层

检索页原本只有 A 股能点进档案页，ETF 与部分港股点了没反应 —— 页面底部
只能写一句「目前只有指标，没有单独档案页」。这是事实，但不是好体验：
用户查到的每一行都应该能点开看更多。

ETF 没有公司财务（没有营收/净利/分红），港股里也有 88 只没有进财务缓存
（`hk_fundamentals.csv` 只有 100 只，而当日 metrics 有 188 只）。给它们
硬套 A 股的基本面模板只会得到一页「—」。

所以这里做的是**另一种档案页**：只用站点真实拥有的数据 ——
当日指标 + 最近 30 个交易日的指标序列。它不假装有财务数据，
页面底部会把「没有什么」写清楚。

## 与 A 股档案页的关系

* A 股：`基本面/<代码>.html`（build_fundamentals.py）
* 港股有财务：`基本面/<代码>.html`（同一个渲染器，payload 由 hk_payload 适配）
* ETF / 港股无财务：`基本面/metric/<代码>.html`（本模块）

代码位数天然不冲突（A/ETF 6 位、港股 5 位），但目录分开更清楚：
`metric/` 下的页面一律是「只有行情」的那种，不会让人误以为缺了财务。
"""

from __future__ import annotations

import csv
import html
import os
import re

import site_theme

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
KEEP_DAYS = 30

_CSS = """
.mgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));
  gap:9px;margin:16px 0 14px}
.mcell{background:linear-gradient(180deg,var(--panel),var(--bg2));
  border:1px solid var(--line);border-radius:var(--r-card);padding:12px 14px;
  min-width:0}
.mcell .k{font-size:11px;color:var(--dim2);letter-spacing:.3px}
.mcell .v{font:800 20px/1.2 var(--mono);margin-top:7px;color:var(--tx)}
.mcell .n{font-size:11px;color:var(--dim2);margin-top:4px}
.mcell .v.hot{color:var(--bad)}
.mcell .v.cold{color:var(--blue)}
.mcell .v.up{color:var(--bad)}
.mcell .v.down{color:var(--ok)}
.chart{margin:4px 0 0}
.chart .ct{display:flex;align-items:baseline;gap:9px;font-size:12.5px;
  color:var(--dim);margin:14px 0 6px}
.chart .ct b{color:var(--tx);font-weight:650}
.chart .ct .now{font:700 13px var(--mono);color:var(--acc);margin-left:auto}
.chart svg{width:100%;height:auto;display:block;overflow:visible}
.chart .ax{display:flex;justify-content:space-between;font:10.5px var(--mono);
  color:var(--dim2);margin-top:4px}
.mline{font-size:12.5px;color:var(--dim);line-height:1.9;margin:2px 0 0}
.mline b{color:var(--tx)}
.mtag{display:inline-block;font-size:10.5px;color:var(--dim2);
  border:1px solid var(--line);border-radius:var(--r-pill);padding:2px 9px;
  margin-left:6px;vertical-align:2px}
/* 这张表只有 10 行，不需要吸顶表头。theme 的 th{top:64px} 是为吸顶导航
   准备的，这里的页头更高，吸顶会把表头压到数据行中间。 */
.tblwrap thead th{position:static}
"""


def _read_csv(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def _num(v):
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _fmt(v, nd=2, suffix=""):
    x = _num(v)
    return "—" if x is None else f"{x:.{nd}f}{suffix}"


def _j_class(v):
    x = _num(v)
    if x is None:
        return ""
    if x >= 100:
        return " hot"
    if x <= 0:
        return " cold"
    return ""


def _chg_class(v):
    x = _num(v)
    if x is None:
        return ""
    return " up" if x > 0 else (" down" if x < 0 else "")


def _spark(values, color, w=560, h=92, pad=3):
    """迷你折线：只表达形状，坐标轴用上下限文字标在两侧。"""
    pts = [(i, v) for i, v in enumerate(values) if v is not None]
    if len(pts) < 2:
        return ""
    lo = min(v for _, v in pts)
    hi = max(v for _, v in pts)
    if hi - lo < 1e-12:
        hi = lo + 1.0
    n = len(values)

    def X(i):
        return pad + (i / (n - 1)) * (w - pad * 2)

    def Y(v):
        return h - pad - (v - lo) / (hi - lo) * (h - pad * 2)

    d = "M" + " L".join(f"{X(i):.1f},{Y(v):.1f}" for i, v in pts)
    lx, ly = X(pts[-1][0]), Y(pts[-1][1])
    return (f'<svg viewBox="0 0 {w} {h}" preserveAspectRatio="none" '
            f'aria-hidden="true"><path d="{d}" fill="none" stroke="{color}" '
            f'stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round"/>'
            f'<circle cx="{lx:.1f}" cy="{ly:.1f}" r="3" fill="{color}"/></svg>')


def _history(base_dir, out_dir, keep_days=KEEP_DAYS):
    """扫最近 keep_days 个交易日的 metrics，返回 {代码: [(日期, 行), ...]} 升序。"""
    full = os.path.join(base_dir, out_dir)
    if not os.path.isdir(full):
        return {}
    days = sorted(d for d in os.listdir(full)
                  if DATE_RE.match(d) and os.path.isdir(os.path.join(full, d)))
    series = {}
    for day in days[-keep_days:]:
        path = os.path.join(full, day, f"metrics_{day}.csv")
        if not os.path.exists(path):
            continue
        for r in _read_csv(path):
            code = (r.get("代码") or "").strip()
            if code:
                series.setdefault(code, []).append((day, r))
    return series


def hk_fundamental_codes(base_dir):
    """有 A 股式基本面档案页的港股代码（hk_fundamentals ∩ selected_hk）。

    必须与 build_fundamentals.build_all 的判据一致，否则检索页会把
    「有档案页」的港股也指向 metric/，两套页面各说各话。
    """
    fin = {(r.get("code") or "").strip().zfill(5)
           for r in _read_csv(os.path.join(base_dir, "_fin_cache",
                                           "hk_fundamentals.csv"))}
    sel = {(r.get("code") or "").strip().zfill(5)
           for r in _read_csv(os.path.join(base_dir, "_pool_cache",
                                           "selected_hk.csv"))}
    return fin & sel


def _etf_meta(base_dir, date):
    """ETF 名单里的跟踪标的 / 规模 / 类型，用于页头补充信息。"""
    path = os.path.join(base_dir, "output_etf", date, f"etf_list_{date}.csv")
    return {(r.get("代码") or "").strip(): r for r in _read_csv(path)}


def _hk_meta(base_dir):
    return {(r.get("code") or "").strip().zfill(5): r
            for r in _read_csv(os.path.join(base_dir, "_pool_cache",
                                            "selected_hk.csv"))}


def _cells(row):
    """当日指标卡：只放站点真的有值的项，缺的显示 —。"""
    bull_raw = str(row.get("双均线多头")).strip()
    bull = "是" if bull_raw in ("1", "1.0", "True") else (
        "否" if bull_raw in ("0", "0.0", "False") else "—")
    cells = [
        ("日线 J", _fmt(row.get("日线J"), 1), _j_class(row.get("日线J")), "KDJ 日线"),
        ("周线 J", _fmt(row.get("周线J"), 1), _j_class(row.get("周线J")), "KDJ 周线"),
        ("月线 J", _fmt(row.get("月线J"), 1), _j_class(row.get("月线J")), "KDJ 月线"),
        ("PE 分位", _fmt(row.get("PE历史分位%"), 0, "%"), "", "历史分位"),
        ("PB 分位", _fmt(row.get("PB历史分位%"), 0, "%"), "", "历史分位"),
        ("MA20 / MA60", f'{_fmt(row.get("MA20"), 2)} / {_fmt(row.get("MA60"), 2)}',
         "", "均线位置"),
        ("双均线多头", bull, "", "MA20 > MA60"),
        ("量比", _fmt(row.get("量比"), 2), "", "当日 / 30 日均量"),
        ("成交额", _fmt(row.get("成交额(亿)"), 2, " 亿"), "", "当日"),
    ]
    out = []
    for label, value, cls, note in cells:
        out.append(f'<div class="mcell"><div class="k">{label}</div>'
                   f'<div class="v{cls}">{value}</div>'
                   f'<div class="n">{note}</div></div>')
    return "".join(out)


def _table(series, limit=10):
    rows = ""
    for day, r in series[-limit:][::-1]:
        chg = _num(r.get("涨跌幅"))
        chg_html = ("—" if chg is None else
                    f'<span class="{"up" if chg > 0 else ("down" if chg < 0 else "na")}">'
                    f'{chg:+.2f}%</span>')
        rows += (f'<tr><td class="k">{day}</td>'
                 f'<td>{html.escape((r.get("最新价") or "—").strip())}</td>'
                 f'<td>{chg_html}</td>'
                 f'<td class="{_j_class(r.get("日线J")).strip()}">{_fmt(r.get("日线J"), 1)}</td>'
                 f'<td>{_fmt(r.get("周线J"), 1)}</td>'
                 f'<td>{_fmt(r.get("月线J"), 1)}</td>'
                 f'<td>{_fmt(r.get("PE历史分位%"), 0, "%")}</td>'
                 f'<td>{_fmt(r.get("成交额(亿)"), 2)}</td></tr>')
    return (
        '<div class="tblwrap"><table><thead><tr>'
        '<th class="k">日期</th><th>收盘</th><th>涨跌幅</th><th>日J</th>'
        '<th>周J</th><th>月J</th><th>PE分位</th><th>成交额(亿)</th>'
        '</tr></thead><tbody>' + rows + '</tbody></table></div>')


def _page(market, code, name, row, series, extra_html, note):
    date = (row.get("数据日期") or series[-1][0]).strip()
    px = (row.get("最新价") or "—").strip()
    chg = _num(row.get("涨跌幅"))
    chg_html = ("—" if chg is None else
                f'<span class="{"up" if chg > 0 else ("down" if chg < 0 else "na")}">'
                f'{chg:+.2f}%</span>')
    prices = [_num(r.get("最新价")) for _, r in series]
    js = [_num(r.get("日线J")) for _, r in series]
    price_lo = min([v for v in prices if v is not None], default=None)
    price_hi = max([v for v in prices if v is not None], default=None)
    j_lo = min([v for v in js if v is not None], default=None)
    j_hi = max([v for v in js if v is not None], default=None)
    span = (f"{series[0][0]} → {series[-1][0]}" if len(series) > 1 else series[-1][0])

    nav = site_theme.nav(prefix="../", home="../../index.html")
    return "\n".join([
        '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        f'<title>{html.escape(name)} {code} 行情指标</title>',
        f'<style>{site_theme.page_css(_CSS)}</style></head><body>',
        '<div class="page">',
        '<header>',
        f'<div class="title">{html.escape(name)}'
        f'<span class="code">{html.escape(code)}</span>'
        f'<span class="mtag">{market}</span></div>',
        f'<div class="prow"><span class="px">{html.escape(px)}</span>'
        f'<span class="chg">{chg_html}</span>'
        f'<span class="meta">{date} ｜ 行情与技术指标（无公司财务）</span></div>',
        nav,
        '</header>',
        f'<div class="mgrid">{_cells(row)}</div>',
        extra_html,
        '<div class="card"><div class="card-title">近 30 个交易日走势</div>'
        '<div class="chart"><div class="ct"><b>收盘价</b>'
        f'<span class="now">{html.escape(px)}</span></div>'
        + _spark(prices, "#7dd3fc")
        + f'<div class="ax"><span>{_fmt(price_lo, 2)}</span>'
          f'<span>{span}</span><span>{_fmt(price_hi, 2)}</span></div></div>'
        '<div class="chart"><div class="ct"><b>日线 J</b>'
        f'<span class="now">{_fmt(row.get("日线J"), 1)}</span></div>'
        + _spark(js, "#ffd21e")
        + f'<div class="ax"><span>{_fmt(j_lo, 1)}</span>'
          f'<span>{span}</span><span>{_fmt(j_hi, 1)}</span></div></div></div>',
        '<div class="card"><div class="card-title">最近 10 个交易日</div>'
        + _table(series) + '</div>',
        f'<div class="fn">{note}</div>',
        '<footer>由 GitHub Actions 每交易日自动构建部署<br>'
        '数据仅供研究参考，不构成任何投资建议</footer>',
        '</div></body></html>',
    ])


def build_all(base_dir, docs_dir, keep_days=KEEP_DAYS):
    """生成 ETF + 无财务港股页面，返回写出的页数。"""
    etf_series = _history(base_dir, "output_etf", keep_days)
    hk_series = _history(base_dir, "output_hk", keep_days)
    if not etf_series and not hk_series:
        return 0

    hk_pages = hk_fundamental_codes(base_dir)
    hk_meta = _hk_meta(base_dir)
    latest_etf = max((s[-1][0] for s in etf_series.values()), default="")
    etf_meta = _etf_meta(base_dir, latest_etf) if latest_etf else {}

    out_dir = os.path.join(docs_dir, "基本面", "metric")
    os.makedirs(out_dir, exist_ok=True)
    written = 0

    def emit(market, code, name, series, extra_html, note):
        nonlocal written
        row = series[-1][1]
        page = _page(market, code, name, row, series, extra_html, note)
        with open(os.path.join(out_dir, f"{code}.html"), "w",
                  encoding="utf-8", newline="\n") as fh:
            fh.write(page)
        written += 1

    for code, series in sorted(etf_series.items()):
        meta = etf_meta.get(code, {})
        name = (series[-1][1].get("名称") or meta.get("名称") or code).strip()
        bits = []
        if meta.get("跟踪标的"):
            bits.append(f'<b>跟踪</b> {html.escape(meta["跟踪标的"])}')
        if meta.get("基金类型"):
            bits.append(f'<b>类型</b> {html.escape(meta["基金类型"])}')
        if meta.get("场内规模(亿)"):
            bits.append(f'<b>场内规模</b> {html.escape(meta["场内规模(亿)"])} 亿')
        if meta.get("同指数其他ETF"):
            bits.append(f'<b>同指数</b> {html.escape(meta["同指数其他ETF"])}')
        extra = ""
        if bits:
            lines = "<br>".join(bits)
            extra = ('<div class="card"><div class="card-title">基金信息</div>'
                     f'<div class="mline">{lines}</div></div>')
        emit("ETF", code, name, series, extra,
             "ETF 没有公司财务（营收 / 净利 / 分红），本页只有行情、技术指标与估值分位。"
             "PE / PB 分位是按基金跟踪标的的估值序列计算的，不是基金自身的财务比率。")

    for code, series in sorted(hk_series.items()):
        if code in hk_pages:
            continue          # 已有 A 股式基本面档案页
        meta = hk_meta.get(code, {})
        name = (series[-1][1].get("名称") or meta.get("name") or code).strip()
        bits = []
        if meta.get("ind"):
            bits.append(f'<b>行业</b> {html.escape(meta["ind"])}')
        if meta.get("pe"):
            bits.append(f'<b>PE</b> {html.escape(str(meta["pe"]))}')
        if meta.get("pb"):
            bits.append(f'<b>PB</b> {html.escape(str(meta["pb"]))}')
        if meta.get("yld"):
            bits.append(f'<b>股息率</b> {html.escape(str(meta["yld"]))}%')
        if meta.get("mv"):
            bits.append(f'<b>市值</b> {html.escape(str(meta["mv"]))} 亿')
        extra = ""
        if bits:
            lines = "　·　".join(bits)
            extra = ('<div class="card"><div class="card-title">港股快照</div>'
                     f'<div class="mline">{lines}</div></div>')
        emit("港股", code, name, series, extra,
             "该港股未收录财务数据（不在港股财务缓存中），本页只有行情与技术指标。"
             "港股没有 PE / PB 历史分位，这两列显示「—」是数据缺失，不是 0。")

    return written
