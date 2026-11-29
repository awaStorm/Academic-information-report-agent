"""
main.py - CLI 入口（无前端环境运行完整流程）
支持通过命令行直接执行采集-分析-推送流程
"""
import os
import sys
import io
from datetime import datetime

# Windows 编码修复
if sys.platform.startswith('win'):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    sys.stdout.reconfigure(line_buffering=True)

# 将项目根目录加入路径
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, str(PROJECT_ROOT))

from dotenv import load_dotenv
load_dotenv()


def main():
    print(f"==========================================")
    from src.utils.config_loader import get_display_name
    print(f"🚀 {get_display_name()} 启动 | {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"==========================================")

    # v2.7：CLI 与对话/定时任务走同一条信源雷达主线。
    # 按清单顺序采集全部信源 → 处理精炼 → 合流 → AI 分析 → 推送，一次完成。
    print("\n📡 [信源雷达] 按检查清单扫描全部信源...")
    try:
        from src.collectors.engine import run_full_pipeline

        def _progress(current, total, msg):
            print(f"   📊 ({current}/{total}) {msg}")

        result = run_full_pipeline(progress_callback=_progress)
        scan = result.get("scan", {}) if isinstance(result, dict) else {}
        print(f"   清单扫描: {scan.get('message', '无')}")
        if scan.get("failed_cards"):
            print(f"   ⚠️ 失败信源: {', '.join(scan['failed_cards'])}")
        if result.get("success") and result.get("pushed", 0) > 0:
            print("✨ 情报 Agent 任务圆满执行完毕。")
        elif result.get("success"):
            print("⚠️ 流程已结束，但今日无新增核心情报需要推送。")
        else:
            print(f"❌ 流程未成功: {result.get('message', result.get('pipeline', '未知错误'))}")
    except Exception as e:
        print(f"❌ 执行发生致命错误: {e}")

    print(f"\n==========================================")
    print(f"🏁 任务调度结束 | {datetime.now().strftime('%H:%M:%S')}")
    print(f"==========================================")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n🛑 用户手动终止了程序。")
        sys.exit(0)
