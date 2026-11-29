## v2.7.0 更新内容 (2026-11-29)

### 核心：信源雷达成为情报收集唯一主线
- 此前「按清单从上到下抓取」只对网站卡片子集成立：对话里 LLM 只能调用旧的 `run_chaoxing_scraper`/`run_wechat_scraper`，清单里的网站卡片根本不进情报收集，话术与执行不一致。
- 新增统一清单扫描引擎 `src/collectors/engine.py`：按检查清单 sort_order 遍历全部启用卡片，按类型分发到对应内核（超星 / 微信读书 / 通用网站抓取），一次完成采集→处理→合流→分析→生成日报→推送。`wechat`/`wechat_group` 卡作为公众号 targets 源由微信内核消费。
- 对话、定时任务、CLI（`main.py`）、`full_flow`/`scrape` 全部收敛到该引擎，删除四套并存、语义不一的旧编排。

### 破坏性变更（Agent 工具与 prompt）
- Agent 工具集从 17 个收敛为 8 个：新增单一主工具 `run_checklist_scan`，保留 `harvest_*` 登录续期辅助与 4 个信源卡片管理工具，**移除** `run_chaoxing_scraper`/`run_wechat_scraper`/`process_raw_data`/`refine_data_for_ai`/`parse_wechat_content`/`merge_all_intelligence`/`check_intelligence_memory`/`send_final_report`/`analyze_and_push_intelligence`/`harvest_wechat_session`。
- 两份 system prompt 合并为单一来源 `src/utils/agent_prompt.py`，删除「超星+微信」固定话术，改为「按清单扫描」。
- 超星/微信两张专用内核卡从「强制置顶、不可删」降级为清单内普通卡片：可排序、停用、撤下、删除；删除后不再自动补回。首次空库仍会补建默认两张。
- 平台字段新增 `generic`（网站信源）；仪表盘/日历的三色徽标与筛选、分析 prompt 的取值说明同步更新。

### 验证
- `py_compile` 通过；工具元数据与映射 8 项完全一致、prompt 无旧话术；引擎按当前 4 项清单（超星→微信→2 张网站卡）顺序分发正确。详见 [BUGFIX_LOG.md](./BUGFIX_LOG.md) 2026-11-29 条目。

## v2.6.0 更新内容 (2026-11-22)

> 本次为 v2.4.0 之后的累计发布，整合 v2.5.0 / v2.6.0 全部改动。

### 事件详情与可视化
- **事件卡片可点开看详情**：事件日历（CTF/情报）、情报仪表盘、CTF 时间表三处卡片点击弹出完整字段，新增公共组件 `EventDetailModal`。
- **侧边栏栏目撤下**：配置面板按钮制控制任意栏目显隐（配置面板自身禁止隐藏），持久化于 `web_ui.hidden_nav`。
- **日历图例筛选**：CTF/情报图例 hover 变红缩放、点击加删除线并隐藏对应打点与详情卡片，状态持久化于 `localStorage`。
- **平滑动画**：卡片拖入微信容器改为缩小飞入的「吸入」动画；弹窗/Toast/候选卡片统一入场与退场过渡，支持 `prefers-reduced-motion` 降级。
- 清理冗余的浏览器原生 tooltip（`title` 属性），仅保留图标按钮、状态灯、URL 等必要提示。

### WebSocket 可靠性
- 应用层心跳（20s ping / 8s pong 超时）+ 页面可见性变化时主动重连，修复网页挂后台后断连看不到 Agent 消息的问题。
- 后端按 session 缓存最近 500 条日志，断线重连自动回放（带 seq 去重）；会话 ID 由 `sessionStorage` 迁至 `localStorage`。

### 验证
- `py_compile`、`npm run build`、FastAPI TestClient（WS ping/pong 与断线回放）、临时实例 Web 实测均通过，详见 [BUGFIX_LOG.md](./BUGFIX_LOG.md)。

## v2.5.0 更新内容 (2026-11-20)

### 公众号管理整合进信源雷达
- 配置面板公众号区改为只读镜像 + 跳转入口，切断其对 `targets` 的写权限；历史 targets 幂等迁移为公众号卡片。

### 信源卡片交互体验
- 检查清单行可展开详情；微信容器可删除（卡片归位、同步 targets）；拖拽命中收紧为 `pointerWithin`；入容器公众号从仓库归位。

### 相关性判定与「再来一轮」
- 删除脚本词表相关性判定，改为 LLM 语义裁判，输出具体评审意见并回灌第二轮；新增达标徽标 + 改进方向 + 「补充说明再来一轮」闭环。

### 其他
- 删除微信容器不再弹原生 confirm；全前端 `alert/confirm/prompt` 归零。

### 验证
- 真实 API 两轮语义评审、Web 实测与 `py_compile` / `npm run build` 均通过，详见 [BUGFIX_LOG.md](./BUGFIX_LOG.md)。

## v2.4.0 更新内容 (2026-11-18)

### 核心：AIRA 发散扩展 —— AI 生成信源卡片，适配任意学校
- 从预设的「超星 + 微信」双信源，升级为学生可按需求定制的通用情报雷达。侧边栏新增「信源雷达」（`/source-cards`）。
- 学生在配置中描述需求（学校、专业、关注的竞赛类型），AI 自动发现信源并生成两类卡片：
  - **网站大卡片**：站点名、URL、列表 CSS 选择器、标题/链接/日期字段映射、稳定性说明；生成时做一次可达性 + 选择器命中验证，未验证的标记出来由用户决定。
  - **公众号小卡片**：公众号名称与推荐理由；可拖入微信容器合并成一组，统一注册进公众号检查目标。
- 卡片拖入「检查清单」后，Agent 每次扫描**按清单从上到下**依次抓取，不再局限于预设信源；清单支持拖拽排序、启用/停用。
- 对话与页面双入口共享同一套卡片存储（SQLite），在 Agent 对话里说「帮我找 XX 学校的竞赛信源」同样能生成与编排卡片。

### 破坏性变更（配置层）
- 新增 `profile` 配置段：学校名、助手显示名、探活关键词、简报标题、身份提示词模板。项目不再绑定某一所学校（默认通用模式，学校名留空）。
- **默认公众号列表清空**：升级后旧配置里的 5 个默认号会一次性清空，需从零通过信源卡片添加；用户自定义列表不受影响。
- Agent 路由名 `/agents/xidian/chat` 保留为兼容别名；展示名改为读取 `profile.assistant_display_name`。
- 前端新增依赖 `@dnd-kit/core`、`@dnd-kit/sortable`。

### 验证
- `py_compile` / `npm run build` / `tsc --noEmit` 通过；FastAPI TestClient 路由实测 200；通用抓取器与卡片存储均端到端实测通过。详见 [BUGFIX_LOG.md](./BUGFIX_LOG.md) 2026-11-18 条目。

## v2.3.0 更新内容 (2026-09-18)

### 核心增强：事件日期与获取日期分离

- 此前事件日历按消息**获取时间**（push_time）打点，导致「9-16 推送的 9-20 截止通知」被标在 9-16。现已彻底分离：
  - `push_time`（获取时间）仅用于审计统计；
  - `event_date`（事件发生日期）由 Agent 从正文解析得出，日历**只按此打点**；
  - **解析不出事件日期的通知不进入日历**（宁可漏不可错）。
- 多阶段事件支持**事件时间轴**：竞赛的报名截止/初赛/决赛、作业的开始/截止等多个时间点会被逐个识别，在仪表盘和日历详情中以「报名截止 9/25 23:59 → 初赛 10/1 → 决赛 10/15」的时间轴形式展示。
- **时间轴节点级日历打点**：报名/初赛/决赛等每个时间点会在各自日期的日历格上独立出现（琥珀点），点开当天可看到「📌 此日节点」标注；详情中的时间轴节点可直接点击跳转到对应日期（支持跨月）。同一事件同一天只显示一张卡片，不会因主日期与节点重合而重复。

### 新增：多模态识图（可选）

- 配置面板新增「多模态识图」开关：可填写独立的视觉模型 API（如 deepseek-vl、qwen-vl-max 等），开启后 Agent 会读取通知图片中的文字/日期/二维码内容辅助分析。
- 微信正文图片（data-src 懒加载）已自动保留。图片下载转 base64 喂给视觉模型，提取的文字追加到正文后送主分析 LLM。
- **安全降级**：未开启、无图片或调用失败时自动回退纯文本分析，绝不阻塞主流程。
- **健壮性**：时间轴数据全链路脏数据防御（异常节点不会导致分析失败或页面崩溃）；日历卡片统计口径修正、跨月跳转加载体验优化。多模态配置注意事项已写入配置页与 README（配置需重启后端生效、含图情报串行调用会增加分析耗时）。

### 验证

- `compileall` + `npm run build` 通过；DB 迁移/读写闭环、日历按 event_date 分组、多模态降级均实测通过。
- 详见 [BUGFIX_LOG.md](./BUGFIX_LOG.md) 2026-09-18 条目。

## v2.2.0 更新内容 (2026-09-17)

### 新功能：事件日历

- 侧边栏新增「事件日历」：月份网格视图，CTF 赛事青色打点、情报推送琥珀色打点，单击任意日期右侧即显示当天事件详情（赛事状态/时间/官网链接、情报分类/内容/链接）。后端新增 `GET /api/v1/calendar?month=YYYY-MM`，自动合并 CTF 缓存与推送记录，跨天赛事会展开到覆盖的每一天。

### 新功能：链接一目了然

- 超星通知与公众号文章的链接现在全链路贯穿：本体链接 + 正文内嵌链接（报名表单、附件、相关通知等，最多 10 个）会被自动提取，推送后直接以 🔗 链接 chip 展示在**情报仪表盘**和**事件日历**上（首个「原文」，其余「引用N」），不再需要翻原始消息找链接。
- 链接由采集层直接提取（微信正文 `<a>` 标签 + 全文 URL 扫描），不依赖 AI 复述，准确可靠；旧推送记录自动兼容显示原文链接。

### 修复：CTF 时间表终于有「进行中/近期结束」了

- 根因：CTFtime 上游改用「Sept.」这类带尾点的月份缩写，日期解析正则全部失配，所有赛事被标成 upcoming。已修复解析（去尾点 + 新增 data-start/end 属性解析 + UTC 时区统一），并支持旧缓存自动现场修复。
- 实测刷新后：进行中 1 / 近期结束 6 / 即将 45（修复前 running/recently_ended 恒为 0）。

### 优化：Agent 分析更省 token

- **当日分析缓存**：同一天内重复出现过的情报（同一 hash）不再重复送 AI 分析，直接复用本轮结论；全部命中时完全跳过 AI 调用，秒级完成。
- **垃圾条目一次判定永久排除**：AI 判定的垃圾消息现在会记入记忆库，下次自动排除、不再浪费 token 重新分析。两者叠加后重复内容基本不再进入 LLM 上下文。

### 修复：仪表盘下拉框暗色适配

- 平台下拉、日期选择器的系统弹层改为暗色渲染（`color-scheme: dark` + option 暗色兜底），不再出现白色弹层黑字割裂；筛选条件变化后自动刷新（300ms 防抖），无需每次手动点刷新。
- 详见 [BUGFIX_LOG.md](./BUGFIX_LOG.md) 2026-09-17 条目。

## v2.1.1 更新内容 (2026-09-16)

### 体验修复（重点）

- **后台不再被阻塞**：修复「CTF 拉取时所有页面卡死」。CTF 缓存刷新移入后台线程（与手动刷新同一套机制），列表接口立即返回缓存 + `refreshing` 标记，前端自动轮询新数据；Agent 对话的 LLM 调用同步移入线程池。此前刷新/模型响应期间整个后端的 API 与 WebSocket 会一起冻结数分钟。
- **WebSocket 跨页保活**：修复「Agent 对话换个页面就断」。WS 连接升级为应用级单例（新增 `frontend/src/api/websocket.ts`）：换页不断开、断线自动重连（指数退避）、日志缓冲 500 条换页回来可回放、会话 ID 持久化到 sessionStorage。
- **会话隔离**：Agent 历史按 `session_id` 独立存储，多窗口同时对话互不干扰。

### 安全修复

- **报告接口路径遍历**：`GET /api/v1/reports/{filename}` 可被 `..%5C` 反斜杠穿越读取 `.env`/凭证等任意文件，已加三重路径校验（basename 归一化 + 字符白名单 + realpath 目录确认）。
- **CORS 白名单**：由 `*` 改为可配置白名单（`.env` 的 `ALLOWED_ORIGINS`，默认本机 7860）。

### 稳定性修复

- Agent 工具调用新增 **15 轮上限**，超限强制收敛为文字总结，杜绝「扫码→重抓→仍失败」无限循环烧 token。
- `_trim_history` 改按完整轮次裁剪，不再产生孤儿 tool 消息导致后续 LLM 请求 400。
- `requirements.txt` 修正为 `uvicorn[standard]`（此前 WebSocket 库缺失，`/ws/logs` 无法握手）。
- 任务接口 `/task/{name}` 如实透传成功状态，不再恒报成功；WS 连接异常路径全量清理。
- CLI 与后端工具参数 JSON 容错、退出词误判防护；前端 `npm run build` 恢复通过。

### 其他

- 配置接口敏感字段脱敏、任务契约对齐 v2.1「失败不伪装成成功」原则（后端 + 前端联合修复）。
- 删除 v1 Gradio 旧版残留 `app_gradio_backup.py`（84KB 死代码）。
- 详见 [BUGFIX_LOG.md](./BUGFIX_LOG.md) 2026-09-16 条目。

## v2.0.0 更新内容 (2026-06-28)

### 架构重构：Gradio → FastAPI + React

**彻底告别 Gradio**，全面迁移至**前后端分离架构**：
- **后端**：FastAPI + WebSocket，RESTful API 设计，支持跨项目联动
- **前端**：React 18 + TypeScript + Tailwind CSS，暗色主题，五模块管理面板
- 端口：后端 8138 / 前端 7860，`start.bat` 一键启动两个独立窗口

### 多 Agent 架构

- **BaseAgent 抽象类 + AgentRegistry 注册机制**：支持动态加载多个 Agent，各 Agent 独立上下文、独立调度
- 每个 Agent 携带自己的 `system_prompt`、工具集、历史记录
- 为后续接入更多校园数据源（教务系统、图书系统等）奠定基础

### Agentic Loop 完整实现（核心修复）

- **while True 多轮循环**：LLM 返回 `tool_calls` 后自动执行工具，结果反馈回 LLM 继续推理
- **Token 计数**：累计显示每次对话的 Token 消耗，通过 WebSocket 实时推送
- **异常保护**：工具执行失败时捕获异常并反馈给 LLM，Agent 自行处理而不是直接崩溃
- **asyncio 兼容**：Playwright Sync API 在独立线程池执行，彻底解决 asyncio 事件循环冲突

### 去重体系重构（核心修复）

| 层级 | 修复前 | 修复后 |
|------|--------|--------|
| 指纹源 | MD5 基于 AI 生成的 `brief`（AI 理解变动即失效） | `raw_hash` 基于标题 + ID/链接，抓取阶段即生成 |
| 标题匹配 | 精确匹配（空格/换行/标点差异即漏判） | `clean_title()` 清洗 + SQLite LIKE 模糊匹配兜底 |
| 过期过滤 | 正则匹配日期（误杀"发布日期早但事件日期晚"的通知） | 保守过期过滤 + deadline 结构化比对（YYYY-MM-DD） |

### WebSocket 实时日志流

- Agent 执行全程通过 WebSocket 推送结构化日志（`info` / `tool` / `error` / `token`）
- 前端终端风格实时渲染，告别 Gradio Chatbot 的严重卡顿
- WebSocket 实例统一为全局单例，根治"连接注册在 A 实例，日志查找 B 实例"的致命 Bug

### 上下文滑窗清理

- Agent `history` 在 `while True` 循环中无限累积 → Token 滚雪球至 22891
- 新增 `_trim_history()`：每轮完成后只保留 `system_prompt` + 最近 3 轮对话

### 配置面板完善

- **恢复公众号列表管理 UI**：Gradio 迁移时遗漏的增删控件已补全（标签展示 + 添加/删除按钮）
- 导航栏顺序调整：仪表盘置顶，配置面板移至末尾
- 统计卡片仅保留在仪表盘，配置面板去除冗余统计

### 推送脚本

- **`push-to-github.bat`**：一键安全检查 → 变更预览 → 确认 → 提交 → 推送，支持手动输入版本号自动打 `git tag`
- **`start.bat`**：一键启动前后端双窗口，自动打开浏览器

---

## v1.1.0 更新内容

### 新特性
- **终端风格 Agent 对话 UI**：用 `gr.HTML` + 后台线程 + 队列轮询替代 `gr.Chatbot`，解决严重卡顿问题，实现 CMD 风格实时流式输出

### Bug 修复
- **工具返回值误判为失败**：所有工具函数返回 `None` 被判定为失败显示 ❌，现已修复判定逻辑并补充结构化返回值
- **企业微信显示假链接**：`pusher.py` 的 link 字段缺少 http 校验，LLM 填入的 ID（如 35）被渲染为 `[🔗详情](35)`，已加上 `startswith('http')` 校验
- **LLM 误填 ID 为链接**：`analyzer.py` system prompt 现已明确要求 link 字段不填 ID/数字
- **合流文件路径不对齐**：`analyzer.py` INPUT_FILE 已对齐为 `data/processed/full_intelligence_stream.json`
- **硬编码"截止"限制 LLM 表达**：移除 `pusher.py` 和 `analyzer.py` 中硬编码的"⏰截止"前缀和"📅常规动态"默认值，LLM 可自由描述时间属性

### 重构
- `Scraper.fetch_and_save` → 返回 `{"success": True, "count": N}`
- `WechatScraper.run_scraper_flow` → 返回 `{"success": True, "count": N}`
- `DataProcessor.run` → 返回 `{"success": True, "count": N, "unread": N}`
- `ContentExtractor.clean_and_refine` → 返回 `{"success": True, "count": N}`
- `WechatParser.run_parser` → 返回 `{"success": True, "count": N}`
- `FinalMerger.merge_intelligence` → 返回 `{"success": True, "count": N}`
- `run_analysis_flow` → 返回 `{"success": True/False, ...}` 替代 `True/False`
