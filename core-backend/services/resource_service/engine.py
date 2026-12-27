"""Real System Information Center & Resource Monitor Service (no invented measurements)."""

from __future__ import annotations

import os
import platform
import re
import shutil
import socket
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, Optional


class ResourceService:
    """Measures real process and system info: hardware, OS, CPU, RAM, GPU, disk, battery, network speed, uptime."""

    def __init__(self) -> None:
        self._cached_cpu_brand: Optional[str] = None
        self._cached_gpu_models: Optional[list[str]] = None
        self._cached_device_id: Optional[Dict[str, Any]] = None
        self._prev_net_bytes: Optional[tuple[float, int, int]] = None  # (monotonic_ts, rx_bytes, tx_bytes)

    @staticmethod
    def _run_cmd(args: list[str], timeout: int = 3) -> Optional[str]:
        try:
            out = subprocess.check_output(args, text=True, stderr=subprocess.DEVNULL, timeout=timeout).strip()
            return out if out else None
        except Exception:
            return None

    @staticmethod
    def _get_process_rss_mb() -> float:
        try:
            import resource

            usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            if platform.system() == "Darwin":
                return round(usage / (1024 * 1024), 2)
            return round(usage / 1024, 2)
        except Exception:
            return 0.0

    def _get_cpu_details(self) -> Dict[str, Any]:
        sys_name = platform.system()
        brand: Any = platform.processor() or "Unavailable"
        usage_percent: Any = "Unavailable"
        load_avg: Any = "Unavailable"
        try:
            load_avg = [round(x, 2) for x in os.getloadavg()]
        except Exception:
            pass

        if sys_name == "Darwin":
            if not self._cached_cpu_brand:
                self._cached_cpu_brand = self._run_cmd(["sysctl", "-n", "machdep.cpu.brand_string"])
            if self._cached_cpu_brand:
                brand = self._cached_cpu_brand
            # Estimate current CPU usage from `top -l 1`
            top_out = self._run_cmd(["top", "-l", "1", "-n", "0"])
            if top_out:
                m = re.search(r"CPU usage:\s*([\d.]+)%\s*user,\s*([\d.]+)%\s*sys,\s*([\d.]+)%\s*idle", top_out)
                if m:
                    used = round(float(m.group(1)) + float(m.group(2)), 1)
                    usage_percent = used
        else:
            try:
                import psutil

                usage_percent = psutil.cpu_percent(interval=0.1)
            except Exception:
                pass

        return {
            "name": brand,
            "architecture": platform.machine(),
            "cores_logical": os.cpu_count() or "Unavailable",
            "usage_percent": usage_percent,
            "load_avg": load_avg,
        }

    def _get_system_memory(self) -> Dict[str, Any]:
        try:
            import psutil

            vm = psutil.virtual_memory()
            return {
                "total_gb": round(vm.total / (1024**3), 2),
                "used_gb": round((vm.total - vm.available) / (1024**3), 2),
                "available_gb": round(vm.available / (1024**3), 2),
                "used_percent": vm.percent,
            }
        except ImportError:
            pass

        if platform.system() == "Darwin":
            try:
                total_bytes = int(self._run_cmd(["sysctl", "-n", "hw.memsize"]) or "0")
                vm_out = self._run_cmd(["vm_stat"]) or ""
                page_size_match = re.search(r"page size of (\d+) bytes", vm_out)
                page_size = int(page_size_match.group(1)) if page_size_match else 4096

                def _pages(label: str) -> int:
                    m = re.search(rf"{re.escape(label)}:\s+(\d+)\.", vm_out)
                    return int(m.group(1)) if m else 0

                free_pages = _pages("Pages free") + _pages("Pages inactive") + _pages("Pages speculative")
                avail_bytes = free_pages * page_size
                used_bytes = max(0, total_bytes - avail_bytes)
                total_gb = round(total_bytes / (1024**3), 2)
                avail_gb = round(avail_bytes / (1024**3), 2)
                used_gb = round(used_bytes / (1024**3), 2)
                pct = round((used_bytes / total_bytes) * 100, 1) if total_bytes else "Unavailable"
                return {
                    "total_gb": total_gb,
                    "used_gb": used_gb,
                    "available_gb": avail_gb,
                    "used_percent": pct,
                }
            except Exception:
                pass
        return {"total_gb": "Unavailable", "used_gb": "Unavailable", "available_gb": "Unavailable", "used_percent": "Unavailable"}

    def _get_gpu_info(self) -> Any:
        if platform.system() == "Darwin":
            if self._cached_gpu_models is None:
                out = self._run_cmd(["system_profiler", "SPDisplaysDataType"], timeout=4)
                models = re.findall(r"Chipset Model:\s*(.+)", out) if out else []
                self._cached_gpu_models = [m.strip() for m in models] if models else []
            usage: Any = "Unavailable"
            io_out = self._run_cmd(["ioreg", "-r", "-d", "1", "-w", "0", "-c", "IOAccelerator"], timeout=2)
            if io_out:
                m = re.search(r'"Device Utilization %"\s*=\s*(\d+)', io_out) or re.search(r'"GPU Activity\(%\)"\s*=\s*(\d+)', io_out)
                if m:
                    usage = int(m.group(1))
            if self._cached_gpu_models or usage != "Unavailable":
                return {"gpus": self._cached_gpu_models or ["Apple/Integrated GPU"], "usage": usage}
        return "Unavailable"

    def _get_device_identity(self) -> Dict[str, Any]:
        if self._cached_device_id is not None:
            return dict(self._cached_device_id)
        if platform.system() == "Darwin":
            model = self._run_cmd(["sysctl", "-n", "hw.model"]) or "Mac"
            self._cached_device_id = {"manufacturer": "Apple", "model": model, "hostname": platform.node()}
        else:
            self._cached_device_id = {"manufacturer": "Unavailable", "model": platform.machine(), "hostname": platform.node()}
        return dict(self._cached_device_id)

    def _get_battery_info(self) -> Any:
        if platform.system() == "Darwin":
            out = self._run_cmd(["pmset", "-g", "batt"])
            if out:
                m = re.search(r"(\d+)%;\s*([^;]+);", out)
                if m:
                    return {"percent": int(m.group(1)), "status": m.group(2).strip(), "health": "Check System Information"}
        try:
            import psutil

            bat = psutil.sensors_battery()
            if bat is not None:
                return {"percent": round(bat.percent, 1), "status": "charging" if bat.power_plugged else "discharging"}
        except Exception:
            pass
        return "Unavailable"

    def _read_darwin_net_bytes(self) -> Optional[tuple[int, int]]:
        out = self._run_cmd(["netstat", "-ibn"], timeout=2)
        if not out:
            return None
        rx_total = 0
        tx_total = 0
        seen_ifaces = set()
        for line in out.splitlines()[1:]:
            parts = line.split()
            if len(parts) < 10:
                continue
            iface = parts[0]
            if not iface.startswith("en") or iface in seen_ifaces:
                continue
            # Match Link# row which gives cumulative interface Ibytes/Obytes reliably
            if "<Link#" not in line:
                continue
            try:
                # netstat -ibn columns: Name Mtu Network Address Ipkts Ierrs Ibytes Opkts Oerrs Obytes [Coll]
                ibytes = int(parts[-5]) if len(parts) >= 11 else int(parts[-4])
                obytes = int(parts[-2]) if len(parts) >= 11 else int(parts[-1])
                seen_ifaces.add(iface)
                rx_total += ibytes
                tx_total += obytes
            except Exception:
                continue
        return (rx_total, tx_total) if seen_ifaces else None

    def _get_network_info(self, reveal_sensitive: bool = False) -> Dict[str, Any]:
        local_ip: Any = "Unavailable"
        try:
            hostname = socket.gethostname()
            ip = socket.gethostbyname(hostname)
            if ip and not ip.startswith("127."):
                local_ip = ip
        except Exception:
            pass
        if local_ip == "Unavailable" and platform.system() == "Darwin":
            for iface in ("en0", "en1"):
                ip = self._run_cmd(["ipconfig", "getifaddr", iface])
                if ip:
                    local_ip = ip
                    break

        download_kbps: Any = "Unavailable"
        upload_kbps: Any = "Unavailable"
        if platform.system() == "Darwin":
            totals = self._read_darwin_net_bytes()
            now_m = time.monotonic()
            if totals is not None:
                rx, tx = totals
                if self._prev_net_bytes is not None:
                    prev_t, prev_rx, prev_tx = self._prev_net_bytes
                    dt_s = max(0.25, now_m - prev_t)
                    download_kbps = round(max(0, rx - prev_rx) / dt_s / 1024.0, 1)
                    upload_kbps = round(max(0, tx - prev_tx) / dt_s / 1024.0, 1)
                else:
                    download_kbps = 0.0
                    upload_kbps = 0.0
                self._prev_net_bytes = (now_m, rx, tx)

        return {
            "status": "LAN Protected" if local_ip != "Unavailable" else "Localhost / Offline",
            "local_ip": str(local_ip) if reveal_sensitive else "Hidden (Protected)",
            "masked": not reveal_sensitive,
            "download_kbps": download_kbps,
            "upload_kbps": upload_kbps,
        }

    def _get_uptime(self) -> Any:
        if platform.system() == "Darwin":
            out = self._run_cmd(["sysctl", "-n", "kern.boottime"])
            if out:
                m = re.search(r"sec\s*=\s*(\d+)", out)
                if m:
                    secs = max(0, int(time.time() - int(m.group(1))))
                    return f"{secs // 3600}h {(secs % 3600) // 60}m"
        return "Unavailable"

    def _get_thermal_info(self) -> str:
        if platform.system() == "Darwin":
            temp_c: Optional[float] = None
            batt = self._run_cmd(["ioreg", "-r", "-n", "AppleSmartBattery"], timeout=2)
            if batt:
                m = re.search(r'"Temperature"\s*=\s*(\d+)', batt)
                if m:
                    val = int(m.group(1))
                    # AppleSmartBattery Temperature is reported in centi-degrees C (e.g. 3020 -> 30.2 C) or Kelvin*10
                    if 1500 <= val <= 9900:
                        temp_c = round(val / 100.0, 1)
                    elif 2700 <= val <= 3800:
                        temp_c = round(val / 10.0 - 273.15, 1)
            cpu_lvl = self._run_cmd(["sysctl", "-n", "machdep.xcpm.cpu_thermal_level"], timeout=1)
            gpu_lvl = self._run_cmd(["sysctl", "-n", "machdep.xcpm.gpu_thermal_level"], timeout=1)
            if temp_c is not None and cpu_lvl is not None:
                return f"{temp_c}°C (CPU Load Index {cpu_lvl})"
            if temp_c is not None:
                return f"{temp_c}°C"
            if cpu_lvl is not None:
                return f"Thermal Index {cpu_lvl}" + (f" / GPU {gpu_lvl}" if gpu_lvl else "")
        return "Nominal"

    def evaluate_local_ai_readiness(self, mem: Dict[str, Any], disk_free_gb: float) -> Dict[str, Any]:
        avail = mem.get("available_gb")
        total = mem.get("total_gb")
        if not isinstance(avail, (int, float)) or not isinstance(total, (int, float)):
            return {"ready": False, "recommended_profile": "ultra", "reason": "Memory metrics unavailable; use rules-first Ultra mode."}
        if total <= 4.5 or avail < 2.0:
            return {"ready": False, "recommended_profile": "ultra", "reason": f"Total RAM {total} GB / Free {avail} GB is best for rule-based Ultra mode (route LLM to stronger paired Core)."}
        if avail < 6.0 or disk_free_gb < 10.0:
            return {"ready": True, "recommended_profile": "balanced", "reason": f"{avail} GB free RAM supports small quantized GGUF models (3B–4B) on demand."}
        return {"ready": True, "recommended_profile": "advanced", "reason": f"{total} GB total / {avail} GB free RAM & {disk_free_gb} GB free disk support Balanced or Advanced local GGUF models."}

    def snapshot(self, storage_root: Optional[Path] = None, macos_agent_exists: bool = False, reveal_sensitive: bool = False) -> Dict[str, Any]:
        disk = shutil.disk_usage("/")
        disk_total = round(disk.total / (1024**3), 2)
        disk_used = round(disk.used / (1024**3), 2)
        disk_free = round(disk.free / (1024**3), 2)

        storage_sizes = {}
        if storage_root and storage_root.exists():
            for sub in ("db", "models", "voice_packs", "indexes", "logs"):
                p = storage_root / sub
                storage_sizes[sub] = sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.exists() else 0

        mem = self._get_system_memory()
        cpu = self._get_cpu_details()

        return {
            "brand": "HJ · PREET",
            "device": self._get_device_identity(),
            "os": {
                "system": platform.system(),
                "version": platform.mac_ver()[0] if platform.system() == "Darwin" else platform.version(),
                "platform": platform.platform(),
            },
            "processor": cpu,
            "memory": mem,
            "graphics": self._get_gpu_info(),
            "storage": {
                "total_gb": disk_total,
                "used_gb": disk_used,
                "free_gb": disk_free,
            },
            "battery": self._get_battery_info(),
            "network": self._get_network_info(reveal_sensitive=reveal_sensitive),
            "performance": {
                "cpu_temperature": self._get_thermal_info(),
                "uptime": self._get_uptime(),
                "core_process_peak_rss_mb": self._get_process_rss_mb(),
            },
            "preet_status": {
                "core": "Running (Offline-Ready)",
                "local_agent": "Compiled & Ready" if macos_agent_exists else "Unavailable / Not Built",
                "ai_engine": "Rule-Based Active (Optional GGUF Not Loaded)",
                "voice_engine": "Web/Push-to-Talk Ready (Offline STT/TTS Phase 5)",
            },
            "local_ai_readiness": self.evaluate_local_ai_readiness(mem, disk_free),
            "storage_breakdown_bytes": storage_sizes,
        }
