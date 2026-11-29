"""AIRA 静默托盘启动器：用系统原生 pythonw.exe 运行，无终端窗口。

启动后端 uvicorn(8138) 与前端 vite(7860) 为无窗口子进程，系统托盘图标提供
「打开界面 / 打开 API 文档 / 查看日志 / 退出」右键菜单；退出时按进程树清理。

用法：
    双击 start-tray.vbs（完全无窗口，推荐）
    start-tray.bat / start.bat --tray  兼容入口
    python tray_launcher.py --check    仅检查依赖与端口，不起服务

注意：本脚本需由「系统原生 pythonw.exe」运行（start-tray.vbs 已处理）。
切勿用 venv\\Scripts\\pythonw.exe 直接跑——它是 launcher stub，会 re-exec
出控制台版 python.exe，带出一个无输出的终端窗口。
"""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV_DIR = ROOT / "venv"

# 系统原生 pythonw.exe（无 re-exec）；从 venv 的 pyvenv.cfg 读 home 定位。
def _system_pythonw() -> Path:
    cfg = VENV_DIR / "pyvenv.cfg"
    if cfg.exists():
        for line in cfg.read_text(encoding="utf-8", errors="replace").splitlines():
            key, _, val = line.partition("=")
            if key.strip().lower() == "home":
                candidate = Path(val.strip()) / "pythonw.exe"
                if candidate.exists():
                    return candidate
    # 回退：从 sys 里推断（若为 venv 则 base_prefix）
    base = getattr(sys, "base_prefix", sys.prefix)
    candidate = Path(base) / "pythonw.exe"
    return candidate if candidate.exists() else Path(sys.executable)

SYSTEM_PYTHONW = _system_pythonw()
VENV_PYTHON = VENV_DIR / "Scripts" / "python.exe"
VENV_SITE_PACKAGES = VENV_DIR / "Lib" / "site-packages"
FRONTEND_DIR = ROOT / "frontend"
VITE_JS = FRONTEND_DIR / "node_modules" / "vite" / "bin" / "vite.js"
LOG_DIR = ROOT / "logs"
BACKEND_LOG = LOG_DIR / "backend.log"
FRONTEND_LOG = LOG_DIR / "frontend.log"

BACKEND_PORT = 8138
FRONTEND_PORT = 7860
FRONTEND_URL = f"http://localhost:{FRONTEND_PORT}"
DOCS_URL = f"http://localhost:{BACKEND_PORT}/docs"

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PROC_FLAGS = CREATE_NO_WINDOW

_children: list[subprocess.Popen] = []
_icon = None
_log_handle = None


def _ensure_venv_site() -> None:
    """以系统 pythonw 运行时，把 venv 的 site-packages 加进 sys.path。"""
    if VENV_SITE_PACKAGES.exists():
        p = str(VENV_SITE_PACKAGES)
        if p not in sys.path:
            sys.path.insert(0, p)


def _log(msg: str) -> None:
    global _log_handle
    try:
        if _log_handle is None:
            LOG_DIR.mkdir(parents=True, exist_ok=True)
            _log_handle = (LOG_DIR / "tray_launcher.log").open("a", encoding="utf-8")
        _log_handle.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
        _log_handle.flush()
    except Exception:
        pass


def _port_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.6):
            return True
    except OSError:
        return False


def _wait_port(port: int, timeout: int = 60) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if _port_open(port):
            return True
        time.sleep(0.5)
    return False


def _spawn(name: str, cmd: list[str], cwd: Path, log_file: Path) -> subprocess.Popen | None:
    try:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        out = log_file.open("a", encoding="utf-8", errors="replace")
        proc = subprocess.Popen(
            cmd,
            cwd=str(cwd),
            creationflags=PROC_FLAGS,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=subprocess.STDOUT,
        )
        _children.append(proc)
        _log(f"started {name}: pid={proc.pid} cmd={' '.join(cmd)}")
        return proc
    except Exception as exc:
        _log(f"FAILED to start {name}: {exc}")
        return None


def start_services() -> None:
    if not VENV_PYTHON.exists():
        _log(f"venv python not found: {VENV_PYTHON}")
        return
    if not VITE_JS.exists():
        _log(f"vite not found: {VITE_JS}; run `npm install` in frontend/")
        return

    if _port_open(BACKEND_PORT):
        _log(f"backend port {BACKEND_PORT} already in use; skip spawning")
    else:
        _spawn(
            "backend",
            [str(VENV_PYTHON), "-m", "uvicorn", "backend.main:app",
             "--host", "0.0.0.0", "--port", str(BACKEND_PORT)],
            ROOT,
            BACKEND_LOG,
        )
        _wait_port(BACKEND_PORT, timeout=90)

    if _port_open(FRONTEND_PORT):
        _log(f"frontend port {FRONTEND_PORT} already in use; skip spawning")
    else:
        _spawn(
            "frontend",
            ["node", str(VITE_JS), "--host", "0.0.0.0", "--port", str(FRONTEND_PORT)],
            FRONTEND_DIR,
            FRONTEND_LOG,
        )
        _wait_port(FRONTEND_PORT, timeout=90)

    _log(f"services ready: backend={_port_open(BACKEND_PORT)} frontend={_port_open(FRONTEND_PORT)}")

    # 等前端真正监听后再打开浏览器（替代原先 bat 里的 netstat loop，无窗口）
    if _wait_port(FRONTEND_PORT, timeout=90):
        _open_browser()
        _log(f"browser opened: {FRONTEND_URL}")
    else:
        _log(f"frontend port {FRONTEND_PORT} not ready within timeout; browser not opened")


def _open_browser() -> None:
    """优先用 msedge 打开界面，失败则回退系统默认浏览器。"""
    edge_candidates = [
        Path(os.getenv("ProgramFiles(x86)", "")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        Path(os.getenv("ProgramFiles", "")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
    ]
    for edge in edge_candidates:
        if edge.exists():
            try:
                subprocess.Popen(
                    [str(edge), FRONTEND_URL],
                    creationflags=PROC_FLAGS,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                _log(f"browser opened via msedge: {edge}")
                return
            except Exception as exc:
                _log(f"msedge launch failed ({exc}); falling back to default browser")
            break
    try:
        webbrowser.open(FRONTEND_URL)
    except Exception as exc:
        _log(f"default browser launch failed: {exc}")


def stop_services() -> None:
    for proc in list(_children):
        if proc.poll() is None:
            try:
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                    creationflags=PROC_FLAGS,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=15,
                )
                _log(f"killed pid={proc.pid}")
            except Exception as exc:
                _log(f"kill pid={proc.pid} failed: {exc}")
                try:
                    proc.terminate()
                except Exception:
                    pass
    _children.clear()
    if _log_handle is not None:
        try:
            _log_handle.close()
        except Exception:
            pass


def _make_icon_image():
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((4, 4, 60, 60), radius=12, fill=(30, 41, 59, 255))
    draw.ellipse((18, 18, 46, 46), outline=(96, 165, 250, 255), width=4)
    draw.line((32, 32, 47, 21), fill=(96, 165, 250, 255), width=4)
    draw.ellipse((28, 28, 36, 36), fill=(248, 113, 113, 255))
    return img


def _on_open(icon, item):
    webbrowser.open(FRONTEND_URL)


def _on_docs(icon, item):
    webbrowser.open(DOCS_URL)


def _on_logs(icon, item):
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    os.startfile(str(LOG_DIR))


def _on_quit(icon, item):
    _log("quit requested from tray menu")
    stop_services()
    icon.stop()


def _build_menu():
    import pystray

    return pystray.Menu(
        pystray.MenuItem("打开界面", _on_open, default=True),
        pystray.MenuItem("打开 API 文档", _on_docs),
        pystray.MenuItem("查看日志文件", _on_logs),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("退出（同时关闭前后端）", _on_quit),
    )


def _check() -> int:
    print(f"system pythonw: {SYSTEM_PYTHONW} ({'OK' if SYSTEM_PYTHONW.exists() else 'MISSING'})")
    print(f"venv python:    {'OK' if VENV_PYTHON.exists() else 'MISSING'} ({VENV_PYTHON})")
    print(f"vite.js:        {'OK' if VITE_JS.exists() else 'MISSING'} ({VITE_JS})")
    try:
        import pystray  # noqa: F401
        print("pystray:        OK")
    except ImportError as exc:
        print(f"pystray:        MISSING ({exc})")
    try:
        from PIL import Image  # noqa: F401
        print("Pillow:         OK")
    except ImportError as exc:
        print(f"Pillow:         MISSING ({exc})")
    print(f"backend :{BACKEND_PORT}: {'LISTENING' if _port_open(BACKEND_PORT) else 'idle'}")
    print(f"frontend :{FRONTEND_PORT}: {'LISTENING' if _port_open(FRONTEND_PORT) else 'idle'}")
    return 0


def main() -> int:
    _ensure_venv_site()
    if "--check" in sys.argv:
        return _check()
    try:
        import pystray  # noqa: F401
    except ImportError as exc:
        _log(f"pystray missing: {exc}")
        return 1

    global _icon
    import pystray

    _icon = pystray.Icon(
        "AIRA",
        _make_icon_image(),
        "AIRA 校园情报 Agent",
        _build_menu(),
    )
    _log(f"tray launcher starting (pythonw={SYSTEM_PYTHONW})")
    start_services()
    _icon.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
