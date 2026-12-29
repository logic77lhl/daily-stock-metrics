# 安全策略

## 报告漏洞

请不要公开开 issue。请通过本仓库 **Security → Report a vulnerability** 提交私密报告（GitHub Security Advisory），
或直接联系仓库所有者（GitHub 主页）。收到后会尽快确认并在修复后公开说明。

## 范围

本仓库是每日市场指标：A 股 / ETF / 港股通行情采集与 KDJ、均线指标计算。重点关注：

- `src/` 采集与计算脚本、定时任务入口
- GitHub Actions 工作流（`daily.yml`、`probe.yml`）的权限与凭据使用
- 生成产物（JSON / 静态页）的脚本注入问题
- 提交进仓库的凭据、Token 或个人信息泄露
- 依赖供应链与 GitHub Actions 工作流权限问题

不包含：行情数据准确性争议与任何投资建议相关讨论。

## 已知设计

- 所有密钥只经环境变量或 Actions secrets 注入，不写入仓库。
- 只访问公开行情接口，不采集用户数据；站点为纯静态文件，无服务端。
- 采集失败时保留上一版数据，不写半成品。
