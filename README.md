# 《新闻联播》每日日报

每日自动整理 CCTV《新闻联播》节目内容，生成可在线阅读的日报静态页，并发布到 GitHub Pages。

- 在线阅读（最新一期）：<https://chubohuang.github.io/xwlb-daily/>
- 历史归档：`archive/YYYY-MM-DD.html`
- 日期索引：`dates.json`（页面右下角「日报日历」读取）

## 日报内容

- **今日速览**：带序号、标签的一句话摘要，对应下方重点条目
- **头条聚焦**：头条完整摘要 + 后续四条要闻卡片
- **重点条目**：每条含标签、标题、时长、分段正文与央视网来源链接
- **国内 / 国际联播快讯**：逐条列出

数据来自央视网公开页面（栏目接口、单条视频页、央视网新闻搜索）。时长按节目画面估算，仅供个人学习参考。

## 目录结构

```
index.html                 最新一期日报（每次发布自动覆盖）
archive/YYYY-MM-DD.html    历史归档
assets/calendar.js         右下角「日报日历」浮窗组件
dates.json                 已有日报的日期列表
tools/auto_report.py       按日期抓取并生成日报
tools/fetch_fns.py         央视网抓取工具
tools/make_report.py       日报 HTML 渲染
tools/report.css           日报样式
tools/publish.py           通过 GitHub REST API 发布到 Pages（无需本地 clone/git）
tools/daily-workflow.yml   GitHub Actions 每日定时工作流模板（可选启用）
```

## 每日自动更新

### 方式一：GitHub Actions（云端无人值守，可选）

仓库附带了工作流模板 `tools/daily-workflow.yml`。当前创建仓库所用的令牌只有 `repo` 权限、没有 `workflow` 权限，因此模板暂未放到 `.github/workflows/` 下。启用方式二选一：

- 在 GitHub 网页仓库的 **Add file → Create new file** 中新建 `.github/workflows/daily.yml`，粘贴模板内容并提交；
- 或给令牌加上 `workflow` 权限后执行：
  `mkdir -p .github/workflows && cp tools/daily-workflow.yml .github/workflows/daily.yml && git add . && git commit -m "Enable daily workflow" && git push`

工作流每天 **北京时间 08:20** 运行（cron `20 0 * * *` UTC）：

1. 生成前一天的日报；若当天未播出或接口异常，自动向前顺延最多 4 天
2. 调用 `tools/publish.py` 将结果写入 `archive/`、`index.html`、`dates.json`，GitHub Pages 自动重新部署

也可以在仓库 Actions 页面点 **Run workflow** 手动触发。无需配置 Secret，使用仓库内置的 `GITHUB_TOKEN`（需 `contents: write`，工作流里已声明）。

### 方式二：本地 / 定时任务生成后自动上传

`auto_report.py` 生成成功后会自动调用 `publish.py` 同步到 GitHub Pages：

```bash
# token 写入本地文件（只保存在本机，不会提交到仓库）
printf '%s' 'ghp_xxx' > ~/.xwlb_github_token && chmod 600 ~/.xwlb_github_token

# 生成昨天日报并自动上传
python3 tools/auto_report.py

# 生成指定日期并自动上传
python3 tools/auto_report.py 2026-12-26
```

可选环境变量：

| 变量 | 说明 |
| --- | --- |
| `GITHUB_TOKEN` / `GH_TOKEN` | 优先于 `~/.xwlb_github_token` |
| `XWLB_AUTOPUBLISH=0` | 只生成、不上传 |
| `XWLB_OUT_DIR` | 日报输出目录（默认 `/workspace/每日新闻联播`） |
| `XWLB_REPO` | 目标仓库（默认 `ChuboHuang/xwlb-daily`） |
| `XWLB_SITE_URL` | Pages 地址（默认 `https://chubohuang.github.io/xwlb-daily/`） |

### 仅手动发布已有日报

```bash
# 同步整个日报目录（含历史归档，index 取最新日期）
python3 tools/publish.py --dir /workspace/每日新闻联播

# 只发布单个文件
python3 tools/publish.py --src /workspace/每日新闻联播/2026-12-26_新闻联播日报.html
```

`publish.py` 只依赖 Python 标准库，直接调用 GitHub REST API 提交 blob/tree/commit 并快进 `main`，内容无变化时输出 `NO_CHANGE`，不会产生空提交。

## 本地预览

```bash
python3 -m http.server 8000
# 打开 http://localhost:8000/archive/2026-12-26.html
```
