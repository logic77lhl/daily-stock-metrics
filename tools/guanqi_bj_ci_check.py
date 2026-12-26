# -*- coding: utf-8 -*-
"""手动核验（仅 workflow_dispatch）：验证 GitHub Actions 出口 IP 能取到北交所新浪日K与 J 值。"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import requests
import fetch_metrics as fm

s = requests.Session()
for code in ("920599", "920982"):
    df = fm.fetch_kline(s, code, "daily", bars=800, market="A")
    j = fm.period_j_columns(df)
    print(f"{code} bars={len(df)} last={df['date'].iloc[-1]} close={df['close'].iloc[-1]} J={j}", flush=True)
    assert len(df) >= 100 and j["日线J"] is not None, f"{code} insufficient kline"
print("GUANQI_BJ_CI_OK", flush=True)
