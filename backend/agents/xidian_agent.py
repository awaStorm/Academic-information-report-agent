"""
backend/agents/xidian_agent.py - XidianAgent 适配层
继承 BaseAgent，适配原有 XidianAgent 逻辑，支持 WebSocket 日志推送
"""
import asyncio
import sys
import json
import os
from pathlib import Path
from typing import Dict, List, Any
import logging
from datetime import datetime

PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from dotenv import load_dotenv

load_dotenv()

from backend.core.base_agent import BaseAgent
from backend.ws.connection_manager import manager
from tools_config import TOOLS_METADATA, execute_tool
from src.utils.config_loader import CONFIG, get_display_name as cfg_display_name
from src.utils.agent_prompt import build_system_prompt
from src.utils.llm_client import (
    build_llm_client,
    call_with_retry,
    describe_llm_error,
    is_connection_error,
)

logger = logging.getLogger("backend.agent")


class XidianAgent(BaseAgent):
    """校园情报 Agent（适配 BaseAgent 接口；类名与 agent 名 xidian 保留为路由兼容别名）"""

    def __init__(self):
        api_key = os.getenv("LLM_API_KEY")
        base_url = os.getenv("LLM_BASE_URL")
        if not api_key:
            raise ValueError("LLM_API_KEY 未设置")

        # 统一客户端口径：默认绕开 Windows 系统代理（Clash 等节点抖动会以
        # SSL UNEXPECTED_EOF 打断整轮对话），详见 src/utils/llm_client.py
        self.client = build_llm_client(api_key, base_url)
        self.model = CONFIG.get("analysis", {}).get("model_name", "")
        self.temperature = CONFIG.get("analysis", {}).get("temperature", 0.1)
        self.max_tokens = CONFIG.get("analysis", {}).get("max_tokens", 20000)
        # session_id -> 消息历史（会话间相互隔离，避免多窗口/多用户上下文污染）
        self._histories: Dict[str, List] = {}
        # 工具调用轮次上限：防止 LLM 陷入「扫码→重抓→仍失败→再扫码」无限循环烧 token
        self.MAX_TOOL_ROUNDS = 15
        self._init_system_prompt()
        logger.info(f"✅ 校园情报 Agent 初始化完成，模型: {self.model}")

    def _init_system_prompt(self):
        self.system_prompt = {
            "role": "system",
            "content": (
                build_system_prompt()
            )
        }

    def _get_history(self, session_id: str) -> List:
        """获取指定会话的消息历史（首次访问时注入系统提示词）"""
        if session_id not in self._histories:
            self._histories[session_id] = [dict(self.system_prompt)]
        return self._histories[session_id]

    def _trim_history(self, session_id: str, max_rounds: int = 3):
        """
        裁剪历史记录，只保留 system_prompt + 最近 max_rounds 轮对话
        防止上下文滚雪球导致 Token 稀释和 Agent 失焦

        裁剪点必须落在 user 消息上：assistant(tool_calls) 与 role:"tool" 消息
        永远成对出现在同一轮内，从 user 消息边界切分可保证配对完整；
        若按消息条数截断，会产生孤儿 tool 消息，导致下一次 LLM 调用直接 400。
        """
        history = self._histories.get(session_id)
        if not history or len(history) <= 1:
            return

        rest = history[1:]  # 跳过 system_prompt

        def _role(m):
            return m.get("role") if isinstance(m, dict) else getattr(m, "role", None)

        user_indices = [i for i, m in enumerate(rest) if _role(m) == "user"]
        if len(user_indices) <= max_rounds:
            return  # 轮次未超限，无需裁剪

        cut = user_indices[-max_rounds]  # 保留最近 max_rounds 轮，从 user 消息处切分
        self._histories[session_id] = history[0:1] + rest[cut:]
        logger.info(
            f"🧹 上下文清理：session={session_id} 保留 system_prompt + 最近 "
            f"{max_rounds} 轮（共 {len(self._histories[session_id])} 条消息）"
        )

    def get_name(self) -> str:
        return "xidian"

    def get_display_name(self) -> str:
        return cfg_display_name()

    def get_description(self) -> str:
        return "负责校园情报采集、分析与推送，支持超星通知和微信公众号"

    def get_tools(self) -> List[Dict[str, Any]]:
        return TOOLS_METADATA

    async def chat(self, user_input: str, session_id: str = "default") -> Dict[str, Any]:
        """处理对话（支持多轮工具调用 Agentic Loop，会话间历史隔离）"""
        await self._send_log(session_id, "user", f"👤 {user_input}")

        current_time_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        timed_input = f"【当前系统时间：{current_time_str}】\n用户指令：{user_input}"
        history = self._get_history(session_id)
        history.append({"role": "user", "content": timed_input})

        # Token 累计统计
        total_tokens = {"prompt": 0, "completion": 0, "total": 0}
        tool_rounds = 0
        loop = asyncio.get_running_loop()

        def _on_llm_retry(attempt, total, delay, err):
            """连接类错误重试时把进度推给前端，避免界面像卡死一样"""
            logger.warning("LLM 请求失败（第 %d/%d 次），%.1fs 后重试：%s",
                           attempt, total, delay, str(err)[:160])
            try:
                asyncio.run_coroutine_threadsafe(
                    self._send_log(
                        session_id, "warn",
                        f"⚠️ LLM 请求失败（第 {attempt}/{total} 次），"
                        f"{delay:.0f}s 后自动重试：{str(err)[:100]}"),
                    loop)
            except Exception:
                pass

        while True:
            # LLM 请求是同步 SDK（一次可达数十秒），必须丢进线程池：
            # 否则等待模型响应期间整个后端的 HTTP/WebSocket 一起卡死。
            # call_with_retry：连接类错误（网络/代理节点抖动）自动指数退避重试，
            # 否则一次瞬时抖动就会把整轮对话打成 500。
            response = await asyncio.to_thread(
                call_with_retry,
                self.client.chat.completions.create,
                on_retry=_on_llm_retry,
                model=self.model,
                messages=history,
                tools=TOOLS_METADATA,
                tool_choice="auto",
                temperature=self.temperature,
                max_tokens=self.max_tokens,
            )

            # 累计 Token 用量
            if hasattr(response, "usage") and response.usage:
                total_tokens["prompt"] += response.usage.prompt_tokens
                total_tokens["completion"] += response.usage.completion_tokens
                total_tokens["total"] += response.usage.total_tokens
                await self._send_log(session_id, "token",
                    f"📊 Token: +{response.usage.total_tokens} (累计: {total_tokens['total']})")

            # 防御：API 可能返回非标准格式
            if not hasattr(response, "choices"):
                logger.error(f"LLM API 返回异常格式: {str(response)[:300]}")
                await self._send_log(session_id, "err", "❌ LLM API 返回异常")
                break

            response_msg = response.choices[0].message
            history.append(response_msg)

            # 推送文本回复
            if response_msg.content:
                await self._send_log(session_id, "agent", f"🤖 {response_msg.content}")

            # 检查是否需要调用工具
            if not response_msg.tool_calls:
                # 由 Agent 决策是否退出（仅短回复中的退出词才判定，避免报告正文含该词导致误退出）
                if (response_msg.content and len(response_msg.content) < 50
                        and any(word in response_msg.content for word in ["再见", "退出"])):
                    return {"success": True, "response": response_msg.content, "exit": True, "tokens": total_tokens}
                break

            # 工具调用轮次保护：超限后强制收敛为文字总结，防止无限循环烧 token
            tool_rounds += 1
            if tool_rounds > self.MAX_TOOL_ROUNDS:
                summary = await self._force_summarize(session_id, history, total_tokens)
                return {
                    "success": True,
                    "response": summary,
                    "tokens": total_tokens,
                    "hit_tool_limit": True,
                }

            # 执行工具调用
            for tool_call in response_msg.tool_calls:
                function_name = tool_call.function.name
                args_str = tool_call.function.arguments
                try:
                    args = json.loads(args_str) if args_str else {}
                except json.JSONDecodeError:
                    # LLM 偶发输出非法 JSON：不崩整轮对话，把错误作为工具结果喂回模型自行纠正
                    args = None

                if args is None:
                    await self._send_log(session_id, "err",
                        f"❌ 工具参数 JSON 解析失败 [{function_name}]，已将错误反馈给模型")
                    result = {"success": False, "error": f"工具参数不是合法 JSON: {str(args_str)[:200]}"}
                else:
                    await self._send_log(session_id, "tool",
                        f"🛠️ 调用工具: {function_name} | 参数: {json.dumps(args, ensure_ascii=False)}")
                    try:
                        # 所有工具（含 Playwright 同步 API）必须在线程池中执行，
                        # 避免 "Sync API inside the asyncio loop" 报错
                        result = await asyncio.to_thread(
                            execute_tool, function_name, **args
                        )
                    except Exception as tool_err:
                        logger.error(f"工具执行失败 [{function_name}]: {tool_err}", exc_info=True)
                        result = {"success": False, "error": str(tool_err)}
                        await self._send_log(session_id, "err", f"❌ 工具失败 [{function_name}]: {tool_err}")

                await self._send_log(session_id, "tool", f"✅ 工具完成: {function_name}")

                # 将工具执行结果反馈给 LLM
                history.append({
                    "tool_call_id": tool_call.id,
                    "role": "tool",
                    "name": function_name,
                    "content": json.dumps(result, ensure_ascii=False),
                })

        # 提取最终回复文本（history 中混合了 dict 和 ChatCompletionMessage 对象）
        final_content = ""
        for msg in reversed(history):
            role = msg.get("role") if isinstance(msg, dict) else getattr(msg, "role", None)
            content = msg.get("content") if isinstance(msg, dict) else getattr(msg, "content", None)
            if role == "assistant" and content:
                final_content = content
                break

        return {
            "success": True,
            "response": final_content,
            "tokens": total_tokens,
        }

    async def _force_summarize(self, session_id: str, history: List, total_tokens: Dict[str, int]) -> str:
        """达到工具轮次上限时：注入系统指令，请求一次不带工具的最终文字总结"""
        await self._send_log(session_id, "err",
            f"⚠️ 工具调用已达上限（{self.MAX_TOOL_ROUNDS} 轮），强制停止工具执行")
        history.append({
            "role": "user",
            "content": (
                f"[系统] 工具调用轮次已达上限（{self.MAX_TOOL_ROUNDS} 轮）。"
                "请立即基于以上已获取的信息直接输出文字总结；未完成的部分请明确说明原因与建议的后续操作。"
                "不要再尝试调用任何工具。"
            ),
        })
        response = await asyncio.to_thread(
            call_with_retry,
            self.client.chat.completions.create,
            model=self.model,
            messages=history,
            temperature=self.temperature,
            max_tokens=self.max_tokens,
        )
        if hasattr(response, "usage") and response.usage:
            total_tokens["prompt"] += response.usage.prompt_tokens
            total_tokens["completion"] += response.usage.completion_tokens
            total_tokens["total"] += response.usage.total_tokens
        summary = ""
        if hasattr(response, "choices") and response.choices:
            summary = response.choices[0].message.content or ""
        if not summary:
            summary = "工具调用已达上限且未能生成总结，请稍后重试。"
        history.append({"role": "assistant", "content": summary})
        await self._send_log(session_id, "agent", f"🤖 {summary}")
        return summary

    async def run_task(self, task_name: str, session_id: str = "default", **kwargs) -> Dict[str, Any]:
        """执行指定任务"""
        await self._send_log(session_id, "status", f"🔄 开始执行任务: {task_name}")

        try:
            if task_name == "full_flow":
                result = await self._run_full_flow(session_id)
            elif task_name == "scrape":
                result = await self._run_scrape(session_id)
            else:
                result = {"success": False, "message": f"未知任务: {task_name}"}

            # 任务结果如实回传：失败不得再被包装成「任务完成 + success=True」
            ok = bool(result.get("success")) if isinstance(result, dict) else bool(result)
            if ok:
                await self._send_log(session_id, "ok", f"✅ 任务完成: {task_name}")
            else:
                msg = (result.get("message") if isinstance(result, dict) else "") or ""
                await self._send_log(session_id, "err", f"⚠️ 任务未成功: {task_name} {msg}")
            return {"success": ok, "data": result}
        except Exception as e:
            # 网络层断连（网络/代理抖动/LLM 服务端瞬断）给出可读、可重试的提示，
            # 其余异常保留完整堆栈便于定位
            if is_connection_error(e):
                logger.error(f"任务执行失败（LLM 连接异常）: {e}")
                msg = describe_llm_error(e)
                err_type = "LLM_UNREACHABLE"
            else:
                logger.error(f"任务执行失败: {e}", exc_info=True)
                msg = str(e)
                err_type = "TASK_ERROR"
            await self._send_log(session_id, "err", f"❌ 任务失败: {msg}")
            return {"success": False, "error_type": err_type, "message": msg}

    async def _send_log(self, session_id: str, cls: str, html: str):
        """推送日志到 WebSocket（在线程池中安全调用）"""
        import asyncio
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                # 在运行中的事件循环，直接 await
                await manager.send_log(session_id, {"cls": cls, "html": html})
            else:
                # 没有运行中的循环，使用 run_coroutine_threadsafe
                asyncio.run_coroutine_threadsafe(
                    manager.send_log(session_id, {"cls": cls, "html": html}),
                    asyncio.get_event_loop()
                )
        except Exception as e:
            logger.warning(f"推送日志失败: {e}")

    async def _report_wechat_result(self, session_id: str, result):
        """
        如实上报微信采集结果。

        旧实现直接丢弃 run_scraper_flow 的返回值，导致「抓取失败」与「确实没有新文章」
        在界面上完全无法区分（静默断流）。这里按 error_type 分类上报，失败必须可见。
        """
        if not isinstance(result, dict):
            await self._send_log(session_id, "err", "❌ 微信采集返回格式异常，无法判定结果")
            return

        if result.get("success"):
            count = result.get("count", 0)
            if count:
                await self._send_log(session_id, "status", f"✅ 微信情报取回 {count} 篇")
            else:
                await self._send_log(
                    session_id, "status",
                    "ℹ️ " + (result.get("message") or "微信通道正常，本轮无新文章"))

            failed = result.get("failed_targets") or []
            if failed:
                detail = "、".join(
                    "%s(%s)" % (i.get("target"), i.get("status")) for i in failed[:5])
                await self._send_log(
                    session_id, "err",
                    f"⚠️ 其中 {len(failed)} 个公众号抓取失败: {detail}")
            return

        err = result.get("error_type") or "ERROR"
        msg = result.get("message") or "微信采集失败"
        if err in ("SESSION_EXPIRED", "AUTH"):
            await self._send_log(
                session_id, "err",
                f"❌ 微信登录态失效，需重新扫码登录（harvest_weread_session）: {msg}")
        elif err == "RATE_LIMITED":
            await self._send_log(
                session_id, "err",
                f"⚠️ 微信数据源限流，稍后重试即可、无需重新扫码: {msg}")
        else:
            await self._send_log(session_id, "err", f"❌ 微信采集失败({err}): {msg}")

    async def _run_full_flow(self, session_id: str):
        """执行完整流程（异步）：统一走信源雷达清单引擎。"""
        from src.collectors.engine import run_full_pipeline

        # 同步重活（Playwright 同步 API、requests 长抓取、LLM 分析）必须丢线程池，
        # 否则会卡死事件循环上的 WebSocket/HTTP；回调经 run_coroutine_threadsafe 投递回来。
        loop = asyncio.get_running_loop()

        def _progress_callback(current, total, msg):
            try:
                asyncio.run_coroutine_threadsafe(
                    self._send_log(session_id, "tool", f"📊 ({current}/{total}) {msg}"),
                    loop
                )
            except Exception:
                pass

        await self._send_log(session_id, "status", "📡 按信源雷达清单开始扫描...")
        result = await asyncio.to_thread(run_full_pipeline, progress_callback=_progress_callback)

        # 微信采集失败要可见，不能与「确实没有新文章」混为一谈
        scan = result.get("scan", {}) if isinstance(result, dict) else {}
        wx_result = scan.get("wechat")
        if isinstance(wx_result, dict) and wx_result.get("success") is False:
            await self._report_wechat_result(session_id, wx_result)

        self._trim_history(session_id, max_rounds=3)

        if isinstance(result, dict) and isinstance(wx_result, dict) and not wx_result.get("success"):
            result = dict(result)
            result["wechat_error"] = {
                "error_type": wx_result.get("error_type"),
                "message": wx_result.get("message"),
            }
        return result

    async def _run_scrape(self, session_id: str):
        """仅执行采集：统一走信源雷达清单引擎，不做处理/合流/分析。"""
        from src.collectors.engine import run_checklist_scan

        await self._send_log(session_id, "status", "📡 按信源雷达清单开始采集...")
        # 同步长任务放线程池，避免 Playwright Sync API 在事件循环线程报错
        result = await asyncio.to_thread(run_checklist_scan)

        wx_result = result.get("wechat")
        if isinstance(wx_result, dict):
            await self._report_wechat_result(session_id, wx_result)

        wx_ok = isinstance(wx_result, dict) and bool(wx_result.get("success"))
        return {
            "success": result.get("success", False),
            "message": result.get("message"),
            "wechat": wx_result,
            "cards": result.get("cards", []),
            "failed_cards": result.get("failed_cards", []),
        }
