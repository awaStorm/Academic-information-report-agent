# tools_config.py
"""Agent 工具集：以信源雷达清单为唯一主线。

v2.7 收敛：
  - 采集/处理/合流/分析/推送合并为单一工具 run_checklist_scan（完整主线）
  - 保留 harvest_* 登录续期辅助（专用内核仍需登录态）
  - 保留 4 个信源卡片管理工具（雷达编排）
  - 移除旧版分散的 run_chaoxing_scraper / run_wechat_scraper / process_raw_data 等工具
"""
from src.collectors.sessions.session_harvester import SessionHarvester
from src.collectors.sessions.wechat_harvester import WechatHarvester
from src.collectors.sessions.weread_harvester import WereadHarvester
from src.collectors.engine import run_full_pipeline
from src.utils.card_discovery import (
    discover_source_cards, list_source_cards, add_card_to_checklist, remove_card,
)

# --- 第一部分：给 LLM 看的工具描述 (Metadata) ---
# 严格遵循 OpenAI/DeepSeek 的 Tool Calling 格式
TOOLS_METADATA = [
    {
        "type": "function",
        "function": {
            "name": "run_checklist_scan",
            "description": "【情报收集主工具】按「信源雷达」检查清单自上而下扫描全部启用的信源，一次完成：采集 → 处理精炼 → 多源合流 → AI 深度分析 → 生成日报并推送。覆盖清单里的超星内核、微信公众号内核（含容器中的公众号目标）与所有网站大卡片，顺序即清单顺序。用户说「开始扫描」「执行收集」「跑一遍情报」「生成今天的日报」「开始吧」等一切表示要跑情报流程的指令时，都调用本工具。它会如实返回每个信源的成功/失败与微信诊断；失败不要说成「没有新情报」。",
            "parameters": {"type": "object", "properties": {}, "required": []}
        }
    },
    {
        "type": "function",
        "function": {
            "name": "harvest_chaoxing_session",
            "description": "超星扫码登录辅助工具。当 run_checklist_scan 返回里超星信源失败且 error_type 为 AUTH_EXPIRED 或 SESSION_EXPIRED（凭证失效）时调用，需要人工扫码。扫码成功后请重新调用 run_checklist_scan。",
            "parameters": {"type": "object", "properties": {}, "required": []}
        }
    },
    {
        "type": "function",
        "function": {
            "name": "harvest_weread_session",
            "description": "微信读书登录凭证刷新工具（微信情报内核的数据源）。会**优先复用持久化档案里的登录态做静默续期，多数情况无需人工扫码**。当 run_checklist_scan 返回里微信信源失败且 error_type 为 SESSION_EXPIRED 或 AUTH 时调用（表示工具已自动静默续期仍未成功）；调用完成后**必须自动重新调用 run_checklist_scan**，不要等待用户再次输入。限流（RATE_LIMITED）时不要调用本工具。",
            "parameters": {"type": "object", "properties": {}, "required": []}
        }
    },
    {
        "type": "function",
        "function": {
            "name": "align_weread_browser_env",
            "description": "微信读书扫码环境的诊断与修复工具。用于处理「浏览器档案（configs/weread_profile）与 Playwright 自带 Chromium 版本不匹配」导致扫码窗口弹不出来的问题：症状是 harvest_weread_session 报错「版本错配」或「Target page, context or browser has been closed」。action=diagnose（默认）是**只读自检**；系统在启动浏览器时会自动对齐版本，多数情况下直接重试 harvest_weread_session 即可。只有当自检结论为 needs_rebuild 时，才在**征得用户明确同意后**用 action=rebuild 备份并重建档案——注意这会丢失登录态、必须重新扫码。",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["diagnose", "rebuild"],
                        "description": "diagnose=只读自检（默认，无副作用）；rebuild=备份并重建档案（破坏性：登录态失效，需重新扫码）"
                    }
                },
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "discover_source_cards",
            "description": "信源发现工具：根据学生的需求（如关注的学校、专业、想盯的竞赛类型）由 AI 推荐稳定的信源，并生成候选卡片——网站类大卡片（含抓取配置）与微信公众号小卡片。网站卡片会做一次可达性+选择器验证，未通过的标记为「未验证」。生成后不会自动加入检查清单，需要用户确认或在卡片工作台编排。当用户说'帮我找信源''适配XX学校''我想盯XX竞赛'时调用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "requirement": {
                        "type": "string",
                        "description": "学生的具体需求，如'我是XX大学计算机专业，想关注所有程序设计竞赛和保研通知'"
                    }
                },
                "required": ["requirement"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "list_source_cards",
            "description": "列出全部候选信源卡片与当前检查清单（顺序即扫描顺序）。当用户问'有哪些信源''检查清单里有什么'时调用。",
            "parameters": {"type": "object", "properties": {}, "required": []}
        }
    },
    {
        "type": "function",
        "function": {
            "name": "add_card_to_checklist",
            "description": "把一张候选卡片加入检查清单，加入后 Agent 每次扫描会按清单顺序自上而下抓取。微信相关卡片加入后会自动更新公众号检查目标。需要 card_id，可先用 list_source_cards 获取。",
            "parameters": {
                "type": "object",
                "properties": {
                    "card_id": {"type": "string", "description": "要加入清单的卡片 ID"}
                },
                "required": ["card_id"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "remove_card",
            "description": "删除一张候选卡片（同时从检查清单与微信容器引用中清理）。当用户说'删除某信源''移除某公众号卡片'时调用。需要 card_id，可先用 list_source_cards 获取。",
            "parameters": {
                "type": "object",
                "properties": {
                    "card_id": {"type": "string", "description": "要删除的卡片 ID"}
                },
                "required": ["card_id"]
            }
        }
    },
]

# --- 第二部分：给代码看的函数映射 (Dispatch Table) ---
# 这里的 key 必须与上面的 "name" 字段完全一致
TOOL_MAP = {
    "run_checklist_scan": lambda progress_callback=None: run_full_pipeline(progress_callback=progress_callback),
    "harvest_chaoxing_session": lambda: SessionHarvester().run_harvest(),
    "harvest_weread_session": lambda: WereadHarvester().run_harvest(),
    "align_weread_browser_env": lambda action="diagnose": _align_weread_browser_env(action),
    "discover_source_cards": lambda requirement: discover_source_cards(requirement),
    "list_source_cards": lambda: list_source_cards(),
    "add_card_to_checklist": lambda card_id: add_card_to_checklist(card_id),
    "remove_card": lambda card_id: remove_card(card_id),
}


def _align_weread_browser_env(action="diagnose"):
    """
    微信读书扫码环境的自检（diagnose，只读）与重建（rebuild，破坏性）。

    为什么需要：Playwright 的持久化档案与「它绑定的 Chromium 版本」强耦合，低版本
    Chromium 打开被高版本写过的档案会在启动瞬间 abort，Playwright 只报
    "Target page, context or browser has been closed"，从错误里完全看不出病因。
    启动浏览器时已内置自动对齐（挑本机更高版本的 chromium），本工具用于在
    自动对齐也做不到时，让 Agent/用户能拿到结论并选择「重建档案」。
    """
    if action == "rebuild":
        ok, message = WereadHarvester.rebuild_profile()
        return {
            "success": ok,
            "action": "rebuild",
            "message": message,
            "need_scan": True,
            "diagnose": WereadHarvester.diagnose_browser_env(),
        }

    info = WereadHarvester.diagnose_browser_env()
    next_step = {
        "ok": "版本一致，直接调用 harvest_weread_session 调起扫码窗口即可。",
        "auto_align": "系统会在启动浏览器时自动改用匹配的 Chromium，"
                      "直接调用 harvest_weread_session 即可（会保留登录态）。",
        "no_profile": "档案不存在，直接调用 harvest_weread_session 扫码即可（会自动创建）。",
        "needs_rebuild": "本机无法自动对齐。请先向用户说明两条路："
                         "① 升级 Playwright（pip install -U playwright 后重启后端）；"
                         "② 重建档案（登录态会失效、需重新扫码）。"
                         "仅在用户明确同意后才用 action=rebuild。",
        "unknown": "无法判定，直接尝试 harvest_weread_session；失败再排查。",
    }.get(info.get("status"), "直接尝试 harvest_weread_session。")
    return {
        "success": True,
        "action": "diagnose",
        "status": info.get("status"),
        "message": info.get("message"),
        "next_step": next_step,
        "detail": info,
    }


# 辅助函数：方便 Agent 执行器直接调用
def execute_tool(tool_name: str, **kwargs):
    """支持解包参数的执行器"""
    if tool_name in TOOL_MAP:
        return TOOL_MAP[tool_name](**kwargs)
    return {"success": False, "error": f"未找到名为 {tool_name} 的工具"}
