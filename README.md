# 微信小店 · GitHub 开源生态销售趋势统计

基于 **GitHub Search API** 抓取「微信小店 / 视频号小店 / wechat shop / weixin 小店」相关公开仓库，
自动去重并统计**按创建年份的趋势、编程语言分布、销售/数据相关性、Top 仓库**，生成带图表的 HTML 报告。

## 目录结构

```
.
├── .github/workflows/wechat-shop-stats.yml   # GitHub Actions：每周自动跑 + 手动触发
├── scripts/wechat_shop_stats.py               # 自包含脚本（仅标准库，零第三方依赖）
├── output/                                    # 生成的报告（report.html / analysis.json）
└── README.md
```

## 本地运行

需要 Python 3.8+，无需安装任何第三方包：

```bash
# 热度抽样（匿名，每查询 Top100，约十几秒）
python scripts/wechat_shop_stats.py output

# 全量翻页普查（需 GitHub Token，每查询最多 1000 条）
GITHUB_TOKEN=ghp_xxx python scripts/wechat_shop_stats.py output
# 或：FULL_CENSUS=1 python scripts/wechat_shop_stats.py output
```

生成 `output/report.html`（可视化报告）与 `output/analysis.json`（原始统计）。

## 在 GitHub 上自动运行

1. 把本仓库推到 GitHub（`git push` 到你的仓库）。
2. 进入仓库 **Settings → Actions**，确认 Workflow 权限已启用（默认 `contents: write`）。
3. 工作流会**每周一 08:17 UTC** 自动运行；也可在 **Actions 页面手动触发（Run workflow）**。
4. 运行结束后：
   - 报告作为 **Artifact** 可随时下载；
   - 若内容有变化，脚本会**自动提交** `output/` 回仓库。

> Actions 运行时自带 `GITHUB_TOKEN` 并自动注入脚本，因此走的是**全量翻页普查**路径，
> 年份趋势为真实全量（每查询上限 1000 条）。

## 统计口径说明

- **相关性分类**：`core_sales` = 同时提及微信小店且涉及销售/订单/数据/统计；`core_general` = 泛微信小店。
- **查询命中量（total_count）**：GitHub 返回的真实总量（未去重）。
- **抽样 vs 全量**：匿名运行受 GitHub 搜索「每查询 100 条」限制，为热度抽样；带 Token/CI 为全量。
- **局限**：纯「微信小店 销售」组合查询通常返回 0（GitHub 要求两词共现），故销售类专用仓库较少，
  相关能力多散落在综合电商 / 小程序框架与订单系统中。本报告反映**开源生态热度趋势**，非官方销售数据。

## 关键词

`微信小店` · `视频号小店` · `微信小店 API` · `微信小店 数据` · `微信小店 sdk` · `wechat shop` · `weixin 小店`
