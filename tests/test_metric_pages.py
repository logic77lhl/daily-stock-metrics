# -*- coding: utf-8 -*-
"""行情指标档案页（metric_pages.py）的自检（`python tests/test_metric_pages.py`）。

守三件事：

1. **覆盖范围**：ETF 全部生成；港股只给「没有基本面档案页」的那部分生成。
   判据必须与 build_fundamentals 一致（hk_fundamentals ∩ selected_hk），
   否则同一只港股会同时有 `<代码>.html` 和 `metric/<代码>.html` 两套页面，
   检索页指哪一套都说得通，最后两边内容不一致。
2. **只有一天数据也要能出页面**：新入池的标的没有 30 天历史，
   折线画不出来，但页面不能因此失败或空着。
3. **页面必须自带返回路径**（`../index.html`）—— 这一层在 `基本面/metric/`，
   相对前缀错了就是死链，而且不会报错。
"""

from __future__ import annotations

import csv
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import metric_pages  # noqa: E402

FIELDS = ["代码", "名称", "数据日期", "日线J", "周线J", "月线J", "最新价",
          "涨跌幅", "PE历史分位%", "PB历史分位%", "MA20", "MA60",
          "双均线多头", "量比", "成交额(亿)", "行业"]


def _write(path, rows, fields=FIELDS):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def _row(code, name, day, px, j):
    return {"代码": code, "名称": name, "数据日期": day, "日线J": j,
            "周线J": "40.0", "月线J": "55.0", "最新价": px, "涨跌幅": "1.00",
            "PE历史分位%": "30", "PB历史分位%": "20", "MA20": "4.0",
            "MA60": "3.9", "双均线多头": "1.0", "量比": "1.1",
            "成交额(亿)": "10.0", "行业": ""}


def test_pages_cover_etf_and_hk_without_fundamentals() -> None:
    root = tempfile.mkdtemp(prefix="dsm-metric-")
    try:
        docs = os.path.join(root, "docs")
        d1, d2 = "2026-10-08", "2026-10-09"
        for day, px, j in ((d1, "4.10", "60.0"), (d2, "4.16", "72.1")):
            _write(os.path.join(root, "output_etf", day, f"metrics_{day}.csv"),
                   [_row("510300", "沪深300ETF", day, px, j)])
            _write(os.path.join(root, "output_hk", day, f"metrics_{day}.csv"),
                   [_row("00005", "汇丰控股", day, "72.5", "61.0"),
                    _row("00700", "腾讯控股", day, "352.0", "28.0")])
        # 只有一天历史的 ETF：折线画不出来，页面仍要生成
        _write(os.path.join(root, "output_etf", d2, f"metrics_{d2}.csv"),
               [_row("510300", "沪深300ETF", d2, "4.16", "72.1"),
                _row("159915", "创业板ETF", d2, "2.20", "55.0")])
        _write(os.path.join(root, "output_etf", d2, f"etf_list_{d2}.csv"),
               [{"代码": "510300", "名称": "沪深300ETF", "跟踪标的": "沪深300指数",
                 "基金类型": "指数型-股票", "场内规模(亿)": "2346.78",
                 "同指数其他ETF": "沪深300ETF易方达(1273.96亿)"}],
               fields=["代码", "名称", "跟踪标的", "基金类型", "场内规模(亿)",
                       "同指数其他ETF"])
        _write(os.path.join(root, "_fin_cache", "hk_fundamentals.csv"),
               [{"code": "00005", "name": "汇丰控股", "REPORT_DATE": "2025-12-31",
                 "REPORT_TYPE": "年报"}],
               fields=["code", "name", "REPORT_DATE", "REPORT_TYPE"])
        _write(os.path.join(root, "_pool_cache", "selected_hk.csv"),
               [{"code": "00005", "name": "汇丰控股", "ind": "银行"},
                {"code": "00700", "name": "腾讯控股", "ind": "软件服务"}],
               fields=["code", "name", "ind"])

        n = metric_pages.build_all(root, docs)
        assert n == 3, f"应为 2 只 ETF + 1 只无财务港股，实际 {n}"

        base = os.path.join(docs, "基本面", "metric")
        assert os.path.exists(os.path.join(base, "510300.html")), "ETF 页面缺失"
        assert os.path.exists(os.path.join(base, "159915.html")), "单日历史的 ETF 页面缺失"
        assert os.path.exists(os.path.join(base, "00700.html")), "无财务港股页面缺失"
        assert not os.path.exists(os.path.join(base, "00005.html")), \
            "有基本面档案页的港股不该再生成 metric 页"

        etf = open(os.path.join(base, "510300.html"), encoding="utf-8").read()
        assert "沪深300指数" in etf, "ETF 跟踪标的未渲染"
        assert "近 30 个交易日走势" in etf and "日线 J" in etf, "走势区缺失"
        assert 'href="../index.html"' in etf, "导航相对前缀错误（会 404）"
        assert 'href="../../index.html"' in etf, "返回首页的链接错误"
        assert "4.16" in etf and "2026-10-09" in etf, "最新价/日期缺失"

        hk = open(os.path.join(base, "00700.html"), encoding="utf-8").read()
        assert "腾讯控股" in hk and "软件服务" in hk, "港股名称/行业缺失"
        assert "未收录财务" in hk, "必须说明这页没有财务数据"
        assert "最近 10 个交易日" in hk, "历史表缺失"

        one = open(os.path.join(base, "159915.html"), encoding="utf-8").read()
        assert "最近 10 个交易日" in one, "单日历史也应渲染出表格"

        empty = os.path.join(root, "empty")
        os.makedirs(empty, exist_ok=True)
        assert metric_pages.build_all(empty, docs) == 0, \
            "没有 metrics 时应返回 0，而不是写空页面"
        print("  [PASS] 行情指标页：ETF 全覆盖、港股只覆盖无财务的、"
              "单日历史可渲染、导航前缀正确")
    finally:
        shutil.rmtree(root, ignore_errors=True)


def main() -> int:
    print("行情指标档案页自检")
    print("=" * 58)
    test_pages_cover_etf_and_hk_without_fundamentals()
    print("=" * 58)
    print("全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
