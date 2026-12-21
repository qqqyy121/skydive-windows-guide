"""Unofficial Windows helper. No arguments = read-only checks."""
import argparse
import ctypes
import multiprocessing as mp
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time
import winreg

import psutil

KEYS = ("HTTP_PROXY", "HTTPS_PROXY")
FAMILY = "OpenAI.Codex_2p2nqsd0c76g0"
ALIAS = Path(os.environ["LOCALAPPDATA"]) / "Microsoft" / "WindowsApps" / FAMILY / "chatgpt-desktop.exe"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def user_key(write=False):
    access = winreg.KEY_QUERY_VALUE | (winreg.KEY_SET_VALUE if write else 0)
    return winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, access)


def read(key, name):
    try:
        return winreg.QueryValueEx(key, name)
    except FileNotFoundError:
        return None


def absent(key):
    return all(read(key, name) is None for name in KEYS)


def cleanup(proxy, owned):
    # Never restore over a different value. Only remove entries this run claimed.
    with user_key(True) as key:
        for i, name in enumerate(KEYS):
            if owned[i] and read(key, name) == (proxy, winreg.REG_SZ):
                try:
                    winreg.DeleteValue(key, name)
                except FileNotFoundError:
                    pass
        return absent(key)


def watchdog(proxy, owned, ready, done):
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    with user_key(True) as key:
        if not absent(key):
            return
    ready.set()
    if not done.wait(6):
        cleanup(proxy, owned)


def temporary(proxy, launch):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.restype = ctypes.c_void_p
    kernel.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel.CreateMutexW(None, False, r"Local\SkydiveWindowsGuideLaunch")
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        require(ctypes.get_last_error() != 183, "另一次启动正在进行。")
        return guarded_launch(proxy, launch)
    finally:
        kernel.CloseHandle(handle)


def guarded_launch(proxy, launch):
    owned = mp.RawArray("b", len(KEYS))
    ready, done = mp.Event(), mp.Event()
    guard = mp.Process(target=watchdog, args=(proxy, owned, ready, done))
    guard.start()
    try:
        require(ready.wait(5), "还原保护未就绪，停止启动。")
        deadline = time.monotonic() + 4
        with user_key(True) as key:
            require(absent(key), "已有用户代理变量，停止启动。")
            for i, name in enumerate(KEYS):
                require(guard.is_alive() and time.monotonic() < deadline and read(key, name) is None,
                        "保护进程退出、超时或变量发生变化。")
                owned[i] = 1
                winreg.SetValueEx(key, name, 0, winreg.REG_SZ, proxy)
        return launch(deadline)
    finally:
        try:
            if any(owned):
                require(cleanup(proxy, owned), "变量发生变化，请核对用户环境变量。")
                print("已核实两项临时用户变量均不存在。")
            done.set()
        finally:
            guard.join(7)


def processes(name):
    for p in psutil.process_iter(["name"]):
        if (p.info["name"] or "").lower() == name:
            yield p


def clients():
    for p in processes("chatgpt.exe"):
        try:
            if any(arg.startswith("--type=") for arg in p.cmdline()):
                continue
            path = Path(p.exe())
            if path.parent.name.lower() == "app" and re.fullmatch(
                r"OpenAI\.Codex_[0-9.]+_(x64|arm64|x86)__2p2nqsd0c76g0", path.parents[1].name, re.I
            ):
                yield p
        except psutil.NoSuchProcess:
            continue


def ready_sky(p, parent):
    try:
        return (p.ppid() == parent.pid and p.is_running() and
                time.time() - p.create_time() >= 0.4 and
                any(c.name().lower() == "codex.exe" for c in p.children()))
    except psutil.Error:
        return False


def launch_alias(proxy, *args):
    env = os.environ.copy()
    env.update(HTTP_PROXY=proxy, HTTPS_PROXY=proxy, ALL_PROXY=proxy, NODE_USE_ENV_PROXY="1")
    env["NO_PROXY"] = ",".join(dict.fromkeys(
        ["localhost", "127.0.0.1", "::1"] + list(filter(None, env.get("NO_PROXY", "").split(",")))
    ))
    subprocess.Popen([str(ALIAS), *args], env=env, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def start_sky(proxy, parent, deadline):
    require(parent.is_running() and not list(processes("skydive.exe")), "进程状态已变化。")
    launch_alias(proxy, "--open-skydive")
    while time.monotonic() < deadline:
        for p in processes("skydive.exe"):
            if ready_sky(p, parent):
                return p
        time.sleep(0.04)
    raise RuntimeError("未在限时内确认常驻进程。请检查界面，勿重复启动。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", nargs="?", choices=["check", "client", "start"], default="check")
    parser.add_argument("--port", type=int, help="Trusted local HTTP proxy on 127.0.0.1")
    args = parser.parse_args()
    port = args.port
    if port is not None and not 1 <= port <= 65535:
        parser.error("port must be 1..65535")
    apps = list(clients())
    skies = list(processes("skydive.exe"))
    with user_key() as key:
        clear = absent(key)
    print(f"商店版主窗口进程数 {len(apps)} | Skydive 进程数 {len(skies)}")
    print(f"启动别名存在 {ALIAS.is_file()} | 用户代理变量均未设置 {clear}")
    tcp = psutil.net_connections("tcp")
    for p in skies:
        states = [c for c in tcp if c.pid == p.pid]
        print("Skydive 主进程 TCP 快照 | 等待 443 握手",
              sum(c.status == "SYN_SENT" and c.raddr.port == 443 for c in states if c.raddr))
        if port:
            print("该进程连到指定本地端口的已建立连接",
                  sum(c.status == "ESTABLISHED" and c.raddr == ("127.0.0.1", port) for c in states))
    listeners = {c.pid for c in tcp if c.status == "LISTEN" and c.laddr == ("127.0.0.1", port)}
    if port:
        print("指定回环端口有监听", bool(listeners))
    if args.mode == "check":
        return
    require(port and len(listeners) == 1 and None not in listeners, "请指定唯一监听在 127.0.0.1 的 HTTP 代理端口。")
    require(ALIAS.is_file() and clear and not skies, "请核对启动别名、用户变量并先退出 Skydive。")
    proxy = f"http://127.0.0.1:{port}"
    if args.mode == "client":
        require(not apps, "请先保存工作并从托盘退出 ChatGPT。")
    else:
        require(len(apps) == 1, "需要一个正在运行的商店版 ChatGPT 主进程。")
    owner = psutil.Process(next(iter(listeners)))
    print(f"代理 {proxy} | 监听程序 {owner.name()}。请确认该程序可信并支持 HTTP。")
    if args.mode == "start":
        print("将临时写入当前用户 HTTP_PROXY 和 HTTPS_PROXY，其他新程序也可能受到影响。")
    require(input("确认使用此代理请输入 YES > ").strip() == "YES", "已取消。")
    require(owner.is_running() and not list(processes("skydive.exe")), "进程状态已变化。")
    if args.mode == "client":
        require(not list(clients()), "客户端已经启动。")
        launch_alias(proxy)
        print("已请求启动 ChatGPT。请等待窗口就绪后再运行 start。")
    else:
        p = temporary(proxy, lambda deadline: start_sky(proxy, apps[0], deadline))
        time.sleep(1)
        require(p.is_running(), "Skydive 已退出，请查看客户端报错。")
        print("检测到常驻进程。请分别用文字和语音测试打开计算器。")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, psutil.Error, EOFError, KeyboardInterrupt) as exc:
        sys.exit(f"停止。{exc} 请按 README 核对用户变量。")
