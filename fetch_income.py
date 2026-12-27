# -*- coding: utf-8 -*-
"""抓利润表（利润总额 / 利息费用 / 资产减值与信用减值损失）—— 为 EBIT 利息保障与减值口径准备数据。

    python fetch_income.py --init       # 首次全量
    python fetch_income.py --refresh    # 增量（只抓有新报告期的）
    python fetch_income.py 600519 601318  # 单只调试

## 为什么单独一个脚本

`fetch_fundamentals.py` 的「主要财务指标」（营收/净利/ROE/净现比）不含这些科目；
`fetch_cashflow.py` 是现金流表；`fetch_balance.py` 是资产负债表。判断「利润能否覆盖利息」
（EBIT ÷ 利息费用）与「减值是否吃掉利润」（资产减值损失 + 信用减值损失），
需要利润表里的这几个科目：

    TOTAL_PROFIT          利润总额            → EBIT = 利润总额 + 利息费用
    FINANCE_EXPENSE       财务费用（可为负）
    INTEREST_EXPENSE      利息费用（银行/保险/券商等金融业主口径）
    FE_INTEREST_EXPENSE   财务费用—利息费用（一般工商业明细；金融业为空）
    ASSET_IMPAIRMENT_LOSS / CREDIT_IMPAIRMENT_LOSS     损失以正数列示
    ASSET_IMPAIRMENT_INCOME / CREDIT_IMPAIRMENT_INCOME 收益（转回）以正数、损失以负数列示

**符号口径（实测）**：同一笔减值，东财在 `*_LOSS` 与 `*_INCOME` 两套字段里只填一套 ——
美的 2025 资产减值 `ASSET_IMPAIRMENT_INCOME = -1,882,297,000`（`*_LOSS` 为 None），
工行 2025 信用减值 `CREDIT_IMPAIRMENT_LOSS = 150,928,000,000`（`*_INCOME` 为 None），
茅台 2025 信用减值转回 `CREDIT_IMPAIRMENT_INCOME = +30,137,787.46`。
因此原样保留两组字段，由下游统一换算为「损失为正」：
    （*_LOSS 有值 ? *_LOSS : −(*_INCOME)）再相加。

## 四套模板（与 fetch_balance / fetch_cashflow 同一个坑）

| 行业 | reportName | 实测 |
|---|---|---|
| 一般工商业 / 银行 / 保险 / 券商 | `RPT_F10_FINANCE_{G,B,I,S}INCOME` | G 对全样本都有数据；仍按 G→B→I→S 探测兜底 |

按 G→B→I→S 顺序探测，第一个有数据的即为该股模板，结果缓存进
`_fin_cache/_income_tpl.json`，下次直接用。北交所 920xxx 用 `.BJ` 后缀
（`secucode` 复用 `fetch_balance` 的实现，4/8/92 → `.BJ`）。

## 存储策略

与 `cashflow.csv` / `balance.csv` 一致：只留 **全部 Q4（年报）行 + 每只最新一行**。
利润表是累计口径（Q1/Q3 = 年初至今），留存 Q4 就是全年数，
最新一行（多为 Q3）用于观察当年进度。

## 字段（除 code/template/reportDate 外 9 个，单位：元）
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
TPL_PATH = os.path.join(CACHE, "_income_tpl.json")
OUT = os.path.join(CACHE, "income.csv")

# 探测顺序：一般工商业 → 银行 → 保险 → 券商
TEMPLATES = [
    ("G", "RPT_F10_FINANCE_GINCOME"),
    ("B", "RPT_F10_FINANCE_BINCOME"),
    ("I", "RPT_F10_FINANCE_IINCOME"),
    ("S", "RPT_F10_FINANCE_SINCOME"),
]

FIELDS = [
    "OPERATE_PROFIT", "TOTAL_PROFIT", "FINANCE_EXPENSE",
    "INTEREST_EXPENSE", "FE_INTEREST_EXPENSE",
    "ASSET_IMPAIRMENT_LOSS", "CREDIT_IMPAIRMENT_LOSS",
    "ASSET_IMPAIRMENT_INCOME", "CREDIT_IMPAIRMENT_INCOME",
]
HEADER = ["code", "template", "reportDate"] + FIELDS


def _num(v):
    """金额取整到元（与 fetch_cashflow._num 一致）：全池 <1MB 级，且小数无意义。"""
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
    ap = argparse.ArgumentParser(description="抓利润表（利润总额 / 利息费用 / 减值损失）")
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

    keep = {}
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
    print(f"完成：成功 {ok}、失败 {fail}；{len(all_rows)} 行利润表")
    print("  " + em_dc.stats_line())
    if fail:
        print(f"::warning::利润表有 {fail} 只抓取失败 —— 这些股票会被下游当成「没有利润表数据」，"
              f"不是它们真的没有：{','.join(failed[:20])}")
    print("模板分布：" + "　".join(f"{k} {v} 只" for k, v in sorted(cnt.items()) if k))
    print(f"→ {OUT}\n→ {TPL_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
