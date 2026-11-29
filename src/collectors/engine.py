"""统一清单扫描引擎：信源雷达编排是情报收集的唯一主线。

按检查清单顺序（sort_order）遍历所有启用的卡片，按 type 分发到对应采集内核：
  - chaoxing      -> Scraper().fetch_and_save            产出 data_raw_notice.json
  - wechat_system -> WechatScraper().run_scraper_flow    产出 data_raw_wechat.json
  - website       -> generic_scraper.fetch_card          产出 data_generic_ready.json
  - wechat / wechat_group -> 不单独抓取，作为公众号 targets 源由 wechat_system 内核消费

所有采集仍复用既有内核与产物格式，下游处理器（WechatParser/DataProcessor/
ContentExtractor/FinalMerger）无需改动。本模块取代散落在 xidian_agent、定时任务、
CLI 里的硬编码「超星+微信」编排。
"""
import os
from typing import Any, Callable, Dict, List, Optional

from src.utils.card_schema import (
    CARD_TYPE_WEBSITE, CARD_TYPE_WECHAT, CARD_TYPE_WECHAT_GROUP,
    CARD_TYPE_CHAOXING, CARD_TYPE_WECHAT_SYSTEM,
)
from src.utils.source_store import list_checklist, sync_wechat_targets

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
RAW_NOTICE = os.path.join(BASE_DIR, "data", "raw", "data_raw_notice.json")
RAW_WECHAT = os.path.join(BASE_DIR, "data", "raw", "data_raw_wechat.json")
GENERIC_READY = os.path.join(BASE_DIR, "data", "processed", "data_generic_ready.json")

ProgressCB = Optional[Callable[[int, int, str], None]]


def _notify(cb: ProgressCB, current: int, total: int, msg: str) -> None:
    if cb:
        try:
            cb(current, total, msg)
        except Exception:
            pass


def _active_cards() -> List[Dict[str, Any]]:
    """按清单顺序返回启用的卡片（卡片自身 enabled 与清单 enabled 双重 gating）。"""
    return [
        item["card"] for item in list_checklist()
        if item["enabled"] and item["card"].get("enabled")
    ]


def _has_type(cards: List[Dict[str, Any]], card_type: str) -> bool:
    return any(c.get("type") == card_type for c in cards)


def _remove_if_exists(path: str) -> None:
    try:
        if os.path.exists(path):
            os.remove(path)
    except Exception:
        pass


def run_checklist_scan(progress_callback: ProgressCB = None) -> Dict[str, Any]:
    """按信源雷达清单顺序扫描全部信源，返回结构化诊断。

    只做「采集」阶段（各内核产出各自的原始/就绪 JSON），不调用处理链与合流，
    由调用方（Agent full_flow / 定时任务 / CLI）决定后续处理，职责单一。
    """
    # 公众号目标先同步：清单里启用的公众号卡/容器 children 写回 wechat.targets
    targets = sync_wechat_targets()

    cards = _active_cards()
    total = len(cards)
    results: List[Dict[str, Any]] = []
    wechat_result: Optional[Dict[str, Any]] = None

    # 三种采集内核的产物文件在对应卡片缺席时需清理，避免下游合入上一次的陈旧数据。
    if not _has_type(cards, CARD_TYPE_CHAOXING):
        _remove_if_exists(RAW_NOTICE)
    if not _has_type(cards, CARD_TYPE_WECHAT_SYSTEM):
        _remove_if_exists(RAW_WECHAT)
    if not _has_type(cards, CARD_TYPE_WEBSITE):
        _remove_if_exists(GENERIC_READY)

    website_items: List[dict] = []
    scanned = 0
    for card in cards:
        scanned += 1
        card_type = card.get("type")
        name = card.get("name", card.get("id", "?"))
        entry: Dict[str, Any] = {"card_id": card.get("id"), "name": name, "type": card_type}

        if card_type == CARD_TYPE_CHAOXING:
            _notify(progress_callback, scanned, total, f"采集超星通知：{name}")
            from src.collectors.scrapers.scraper import Scraper
            res = Scraper().fetch_and_save(progress_callback=progress_callback)
            entry.update({"success": bool(res.get("success")), "count": res.get("count", 0),
                          "error_type": res.get("error_type")})
            results.append(entry)

        elif card_type == CARD_TYPE_WECHAT_SYSTEM:
            _notify(progress_callback, scanned, total, f"采集微信公众号：{name}（{len(targets)} 个目标）")
            from src.collectors.scrapers.wechat_scraper import WechatScraper
            wechat_result = WechatScraper().run_scraper_flow(progress_callback=progress_callback)
            entry.update({"success": bool(wechat_result.get("success")),
                          "count": wechat_result.get("count", 0),
                          "error_type": wechat_result.get("error_type"),
                          "targets": len(targets)})
            results.append(entry)

        elif card_type == CARD_TYPE_WEBSITE:
            _notify(progress_callback, scanned, total, f"采集网站信源：{name}")
            from src.collectors.scrapers.generic_scraper import fetch_card
            res = fetch_card(card, progress_callback=progress_callback)
            website_items.extend(res.get("items", []))
            entry.update({"success": bool(res.get("success")), "count": res.get("count", 0)})
            results.append(entry)

        elif card_type in (CARD_TYPE_WECHAT, CARD_TYPE_WECHAT_GROUP):
            # 公众号卡/容器不单独产出条目，作为 wechat.targets 源在 wechat_system 阶段消费
            entry.update({"success": True, "count": 0, "role": "target_source"})
            results.append(entry)

        else:
            entry.update({"success": False, "count": 0, "error_type": "UNKNOWN_CARD_TYPE"})
            results.append(entry)

    # 网站卡片结果统一落盘（沿用 FinalMerger 读取的路径）
    if _has_type(cards, CARD_TYPE_WEBSITE):
        import json
        os.makedirs(os.path.dirname(GENERIC_READY), exist_ok=True)
        with open(GENERIC_READY, "w", encoding="utf-8") as f:
            json.dump(website_items, f, ensure_ascii=False, indent=4)

    failed = [r["name"] for r in results if not r.get("success")]
    any_success = any(r.get("success") and r.get("count", 0) > 0 for r in results)
    return {
        "success": any_success,
        "count": sum(r.get("count", 0) for r in results),
        "cards": results,
        "failed_cards": failed,
        "wechat": wechat_result,
        "wechat_targets": targets,
        "message": f"清单扫描完成：{total} 个信源，{len(failed)} 个失败",
    }


def run_full_pipeline(progress_callback: ProgressCB = None) -> Dict[str, Any]:
    """信源雷达完整主线：清单扫描 → 处理精炼 → 合流 → AI 分析 → 推送。

    这是对话 Agent 的单一入口工具 run_checklist_scan 的实际实现，也是定时任务、
    CLI、full_flow 共用的唯一编排。取代旧代码里散落的「超星+微信」硬编码流程。
    """
    scan = run_checklist_scan(progress_callback=progress_callback)
    if not scan.get("success"):
        return {**scan, "pipeline": "scan_failed", "message": "清单扫描未取得任何情报，跳过后续处理"}

    from src.processors.extractors.wechat_parser import WechatParser
    from src.processors.data_processor import DataProcessor
    from src.processors.extractors.content_extractor import ContentExtractor
    from src.processors.mergers.final_merger import FinalMerger
    from src.agent.analyzer import run_analysis_flow

    _notify(progress_callback, 0, 4, "处理与精炼情报...")
    WechatParser().run_parser(progress_callback=progress_callback)
    DataProcessor().run(progress_callback=progress_callback)
    ContentExtractor().clean_and_refine(progress_callback=progress_callback)
    _notify(progress_callback, 1, 4, "多源合流...")
    merge = FinalMerger().merge_intelligence(progress_callback=progress_callback)
    if not merge.get("success"):
        return {**scan, "pipeline": "merge_failed", "merge": merge,
                "message": "合流阶段无可用情报"}

    _notify(progress_callback, 2, 4, "AI 深度分析与推送...")
    result = run_analysis_flow(progress_callback=progress_callback)
    _notify(progress_callback, 4, 4, "完成")
    if isinstance(result, dict):
        return {**result, "pipeline": "done", "scan": scan, "merge": merge}
    return {"success": True, "pipeline": "done", "scan": scan, "merge": merge, "result": result}


if __name__ == "__main__":
    import json
    print(json.dumps(run_full_pipeline(), ensure_ascii=False, indent=2))
