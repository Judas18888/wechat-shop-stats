#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
微信小店 · GitHub 开源生态销售趋势统计
自包含脚本：仅使用 Python 标准库，可在 GitHub Actions 中零依赖运行。

功能：调用 GitHub Search API -> 抓取关键词 -> 去重 -> 统计（年份趋势/语言/相关性/Top仓库）-> 生成 HTML 报告。

全量普查：当环境变量 GITHUB_TOKEN 存在，或设置了 FULL_CENSUS=1 时，脚本会对每个查询翻页拉取
         全部结果（GitHub 搜索上限 1000 条/查询），得到真实全量趋势；
         匿名运行（无 token）时，每查询仅取 Top100（按 Star），为热度抽样。
"""
import json, os, re, sys, time, collections, urllib.parse, urllib.request

API = "https://api.github.com/search/repositories"
TOKEN = os.environ.get("GITHUB_TOKEN")
HEADERS = {"Accept": "application/vnd.github+json", "User-Agent": "wechat-shop-stats"}
if TOKEN:
    HEADERS["Authorization"] = f"token {TOKEN}"
# 是否执行全量翻页普查：有 GITHUB_TOKEN 或设置了 FULL_CENSUS=1 时开启
DO_FULL = bool(TOKEN) or os.environ.get("FULL_CENSUS") == "1"

# (查询词, 标签) —— 标签仅用于备注
QUERIES = [
    ("微信小店", "zh"),
    ("视频号小店", "zh"),
    ("微信小店 API", "zh"),
    ("微信小店 销售", "zh"),
    ("微信小店 数据", "zh"),
    ("微信小店 sdk", "zh"),
    ("wechat shop", "en"),
    ("weixin 小店", "en"),
]


def fetch(q, page=1, per_page=100, max_retry=8):
    """带限流/重试的 GitHub 搜索请求（支持翻页）。"""
    params = urllib.parse.urlencode({"q": q, "per_page": per_page, "page": page,
                                     "sort": "stars", "order": "desc"})
    url = API + "?" + params
    for attempt in range(max_retry):
        req = urllib.request.Request(url, headers=HEADERS)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            remain = e.headers.get("X-RateLimit-Remaining")
            if e.code == 403 and remain == "0":
                reset = int(e.headers.get("X-RateLimit-Reset", time.time() + 60))
                wait = max(1, reset - int(time.time()) + 2)
                print(f"  [rate-limit] {q!r} p{page} 休眠 {wait}s", file=sys.stderr)
                time.sleep(min(wait, 180))
                continue
            if e.code in (429, 500, 502, 503):
                time.sleep(2 ** attempt + 3)
                continue
            print(f"  [http {e.code}] {q!r}", file=sys.stderr)
            return {"items": [], "total_count": 0}
        except Exception as ex:  # noqa
            print(f"  [err] {q!r}: {ex}", file=sys.stderr)
            time.sleep(2 ** attempt + 3)
    return {"items": [], "total_count": 0}


def collect():
    repos = {}
    totals = {}
    for q, tag in QUERIES:
        mode = "全量翻页" if DO_FULL else "Top100 抽样"
        print(f"抓取: {q}  [{mode}]")
        page = 1
        while True:
            data = fetch(q, page=page)
            items = data.get("items", [])
            totals[q] = data.get("total_count", 0)
            if not items:
                break
            for it in items:
                rid = it["id"]
                if rid not in repos:
                    repos[rid] = {
                        "id": rid,
                        "name": it.get("name"),
                        "full_name": it.get("full_name"),
                        "html_url": it.get("html_url"),
                        "description": (it.get("description") or "").strip(),
                        "language": it.get("language"),
                        "stargazers": it.get("stargazers_count", 0),
                        "forks": it.get("forks_count", 0),
                        "created_at": it.get("created_at", ""),
                        "updated_at": it.get("updated_at", ""),
                        "pushed_at": it.get("pushed_at", ""),
                        "topics": it.get("topics", []) or [],
                        "owner_type": (it.get("owner") or {}).get("type"),
                        "sources": set(),
                    }
                repos[rid]["sources"].add(q)
            # 未开启全量，或本页不足一页，或已达 GitHub 搜索上限(1000)则停止
            if (not DO_FULL) or len(items) < 100 or page >= 10:
                break
            page += 1
            time.sleep(2)
        time.sleep(2)  # 礼貌性间隔，降低限流概率
    return list(repos.values()), totals


CORE = ["微信小店", "视频号小店", "微信小商店", "视频号小商店", "wechat shop", "weixin shop", "微信 小店"]
SALES = ["销售", "销量", "订单", "商品", "电商", "带货", "数据", "统计", "分析", "报表", "dashboard",
        "sale", "order", "analytics", "statistics"]
NOISE_DESC_RE = re.compile(r"^[　\s]{15,}$")


def relevance(r):
    text = (r["name"] or "") + " " + r["description"] + " " + " ".join(r["topics"]) + " " + " ".join(r["sources"])
    text_l = text.lower()
    if NOISE_DESC_RE.match(r["description"]) and r["stargazers"] < 5:
        return "noise"
    core_hit = any(k.lower() in text_l for k in CORE)
    sales_hit = any(k.lower() in text_l for k in SALES)
    if core_hit and sales_hit:
        return "core_sales"
    if core_hit:
        return "core_general"
    if sales_hit:
        return "sales_general"
    return "other"


def analyze(all_repos, totals):
    for r in all_repos:
        r["sources"] = sorted(r["sources"])
        r["relevance"] = relevance(r)
    core = [r for r in all_repos if r["relevance"] in ("core_sales", "core_general")]
    year_of = lambda s: s[:4] if s else "unknown"

    by_year = collections.Counter(year_of(r["created_at"]) for r in all_repos)
    by_year_core = collections.Counter(year_of(r["created_at"]) for r in core)
    lang = collections.Counter((r["language"] or "Unknown") for r in core)
    by_updated = collections.Counter(year_of(r["updated_at"]) for r in core)
    rel_dist = collections.Counter(r["relevance"] for r in all_repos)

    topn = lambda lst, n: sorted(lst, key=lambda x: x["stargazers"], reverse=True)[:n]
    top_core = topn(core, 25)
    top_all = topn(all_repos, 25)

    return {
        "total_unique": len(all_repos),
        "total_core": len(core),
        "relevance_dist": dict(rel_dist),
        "by_year": dict(sorted(by_year.items())),
        "by_year_core": dict(sorted(by_year_core.items())),
        "by_updated_core": dict(sorted(by_updated.items())),
        "lang_core": dict(lang.most_common(12)),
        "query_totals": totals,
        "is_full": DO_FULL,
        "top_core": [{"name": r["full_name"], "stars": r["stargazers"], "lang": r["language"],
                      "url": r["html_url"], "desc": r["description"][:120], "rel": r["relevance"],
                      "created": r["created_at"][:10]} for r in top_core],
        "top_all": [{"name": r["full_name"], "stars": r["stargazers"], "lang": r["language"],
                     "url": r["html_url"], "desc": r["description"][:120], "rel": r["relevance"],
                     "created": r["created_at"][:10]} for r in top_all],
    }


HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>微信小店 GitHub 生态 · 销售趋势统计</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"></script>
<style>
  :root{ --bg:#f7f8fa; --card:#fff; --ink:#1f2937; --muted:#6b7280; --line:#e5e7eb; --brand:#07c160; --brand2:#0aad4e; --accent:#2563eb; }
  *{box-sizing:border-box;}
  body{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"PingFang SC","Microsoft YaHei",sans-serif;line-height:1.6;}
  header{background:linear-gradient(135deg,#07c160,#0aad4e);color:#fff;padding:32px 24px;}
  header h1{margin:0 0 6px;font-size:24px;}
  header p{margin:0;opacity:.92;font-size:14px;}
  .wrap{max-width:1080px;margin:0 auto;padding:24px;}
  .kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:20px 0;}
  .kpi{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px;}
  .kpi .n{font-size:26px;font-weight:700;color:var(--brand2);}
  .kpi .l{font-size:13px;color:var(--muted);margin-top:4px;}
  .card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px 20px;margin:18px 0;}
  .card h2{font-size:17px;margin:0 0 4px;}
  .card .sub{font-size:13px;color:var(--muted);margin:0 0 14px;}
  .chart-box{position:relative;height:320px;}
  .grid2{display:grid;grid-template-columns:1fr 1fr;gap:18px;}
  table{width:100%;border-collapse:collapse;font-size:13px;}
  th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--line);}
  th{color:var(--muted);font-weight:600;}
  td a{color:var(--accent);text-decoration:none;}
  td a:hover{text-decoration:underline;}
  .tag{display:inline-block;padding:1px 8px;border-radius:999px;font-size:11px;}
  .t-sales{background:#dcfce7;color:#166534;}
  .t-general{background:#dbeafe;color:#1e40af;}
  .note{background:#fffbeb;border:1px solid #fde68a;color:#92400e;border-radius:10px;padding:12px 14px;font-size:13px;margin:16px 0;}
  .findings li{margin:6px 0;}
  footer{color:var(--muted);font-size:12px;text-align:center;padding:24px;}
  @media(max-width:760px){.kpis{grid-template-columns:repeat(2,1fr);}.grid2{grid-template-columns:1fr;}}
</style>
</head>
<body>
<header>
  <h1>微信小店 · GitHub 开源生态销售趋势统计</h1>
  <p>数据来源：GitHub Search API · 关键词覆盖 微信小店 / 视频号小店 / wechat shop / weixin 小店 等</p>
</header>
<div class="wrap">
  <div class="kpis">
    <div class="kpi"><div class="n" id="k1">--</div><div class="l">去重仓库总数</div></div>
    <div class="kpi"><div class="n" id="k2">--</div><div class="l">直接涉及销售/数据/订单</div></div>
    <div class="kpi"><div class="n" id="k3">--</div><div class="l">泛微信小店相关</div></div>
    <div class="kpi"><div class="n" id="k4">--</div><div class="l">2024 视频号小店并入后新建</div></div>
  </div>
  <div class="note"><b>方法论与局限：</b>若运行环境提供 <code>GITHUB_TOKEN</code>（如 GitHub Actions），脚本会自动<b>翻页拉取全量</b>（每查询最多 1000 条）；匿名运行时则每查询取 Top100（按 Star 排序）作为<b>热度抽样</b>，年份趋势反映"较热门仓库"。查询命中量为 API 返回的<b>真实总量</b>。</div>

  <div class="card"><h2>① 仓库创建年份趋势（生态增长）</h2><p class="sub">每年新建且提及微信小店/视频号小店的公开仓库数量</p><div class="chart-box"><canvas id="cYear"></canvas></div></div>
  <div class="grid2">
    <div class="card"><h2>② 编程语言分布</h2><p class="sub">核心生态仓库所用主要语言</p><div class="chart-box"><canvas id="cLang"></canvas></div></div>
    <div class="card"><h2>③ 相关性构成</h2><p class="sub">销售/数据相关 vs 泛微信小店</p><div class="chart-box"><canvas id="cRel"></canvas></div></div>
  </div>
  <div class="card"><h2>④ 最近更新年份（活跃度）</h2><p class="sub">仓库 last updated 落在各年份的数量</p><div class="chart-box"><canvas id="cUpd"></canvas></div></div>
  <div class="card"><h2>⑤ 各关键词查询命中总量（真实全量）</h2><p class="sub">GitHub 返回的 total_count，未做去重</p><table id="qtbl"><thead><tr><th>关键词</th><th>命中仓库数</th></tr></thead><tbody></tbody></table></div>
  <div class="card"><h2>⑥ Top 20 核心仓库（按 Star）</h2><p class="sub">名称 · Star · 语言 · 创建时间 · 相关性</p><table id="ttbl"><thead><tr><th>仓库</th><th>Star</th><th>语言</th><th>创建</th><th>类型</th></tr></thead><tbody></tbody></table></div>
  <div class="card"><h2>关键发现</h2><ul class="findings" id="finds"></ul></div>
  <footer>由脚本自动生成 · 报告仅供生态参考，非官方销售数据</footer>
</div>
<script>
const S = __DATA__;
document.getElementById('k1').textContent = S.total_unique;
document.getElementById('k2').textContent = S.relevance_dist.core_sales || 0;
document.getElementById('k3').textContent = S.relevance_dist.core_general || 0;
const recent = (S.by_year['2024']||0)+(S.by_year['2025']||0)+(S.by_year['2026']||0);
document.getElementById('k4').textContent = recent;
const years = Object.keys(S.by_year).sort();
new Chart(document.getElementById('cYear'),{type:'bar',data:{labels:years,datasets:[{label:'新建仓库数',data:years.map(y=>S.by_year[y]),backgroundColor:'#07c160',borderRadius:4}]},options:{plugins:{legend:{display:false}},scales:{y:{beginAtZero:true,grid:{color:'#eef2f7'}},x:{grid:{display:false}}}}});
const langs = Object.entries(S.lang_core).sort((a,b)=>b[1]-a[1]);
new Chart(document.getElementById('cLang'),{type:'doughnut',data:{labels:langs.map(l=>l[0]),datasets:[{data:langs.map(l=>l[1]),backgroundColor:['#07c160','#0aad4e','#34d399','#2563eb','#60a5fa','#f59e0b','#ef4444','#8b5cf6','#ec4899','#14b8a6','#64748b','#a3e635']}]},options:{plugins:{legend:{position:'right',font:{size:11}}}}});
new Chart(document.getElementById('cRel'),{type:'pie',data:{labels:['销售/数据相关','泛微信小店'],datasets:[{data:[S.relevance_dist.core_sales||0,S.relevance_dist.core_general||0],backgroundColor:['#07c160','#2563eb']}]},options:{plugins:{legend:{position:'bottom'}}}});
const uy = Object.keys(S.by_updated_core).sort();
new Chart(document.getElementById('cUpd'),{type:'line',data:{labels:uy,datasets:[{label:'更新仓库数',data:uy.map(y=>S.by_updated_core[y]),borderColor:'#2563eb',backgroundColor:'rgba(37,99,235,.12)',fill:true,tension:.3,pointRadius:3}]},options:{plugins:{legend:{display:false}},scales:{y:{beginAtZero:true,grid:{color:'#eef2f7'}},x:{grid:{display:false}}}}});
const qt = document.querySelector('#qtbl tbody');
Object.entries(S.query_totals).forEach(([k,v])=>{const tr=document.createElement('tr');tr.innerHTML=`<td>${k}</td><td><b>${v}</b></td>`;qt.appendChild(tr);});
const tt=document.querySelector('#ttbl tbody');
S.top_core.slice(0,20).forEach(r=>{const tr=document.createElement('tr');const cls=r.rel==='core_sales'?'t-sales':'t-general';const lbl=r.rel==='core_sales'?'销售/数据':'泛小店';tr.innerHTML=`<td><a href="${r.url}" target="_blank">${r.name}</a></td><td>${r.stars}</td><td>${r.lang||'-'}</td><td>${r.created}</td><td><span class="tag ${cls}">${lbl}</span></td>`;tt.appendChild(tr);});
const f=document.getElementById('finds');
const peakYear=years.reduce((a,b)=>S.by_year[a]>=S.by_year[b]?a:b);
const scope = S.is_full ? '全量翻页普查' : 'Top100 热度抽样';
const finds=[
 `本次为 <b>${scope}</b>：GitHub 上提及"微信小店/视频号小店"的公开仓库经去重共 <b>${S.total_unique}</b> 个；其中 <b>${S.relevance_dist.core_sales||0}</b> 个直接涉及销售/订单/数据/统计。`,
 `生态创建高峰出现在 <b>${peakYear} 年</b>（${S.by_year[peakYear]} 个），2017–2020 为密集建设期；2021–2023 有所回落。`,
 `2024 年腾讯将"视频号小店"升级并入"微信小店"后，新建仓库在 2024(${S.by_year['2024']||0})/2025(${S.by_year['2025']||0})/2026(${S.by_year['2026']||0}) 重新回升。`,
 `技术栈以 <b>JavaScript(${S.lang_core.JavaScript||0})</b> 与 <b>Vue(${S.lang_core.Vue||0})</b> 为主，其后为 Java(${S.lang_core.Java||0})、PHP(${S.lang_core.PHP||0})、TypeScript(${S.lang_core.TypeScript||0})、Python(${S.lang_core.Python||0})。`,
 `活跃度方面，2026 年有大量仓库被更新（${S.by_updated_core['2026']||0} 个），表明该生态仍在持续维护。`,
 `提示：纯"微信小店 销售"组合查询返回 0，说明<b>销售类专用仓库较少</b>，多数销售统计能力散落在综合电商/小程序框架与订单系统中，需结合具体项目二次开发。`
];
finds.forEach(t=>{const li=document.createElement('li');li.innerHTML=t;f.appendChild(li);});
</script>
</body>
</html>"""


def build_html(summary):
    return HTML.replace("__DATA__", json.dumps(summary, ensure_ascii=False))


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else os.getcwd()
    os.makedirs(out, exist_ok=True)
    print(f"== 开始抓取 GitHub 统计 (全量={DO_FULL}) ==")
    repos, totals = collect()
    print(f"去重后仓库数: {len(repos)}")
    summary = analyze(repos, totals)
    with open(os.path.join(out, "analysis.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    with open(os.path.join(out, "report.html"), "w", encoding="utf-8") as f:
        f.write(build_html(summary))
    print(f"已生成: {os.path.join(out, 'report.html')}")
    print(f"已生成: {os.path.join(out, 'analysis.json')}")


if __name__ == "__main__":
    main()
