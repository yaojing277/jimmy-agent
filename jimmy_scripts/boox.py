#!/usr/bin/env python3
"""BOOX 電子閱讀器（Go Color 7 Gen II）區網尋找與 ADB 連線工具。

裝置設定讀 ~/.config/boox_device.json（不進版控：這是 Public repo）：
    {"wifi_mac": "xx:xx:xx:xx:xx:xx", "last_ip": "192.168.0.x", "subnet": "192.168.0"}

⚠ wifi_mac 是 Android 對「這個 Wi-Fi 網路」產生的隨機 MAC，不是閱讀器「關於」頁的原廠 MAC。
  IP 可能變，所以一律以 MAC 找 IP，last_ip 只當第一個猜測。

指令：
    python3 boox.py find              # 找出目前 IP（必要時掃整個網段）
    python3 boox.py status            # IP、延遲、ADB 可用狀態
    python3 boox.py connect           # 連 ADB（5555 或無線偵錯 mDNS 埠）
    python3 boox.py pair <埠> <配對碼> # 無線偵錯首次配對（閱讀器畫面上的配對埠與 6 位數碼）

連上後即可用 adb -s <IP:埠> shell／push／exec-out screencap 等操作。
"""
import json
import re
import socket
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

CONFIG = Path.home() / ".config" / "boox_device.json"


def load_cfg():
    if not CONFIG.exists():
        sys.exit(f"找不到設定檔 {CONFIG}")
    return json.loads(CONFIG.read_text())


def save_cfg(cfg):
    CONFIG.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n")


def norm_mac(mac):
    """macOS arp 會省略前導零（2:75:d2…），統一成兩位數小寫。"""
    return ":".join(p.zfill(2) for p in mac.lower().split(":"))


def arp_table():
    out = subprocess.run(["arp", "-an"], capture_output=True, text=True).stdout
    table = {}
    for ip, mac in re.findall(r"\((\d+\.\d+\.\d+\.\d+)\) at ([0-9a-f:]+)", out):
        table[norm_mac(mac)] = ip
    return table


def ping(ip, timeout_ms=800):
    r = subprocess.run(["ping", "-c1", f"-W{timeout_ms}", ip], capture_output=True, text=True)
    m = re.search(r"time=([\d.]+) ms", r.stdout)
    return float(m.group(1)) if r.returncode == 0 and m else None


def find(cfg, verbose=True):
    """回傳 IP 或 None。順序：last_ip 喚醒 → ARP → 全網段掃描 → ARP。

    ⚠ ARP 表會留著離線裝置的舊紀錄，所以找到後一定再 ping 一次確認在線上。
    """
    mac = norm_mac(cfg["wifi_mac"])
    if cfg.get("last_ip"):
        ping(cfg["last_ip"])
    ip = arp_table().get(mac)
    if ip and ping(ip) is not None:
        return _remember(cfg, ip, verbose)
    if verbose:
        print(f"掃描 {cfg['subnet']}.1-254 …")
    with ThreadPoolExecutor(64) as ex:
        list(ex.map(lambda i: ping(f"{cfg['subnet']}.{i}", 500), range(1, 255)))
    ip = arp_table().get(mac)
    if ip and ping(ip) is not None:
        return _remember(cfg, ip, verbose)
    if verbose:
        print("找不到閱讀器：請確認它已喚醒且連上家用 Wi-Fi（電子紙休眠時 Wi-Fi 會斷）")
    return None


def _remember(cfg, ip, verbose):
    if ip != cfg.get("last_ip"):
        if verbose:
            print(f"IP 已變更：{cfg.get('last_ip')} → {ip}")
        cfg["last_ip"] = ip
        save_cfg(cfg)
    return ip


def port_open(ip, port, timeout=1.0):
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            return True
    except OSError:
        return False


def adb(*args, timeout=15):
    return subprocess.run(["adb", *args], capture_output=True, text=True, timeout=timeout)


def mdns_adb(ip):
    """回傳無線偵錯在 mDNS 廣播的 {服務型別: 埠}（只取此 IP）。"""
    out = adb("mdns", "services").stdout
    found = {}
    for line in out.splitlines():
        m = re.search(r"(_adb-tls-(?:connect|pairing))\._tcp\.?\s+(\d+\.\d+\.\d+\.\d+):(\d+)", line)
        if m and m.group(2) == ip:
            found[m.group(1)] = int(m.group(3))
    return found


def adb_target(ip):
    """回傳可 adb connect 的 'IP:埠'，沒有則 None。"""
    if port_open(ip, 5555):
        return f"{ip}:5555"
    port = mdns_adb(ip).get("_adb-tls-connect")
    return f"{ip}:{port}" if port else None


def cmd_status(cfg):
    ip = find(cfg)
    if not ip:
        return 1
    print(f"閱讀器 IP：{ip}（MAC {norm_mac(cfg['wifi_mac'])}）")
    print(f"延遲：{ping(ip)} ms")
    print(f"ADB 5555：{'開' if port_open(ip, 5555) else '關'}")
    md = mdns_adb(ip)
    print(f"無線偵錯 mDNS：{md or '未廣播（未開啟無線偵錯，或閱讀器休眠）'}")
    devs = [l.split()[0] for l in adb("devices").stdout.splitlines()[1:] if ip in l and "device" in l]
    print(f"已連線 ADB：{devs or '無'}")
    return 0


def cmd_connect(cfg):
    ip = find(cfg)
    if not ip:
        return 1
    target = adb_target(ip)
    if not target:
        print("閱讀器沒有開放 ADB。請在閱讀器上：設定 → 關於 → 連點版本號開啟開發者選項 →\n"
              "  開發者選項 → 開啟「無線偵錯」；首次需「使用配對碼配對裝置」，再執行\n"
              "  python3 boox.py pair <配對埠> <配對碼>")
        return 1
    r = adb("connect", target)
    ok = "connected" in r.stdout and "failed" not in r.stdout
    if not ok and port_open(ip, int(target.rsplit(":", 1)[1])):
        # 埠用 nc 連得上、adb 卻回 No route to host＝Mac 端 adb 背景服務卡住
        # （2026-12-12 實測：重啟服務即恢復，閱讀器端完全正常）→ 重啟一次再試
        print(f"adb 連線失敗（{(r.stdout + r.stderr).strip()}），但埠是通的 → 重啟 adb 背景服務再試")
        adb("kill-server")
        adb("start-server", timeout=30)
        r = adb("connect", target)
        ok = "connected" in r.stdout and "failed" not in r.stdout
    print((r.stdout + r.stderr).strip())
    if ok:
        model = adb("-s", target, "shell", "getprop", "ro.product.model").stdout.strip()
        print(f"裝置型號：{model}；之後用 adb -s {target} …")
    return 0 if ok else 1


def cmd_pair(cfg, port, code):
    ip = find(cfg)
    if not ip:
        return 1
    r = adb("pair", f"{ip}:{port}", code, timeout=30)
    print((r.stdout + r.stderr).strip())
    return 0 if "Successfully paired" in r.stdout else 1


def main():
    cfg = load_cfg()
    args = sys.argv[1:] or ["status"]
    if args[0] == "find":
        ip = find(cfg)
        print(ip or "")
        return 0 if ip else 1
    if args[0] == "status":
        return cmd_status(cfg)
    if args[0] == "connect":
        return cmd_connect(cfg)
    if args[0] == "pair" and len(args) == 3:
        return cmd_pair(cfg, args[1], args[2])
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
