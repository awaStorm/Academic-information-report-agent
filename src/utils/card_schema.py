"""信源卡片数据契约。

生成、校验、抓取、合流、前端 API 共用同一套字段定义，避免各处自由拼字段导致断层。
"""
from typing import Any, Dict, List, TypedDict

CARD_TYPE_WEBSITE = "website"
CARD_TYPE_WECHAT = "wechat"
CARD_TYPE_WECHAT_GROUP = "wechat_group"
# 专用内核信源：超星/微信读书采集内核，需登录态，无法用通用 CSS 抓取替代。
# v2.7 起它们是清单里的普通编排项——可排序、可停用、可删除，和网站卡一视同仁。
CARD_TYPE_CHAOXING = "chaoxing"
CARD_TYPE_WECHAT_SYSTEM = "wechat_system"
SYSTEM_CARD_TYPES = (CARD_TYPE_CHAOXING, CARD_TYPE_WECHAT_SYSTEM)
# 采集引擎按此分发：每个 type 映射到对应采集内核/适配器
KERNEL_BY_TYPE = {
    CARD_TYPE_CHAOXING: "chaoxing_scraper",
    CARD_TYPE_WECHAT_SYSTEM: "wechat_scraper",
    CARD_TYPE_WEBSITE: "generic_scraper",
}


class WebsiteCardConfig(TypedDict, total=False):
    url: str
    list_selector: str
    fields: Dict[str, str]          # title / link / date -> CSS 选择器
    pagination: Dict[str, Any]      # {"type": "none"|"url_template", "template": "..."}
    request_headers: Dict[str, str]


class WechatCardConfig(TypedDict, total=False):
    account: str                    # 公众号全名


class WechatGroupConfig(TypedDict, total=False):
    children: List[str]             # wechat 卡片 id 列表（拖入合并后写入）


class SourceCard(TypedDict):
    id: str
    type: str                       # website / wechat / wechat_group
    name: str
    enabled: bool
    config: Dict[str, Any]
    verified: bool
    note: str
    created_at: str


class ChecklistItem(TypedDict):
    card_id: str
    sort_order: int
    enabled: bool


def new_card(card_id: str, card_type: str, name: str, config: Dict[str, Any],
             verified: bool = False, note: str = "") -> SourceCard:
    """构造符合契约的卡片对象，补齐默认值。"""
    from datetime import datetime

    return SourceCard(
        id=card_id,
        type=card_type,
        name=name,
        enabled=True,
        config=config or {},
        verified=bool(verified),
        note=note or "",
        created_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    )


def is_valid_card_type(card_type: str) -> bool:
    return card_type in (
        CARD_TYPE_WEBSITE, CARD_TYPE_WECHAT, CARD_TYPE_WECHAT_GROUP,
        CARD_TYPE_CHAOXING, CARD_TYPE_WECHAT_SYSTEM,
    )


def is_system_card(card: Dict[str, Any]) -> bool:
    """是否为专用内核卡（超星/微信）。v2.7 起仅用于前端标识/图标，不再禁止删除或移出。"""
    return str(card.get("type", "")) in SYSTEM_CARD_TYPES
