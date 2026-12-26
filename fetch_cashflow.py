# -*- coding: utf-8 -*-
"""抓现金流量表（经营现金流 / 资本开支）—— 为 FCF 口径准备数据。

    python fetch_cashflow.py --init       # 首次全量
    python fetch_cashflow.py --refresh    # 增量（只抓有新报告期的）
    python fetch_cashflow.py 600519 601318  # 单只调试

## 为什么单独一个脚本

`fetch_fundamentals.py` 抓的是「主要财务指标」（营收/净利/ROE/净现比），
没有现金流表科目；`fetch_balance.py` 只有资产负债表。判断分红能否持续、
资本开支重不重，需要的是现金流量表里的两个科目：

    NETCASH_OPERATE        经营活动产生的现金流量净额   → FCF 起点
    CONSTRUCT_LONG_ASSET   购建固定资产、无形资产和其他长期资产支付的现金 → capex

FCF（简化）= NETCASH_OPERATE − CONSTRUCT_LONG_ASSET。

## 四套模板（与 fetch_balance 同一个坑）

A 股现金流量表也不是一套模板，用错报表名会**返回空数据且不报错**：

| 行业 | reportName | 实测 |
|---|---|---|
| 一般工商业 | `RPT_F10_FINANCE_GCASHFLOW` | 茅台 / 美的 / 海澜 ✓ |
| 银行 | `RPT_F10_FINANCE_BCASHFLOW` | 工行 ✓ |
| 保险 | `RPT_F10_FINANCE_ICASHFLOW` | 平安 ✓ |
| 券商 | `RPT_F10_FINANCE_SCASHFLOW` | 中信 ✓ |

按 G→B→I→S 顺序探测，第一个有数据的即为该股模板，结果缓存进
`_fin_cache/_cashflow_tpl.json`，下次直接用。北交所 920xxx 用 `.BJ` 后缀
（`secucode` 复用 `fetch_balance` 的实现，4/8/92 → `.BJ`）。

## 存储策略

与 `balance.csv` 一致：只留 **全部 Q4（年报）行 + 每只最新一行**。
现金流量表是累计口径（Q1/Q3 = 年初至今），留存 Q4 就是全年数，
最新一行（多为 Q3）用于观察当年进度；不需要每个季度都留着。
实测 178 家约 3,500 行、约 0.2MB。

## 字段（除 code/template/reportDate 外 6 个，单位：元）

| 字段 | 含义 |
|---|---|
| `NETCASH_OPERATE` | 经营活动产生的现金流量净额 |
| `CONSTRUCT_LONG_ASSET` | 购建固定资产、无形资产和其他长期资产支付的现金（capex） |
| `NETCASH_INVEST` | 投资活动产生的现金流量净额（含理财/并购，仅参考） |
| `NETCASH_FINANCE` | 筹资活动产生的现金流量净额 |
| `CCE_ADD` | 现金及现金等价物净增加额（勾稽用） |
| `PAY_ALL_TAX` | 支付的各项税费 |
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from collections import Counter

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
elif sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")

if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import em_dc  # noqa: E402
import http_util  # noqa: E402
from fetch_balance import secucode  # noqa: E402

CACHE = os.path.join(BASE_DIR, "_fin_cache")
TPL_PATH = os.path.join(CACHE, "_cashflow_tpl.json")
OUT = os.path.join(CACHE, "cashflow.csv")

# 探测顺序：一般工商业 → 银行 → 保险 → 券商
TEMPLATES = [
    ("G", "RPT_F10_FINANCE_GCASHFLOW"),
    ("B", "RPT_F10_FINANCE_BCASHFLOW"),
    ("I", "RPT_F10_FINANCE_ICASHFLOW"),
    ("S", "RPT_F10_FINANCE_SCASHFLOW"),
]

FIELDS = [
    "NETCASH_OPERATE", "CONSTRUCT_LONG_ASSET", "NETCASH_INVEST",
    "NETCASH_FINANCE", "CCE_ADD", "PAY_ALL_TAX",
]
HEADER = ["code", "template", "reportDate"] + FIELDS


def _num(v):
    """金额取整到元（与 fetch_balance._num 一致）：全池 0.2MB 级，且小数无意义。"""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return int(f) if abs(f) >= 1 else f


def _get(session, report, secu):
    """走 em_dc.query —— 它把「报表不适用」和「请求失败」分开；一次拿全历史（size=200）。"""
    return em_dc.query(session, report, secu, size=200)


def detect_template(session, secu, tpl_cache):
    """按 G→B→I→S 探测，第一个有数据的即为该股模板。"""
    hit = tpl_cache.get(secu)
    if hit:
        for key, report in TEMPLATES:
            if key == hit:
                rows = _get(session, report, secu)
                if rows:
                    return key, rows
                break
    for key, report in TEMPLATES:
        rows = _get(session, report, secu)
        if rows:
            tpl_cache[secu] = key
            return key, rows
    return None, []


def keep_rows(rows):
    """只留全部 Q4（年报）+ 最新一期；按 reportDate 去重升序（纯函数，便于单测）。"""
    latest = max((r["reportDate"] for r in rows), default="")
    seen, out = set(), []
    for r in sorted(rows, key=lambda x: x["reportDate"]):
        d = r["reportDate"]
        if d in seen:
            continue
        if d[5:7] == "12" or d == latest:
            seen.add(d)
            out.append(r)
    return out


def fetch_one(session, code, tpl_cache):
    secu = secucode(code)
    key, rows = detect_template(session, secu, tpl_cache)
    if not rows:
        return None, []
    out = []
    for r in rows:
        d = (r.get("REPORT_DATE") or "")[:10]
        if not d:
            continue
        out.append(dict(code=code, template=key, reportDate=d,
                        **{f: _num(r.get(f)) for f in FIELDS}))
    return key, keep_rows(out)


def _read(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def _latest_fund_reports():
    """fundamentals.csv 里每只股票的最新 statDate（判断要不要重抓的节奏依据）。"""
    best = {}
    for r in _read(os.path.join(CACHE, "fundamentals.csv")):
        c = str(r.get("code", "")).zfill(6)
        d = (r.get("statDate") or "")[:10]
        if d > best.get(c, ""):
            best[c] = d
    return best


def main(argv=None):
    ap = argparse.ArgumentParser(description="抓现金流量表（OCF / capex）")
    ap.add_argument("--init", action="store_true", help="全量重抓")
    ap.add_argument("--refresh", action="store_true", help="增量（默认）")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("codes", nargs="*", help="只抓指定代码（调试）")
    args = ap.parse_args(argv)

    import fetch_fundamentals as ff
    pool = [str(c).zfill(6) for c in (args.codes or ff.pool_codes())]
    if not pool:
        print("观察池为空")
        return 1
    if args.limit:
        pool = pool[:args.limit]

    tpl_cache = {}
    if os.path.exists(TPL_PATH):
        try:
            with open(TPL_PATH, encoding="utf-8") as fh:
                tpl_cache = json.load(fh)
        except Exception:
            tpl_cache = {}

    have = {}
    if not args.init:
        for r in _read(OUT):
            c = str(r["code"]).zfill(6)
            d = (r.get("reportDate") or "")[:10]
            if d > have.get(c, ""):
                have[c] = d

    keep = {} if args.init else {}
    if not args.init:
        for r in _read(OUT):
            keep.setdefault(str(r["code"]).zfill(6), []).append(r)
        for c in pool:
            keep.setdefault(c, [])

    latest_fund = _latest_fund_reports()
    todo = []
    for code in pool:
        target = latest_fund.get(code, "")
        if args.codes:
            todo.append(code)
            continue
        if not args.init and have.get(code, "") >= target and target:
            continue
        todo.append(code)

    print(f"观察池 {len(pool)} 只；需更新 {len(todo)} 只"
          f"（{len(pool) - len(todo)} 只已是最新）")
    em_dc.reset_stats()

    session = http_util.session() if hasattr(http_util, "session") else None
    if session is None:
        import requests
        session = requests.Session()

    ok = fail = 0
    failed = []
    for i, code in enumerate(todo, 1):
        try:
            key, rows = fetch_one(session, code, tpl_cache)
            if not rows:
                fail += 1
                failed.append(code)
                print(f"  [{i}/{len(todo)}] {code} 四套模板都为空")
                continue
            keep[code] = rows
            ok += 1
            if i % 50 == 0:
                print(f"  [{i}/{len(todo)}] …")
        except Exception as exc:  # noqa: BLE001
            fail += 1
            failed.append(code)
            print(f"  [{i}/{len(todo)}] {code} 失败 {type(exc).__name__}: {exc}")

    all_rows = [r for rs in keep.values() for r in rs]
    all_rows.sort(key=lambda r: (str(r["code"]).zfill(6), r["reportDate"]))
    os.makedirs(CACHE, exist_ok=True)
    with open(OUT, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=HEADER, extrasaction="ignore")
        w.writeheader()
        w.writerows(all_rows)

    with open(TPL_PATH, "w", encoding="utf-8") as fh:
        json.dump(tpl_cache, fh, ensure_ascii=False, indent=1, sort_keys=True)

    cnt = Counter(tpl_cache.get(secucode(c)) for c in pool)
    print(f"完成：成功 {ok}、失败 {fail}；{len(all_rows)} 行现金流量表")
    print("  " + em_dc.stats_line())
    if fail:
        print(f"::warning::现金流量表有 {fail} 只抓取失败 —— 这些股票会被下游当成「没有现金流数据」，"
              f"不是它们真的没有：{','.join(failed[:20])}")
    print("模板分布：" + "　".join(f"{k} {v} 只" for k, v in sorted(cnt.items()) if k))
    print(f"→ {OUT}\n→ {TPL_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
