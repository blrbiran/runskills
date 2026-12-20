---
name: article-research
description: 写公众号 / 技术文章前后的选题与资料调研：在微信公众号里查某个话题已经有哪些文章、从什么角度写的、还有什么没写；找出这个领域里活跃、热门的对标公众号；抓 GitHub Trending 找正在火的开源项目，并核实某个仓库的星数、创建时间、作者，写进文章前对一遍数；汇总一周或一个月的 LLM、Agent、AI 进展和趋势（官方博客、Hacker News、Hugging Face 论文和模型）。用户说「调研一下」「查查资料」「这个话题公众号上有人写过吗」「找几个对标号」「最近什么项目火」「看看 GitHub trending」「帮我找选题」「核实一下这个项目多少星」「这周/这个月 AI 有什么新进展」「出一份趋势报告」时都用这个 skill，哪怕没提「调研」二字，只要是动笔前要摸清现状、或者要给文章里的热度数字找出处，就该用它。
---

# article-research：写文章前的调研

调研要回答的永远是写作上的问题：**这个题别人写过没有、写成什么样、我从哪个角度写才有新东西、文章里的数字从哪来**。所以先把要回答的问题写下来，再去搜；搜完交一份带链接的报告，而不是一堆搜索结果。

每类来源各有一个脚本兜住容易做错的那部分：

| 来源 | 用来回答 | 脚本 |
|---|---|---|
| 微信公众号文章 | 选题撞没撞车、别人的角度、对标账号 | `scripts/wechat_hits.py`：去重、认账号、按公开信号排账号 |
| GitHub | 最近什么项目在涨、某个项目的星数和来历 | `scripts/github_trending.py`：抓 Trending、核实仓库 |
| 官方博客和精选博客（RSS） | 厂商这段时间发了什么、一手出处 | `scripts/feeds.py` |
| Hacker News | 英文技术圈在争什么 | `scripts/hn_top.py` |
| Hugging Face | 热门论文、正在被下载的开源模型 | `scripts/hf_trending.py` |

`<skill>` 指本文件所在目录。

## 产物放哪

在写某篇文章时，放文章目录下的 `research/`：`research/<YYYY-MM-DD>-<主题>.md` 是报告，旁边的 `.hits.jsonl` 是原始命中记录（之后补搜可以接着往里加）。不属于某篇文章的调研（周报、月报、选题池），放发布仓库的 `~/code/skills/writing/media-publish/research/<主题>/<YYYY-MM>/`：报告叫 `<抓取日期>-<week|month|题目>.md`，同次抓取的脚本输出放旁边的 `raw-<抓取日期>/`，再在 `research/README.md` 的索引里加一行。其他情况问一句放哪。

## 一、公众号：选题调研和对标账号

### 1. 搜

用会话里的网页搜索工具（优先 parallel 的 `web_search`，一次调用放多条查询；不可用再用 tavily 等）。查询这样铺开，一个话题 4–8 条：

- 中文说法和英文原名各来一条：`Claude Code 代码评审`、`Claude Code code review`；
- 带上站点：`site:mp.weixin.qq.com <关键词>`；
- 换读者会用的叫法：「AI 写代码 评审」「vibe coding 质量」；
- 找转载信号：`<关键词> 本文来自微信公众号`（36 氪、虎嗅等转载页会写来源公众号）；
- 对标账号再加一条领域词：`AI编程 公众号`。

每条命中记一行 JSON 进 `.hits.jsonl`：`url`、`title`、`query`（哪条查询搜到的），能看到就带上 `excerpt`（前几百字）、`date`、`account`。搜索工具的原始返回（带 `results` 数组的 JSON）也可以整份存成文件直接喂给脚本，只是少了 `query`，「命中查询数」就会是 0。

不要绕开反爬：搜狗微信搜索不带会话 cookie 时返回空页，这是它在拦自动访问，别去伪造会话。微信文章页本身用网页抓取工具读就行。

### 2. 合并

```bash
python3 <skill>/scripts/wechat_hits.py <ART>/research/<主题>.hits.jsonl [--since 2026-09-01]
```

它输出两张表：去重后的文章（日期、公众号、标题、链接），和按公开信号排序的账号。账号名从文章开头的「原创 作者 账号 _日期_」里取（作者和账号常常不是一个名字），转载页记到来源公众号头上。认不出账号的排在最后，标「（未识别）」，需要时打开文章看。

一篇都没命中时脚本报错退出。这只说明关键词没搜到，**不能**写成「没人写过」；换说法再搜。

### 3. 读

挑最相关、最新的 3–5 篇用网页抓取工具读全文，每篇记一句：它的角度、用的例子、引了什么来源。选题调研的价值在这一步：只看标题判断不了别人写到了多深。

### 4. 关于「热门」

阅读数、粉丝数只在需要登录的付费平台上有，这里一律不用，也**不要估一个数写进报告**。能用的只有公开信号：同一话题下出现的篇数、被大平台转载、被几条不同查询搜到、最近有没有在更新。报告里写明「按公开信号判断，没有阅读数」。

## 二、GitHub：Trending 和项目核实

```bash
python3 <skill>/scripts/github_trending.py --since daily                       # 今天
python3 <skill>/scripts/github_trending.py --since weekly --match 'agent|llm|claude|mcp|skill'
python3 <skill>/scripts/github_trending.py --since weekly --language python --enrich
python3 <skill>/scripts/github_trending.py --repos mattpocock/skills stablyai/orca   # 核实具体仓库
```

- Trending 没有 API，脚本读公开页面；页面结构变了会报错退出，不会给你一张空表。
- `--match` 按名字和简介过滤；`--enrich` 和 `--repos` 走 `gh api`，补创建日期、最近提交、topics、主页（需要 `gh auth login`）。
- 总星和期间新增是两个数，引用时别混。所有数字都带抓取时间，文章里写成「截至 12 月 20 日约 35 万星」这种带日期的说法。
- Trending 上偶尔有和读者无关甚至不宜推荐的项目（成人内容、灰产工具），报告里直接略过。
- 写某个项目的文章时，开头要介绍作者和项目热度：用 `--repos` 核实星数和创建时间，再去作者的 GitHub 主页、个人站核对背景，别用记忆里的数字。

## 三、英文技术圈、官方发布和开源模型

做「这一周 / 这一个月 AI 有什么进展」这类趋势报告时，在公众号和 GitHub 之外再跑这三个：

```bash
python3 <skill>/scripts/feeds.py --days 7                       # OpenAI、Google DeepMind、Google AI、Mistral、HF 博客、Simon Willison、Latent Space、量子位
python3 <skill>/scripts/feeds.py --days 30 --match 'agent|model|gpt|gemini'
python3 <skill>/scripts/hn_top.py --days 7                      # ≥100 分的 AI 相关帖子
python3 <skill>/scripts/hn_top.py --days 30 --min-points 300
python3 <skill>/scripts/hf_trending.py papers --days 7          # Daily Papers 按赞排
python3 <skill>/scripts/hf_trending.py models                   # 当前热门模型（只有「现在」，没有时间窗）
```

- Anthropic 没有 RSS，用网页抓取工具读 `https://www.anthropic.com/news`；其他没进列表的厂商（Meta、DeepSeek、Qwen、MiniMax）同样直接读官网新闻页或 HF 模型卡。
- 某个 feed 抓不到时会列在「抓取失败」里，其他来源照常输出；报告里要写明这一项缺了，不能当作这家没发东西。
- HN 的分和评论数衡量的是「有多少人在争」，不代表内容对；争议帖（比如对某家公司的批评）要写清是谁的观点。
- 聚合站、日报站（AI 日报、news digest 一类）只能用来发现线索，结论要回到厂商原文或论文。

## 出处规则

报告里每一条进展都要带出处，出处分两层：

1. **条目出处**：这件事的链接，优先一手（厂商博客、论文、模型页、仓库）；只有二手来源时，标明「二手：<站名>」并写进「还没核实的」。
2. **来源出处**：这条是从哪个信息源发现的（公众号搜索 / GitHub Trending / 某个 feed / HN / HF）。报告末尾列「信息源」一节，写清每个来源的地址、抓取时间、时间窗，以及抓取失败的来源。

一条进展被多个来源同时捕捉到（比如厂商博客发布、HN 上千分、HF 模型登顶、公众号跟进），就把这几个来源都列上：跨来源同时出现，是判断「这件事真的重要」的最好公开信号。

## 报告模板

```markdown
# <主题> 调研（YYYY-MM-DD）

## 要回答的问题
- …

## 结论
三五句：这个题写的人多不多、主流角度是什么、我们可以从哪里切进去。

## 已有文章
| 日期 | 公众号 | 标题 | 角度一句话 |
（来自 wechat_hits.py，读过全文的补「角度」列）

## 对标账号
| 公众号 | 篇数 | 被转载到 | 最近一篇 | 为什么值得看 |
注：按公开信号排序，没有阅读数。

## GitHub 项目
| 仓库 | 总星（截至日期） | 期间新增 | 一句话 |

## 还没核实的
列出报告里用到、但还没从一手来源对过的数字和说法。

## 信息源
| 来源 | 地址 | 时间窗 | 抓取时间 | 备注（失败、缺项） |
```

趋势报告（一周 / 一个月）把「已有文章」「对标账号」换成按主题分组的进展，每条格式：`- 一句话进展 —— [一手出处](链接)；发现于：HN 2372 分 / HF 热门 / 量子位`。

「还没核实的」这节不能省：调研报告会被直接搬进文章，没核实的数字要在这里留痕，写文章时才知道要回头查。
