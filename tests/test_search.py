# -*- coding: utf-8 -*-
"""个股检索页（stock_search.py）的自检（`python tests/test_search.py`）。

守的是三件容易静默退化的事：

1. **A 股的行业必须从 codes.csv 回填**。metrics CSV 的「行业」列在 A 股上
   实测 382 行里 282 行为空；直接拿它渲染，检索页就只剩代码和名称，
   按行业过滤完全失效 —— 而页面看起来仍然「正常」。
2. **只有真的存在档案页的代码才给链接**。给一个 404 的链接比不给更糟，
   而它不会报错，只会在用户点下去时才发现。
3. **没有数据时返回空串**，让 build_pages 跳过生成，而不是产出一个
   0 行的检索页（那会让读者以为全池是空的）。
"""

from __future__ import annotations

import csv
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import stock_search  # noqa: E402

FIELDS = ["代码", "名称", "数据日期", "日线J", "周线J", "月线J", "最新价",
          "涨跌幅", "PE历史分位%", "PB历史分位%", "行业"]


def _write(path, rows, fields=FIELDS):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow(r)


def test_page_contract() -> None:
    root = tempfile.mkdtemp(prefix="dsm-search-")
    try:
        iso = "2026-10-09"
        # 档案页名单（同时是 A 股行业的唯一来源）
        _write(os.path.join(root, "_fin_cache", "codes.csv"),
               [{"code": "600519", "name": "贵州茅台", "industry": "白酒Ⅱ"},
                {"code": "000001", "name": "平安银行", "industry": "银行Ⅱ"}],
               fields=["code", "name", "industry"])
        # A 股 metrics：行业列**刻意留空**，模拟真实数据
        _write(os.path.join(root, "output", iso, f"metrics_{iso}.csv"), [
            {"代码": "600519", "名称": "贵州茅台", "数据日期": iso, "日线J": "75.6",
             "周线J": "106.8", "月线J": "92.1", "最新价": "1472.36", "涨跌幅": "0.23",
             "PE历史分位%": "21.3", "PB历史分位%": "8.06", "行业": ""},
            {"代码": "000001", "名称": "平安银行", "数据日期": iso, "日线J": "-3.2",
             "周线J": "41.0", "月线J": "55.0", "最新价": "12.23", "涨跌幅": "-1.10",
             "PE历史分位%": "41", "PB历史分位%": "19", "行业": ""},
        ])
        _write(os.path.join(root, "output_etf", iso, f"metrics_{iso}.csv"), [
            {"代码": "510300", "名称": "沪深300ETF", "数据日期": iso, "日线J": "72.1",
             "周线J": "28.4", "月线J": "-9.5", "最新价": "4.16", "涨跌幅": "5.08",
             "PE历史分位%": "52.6", "PB历史分位%": "18.4", "行业": "沪深300"},
        ])
        _write(os.path.join(root, "output_hk", iso, f"metrics_{iso}.csv"), [
            {"代码": "00700", "名称": "腾讯控股", "数据日期": iso, "日线J": "28.0",
             "周线J": "12.4", "月线J": "0.3", "最新价": "352.0", "涨跌幅": "3.23",
             "PE历史分位%": "", "PB历史分位%": "", "行业": ""},
            {"代码": "00005", "名称": "汇丰控股", "数据日期": iso, "日线J": "61.0",
             "周线J": "48.0", "月线J": "51.0", "最新价": "72.5", "涨跌幅": "-0.40",
             "PE历史分位%": "", "PB历史分位%": "", "行业": ""},
        ])
        _write(os.path.join(root, "_pool_cache", "selected_hk.csv"),
               [{"code": "00700", "name": "腾讯控股", "ind": "软件服务"},
                {"code": "00005", "name": "汇丰控股", "ind": "银行"}],
               fields=["code", "name", "ind"])
        # 只有 00005 有财务缓存 → 它走基本面档案页，00700 走行情指标页
        _write(os.path.join(root, "_fin_cache", "hk_fundamentals.csv"),
               [{"code": "00005", "name": "汇丰控股", "REPORT_DATE": "2025-12-31",
                 "REPORT_TYPE": "年报", "CURRENCY": "HKD",
                 "OPERATE_INCOME": "100", "HOLDER_PROFIT": "20"}],
               fields=["code", "name", "REPORT_DATE", "REPORT_TYPE", "CURRENCY",
                       "OPERATE_INCOME", "HOLDER_PROFIT"])

        html = stock_search.build_page(
            root, {"a": iso, "etf": iso, "hk": iso})

        assert html, "有数据却生成了空页面"
        assert html.count("<tr data-mkt=") == 5, "三市场 5 行应全部收录"
        assert 'href="600519.html"' in html, "A 股名称必须链到档案页"
        assert 'href="metric/510300.html"' in html, "ETF 必须链到行情指标页"
        assert 'href="metric/00700.html"' in html, "无财务的港股必须链到行情指标页"
        assert 'href="00005.html"' in html, "有财务的港股必须链到基本面档案页"
        assert 'href="510300.html"' not in html, "ETF 没有基本面页，不该给这个链接"
        assert "白酒Ⅱ" in html, "A 股行业必须从 codes.csv 回填"
        assert "银行Ⅱ" in html, "第二只 A 股的行业也必须回填"
        assert "软件服务" in html, "港股行业必须从 selected_hk.csv 回填"
        assert 'data-mkt="a"' in html and 'data-mkt="etf"' in html and 'data-mkt="hk"' in html
        # 过滤与深链是这一页存在的理由，缺一个就等于没做
        assert "URLSearchParams" in html, "缺少 ?q= 深链支持"
        assert "getElementById('qcnt')" in html or 'getElementById("qcnt")' in html
        assert 'class="on">检索' in html, "导航条必须把「检索」标为当前页"
        assert "qhot" in html and "qcold" in html, "J 值极值标色丢失"

        # 没有任何 metrics CSV → 空串（build_pages 据此跳过生成）
        empty = stock_search.build_page(root, {"a": "2026-01-01"})
        assert empty == "", f"无数据时应返回空串，实际 {len(empty)} 字节"

        # 名称里的 HTML 必须转义（名称来自外部数据源）
        _write(os.path.join(root, "output", iso, f"metrics_{iso}.csv"), [
            {"代码": "600519", "名称": "<b>x</b>", "数据日期": iso, "日线J": "1",
             "周线J": "2", "月线J": "3", "最新价": "1", "涨跌幅": "0",
             "PE历史分位%": "1", "PB历史分位%": "1", "行业": ""},
        ])
        html2 = stock_search.build_page(root, {"a": iso})
        assert "<b>x</b>" not in html2 and "&lt;b&gt;x&lt;/b&gt;" in html2, \
            "名称未转义（外部数据直接进了 HTML）"
        print("  [PASS] 检索页：三市场合并、A股行业回填、"
              "每行都链到对应档案页（基本面 / 行情指标）、无数据返回空串、名称已转义")
    finally:
        shutil.rmtree(root, ignore_errors=True)


def main() -> int:
    print("个股检索页自检")
    print("=" * 58)
    test_page_contract()
    print("=" * 58)
    print("全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
