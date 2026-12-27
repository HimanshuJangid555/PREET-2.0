"""Live Process Monitor, Heavy-Load & Unusual Program Detector, and App/File Task Scanner."""

from __future__ import annotations

import os
import platform
import shutil
import signal
import subprocess
from pathlib import Path
from typing import Any, Dict, List

PROTECTED_PROCESS_NAMES = {
    "kernel_task",
    "launchd",
    "windowserver",
    "loginwindow",
    "finder",
    "dock",
    "systemuiserver",
    "coreaudiod",
    "bluetoothd",
    "mds",
    "mds_stores",
    "opendirectoryd",
    "securityd",
    "trustd",
    "distnoted",
    "init",
    "systemd",
    "csrss.exe",
    "wininit.exe",
    "lsass.exe",
    "services.exe",
    "smss.exe",
    "explorer.exe",
}

SUSPICIOUS_PATH_MARKERS = ("/tmp/", "/var/tmp/", "/private/tmp/", "/dev/shm/", "\\temp\\")


class ProcessMonitorService:
    """Scans running programs, heavy CPU/RAM consumers, unusual paths, and installed apps."""

    def __init__(self, high_cpu_threshold: float = 35.0, high_ram_mb_threshold: float = 650.0) -> None:
        self.high_cpu_threshold = high_cpu_threshold
        self.high_ram_mb_threshold = high_ram_mb_threshold
        self.self_pid = os.getpid()
        self.ignored_pids: set[int] = set()

    def ignore_pid(self, pid: int) -> None:
        self.ignored_pids.add(pid)

    @staticmethod
    def clean_preet_self_storage(storage_root: Path) -> Dict[str, Any]:
        """Safely trims PREET's own oversized logs and temp captures without touching user files."""
        freed_bytes = 0
        removed_files = 0
        logs_dir = storage_root / "logs"
        if logs_dir.exists():
            for f in logs_dir.glob("*.log*"):
                if f.is_file() and f.stat().st_size > 2 * 1024 * 1024:
                    freed_bytes += f.stat().st_size
                    f.write_text("", encoding="utf-8")
                    removed_files += 1
        tmp_dir = Path("/tmp")
        if tmp_dir.exists():
            for f in tmp_dir.glob("preet_capture_*.png"):
                if f.is_file():
                    freed_bytes += f.stat().st_size
                    f.unlink(missing_ok=True)
                    removed_files += 1
        return {
            "cleaned_files": removed_files,
            "freed_kb": round(freed_bytes / 1024.0, 2),
            "message": f"Sir, cleaned PREET temporary storage ({removed_files} item(s), {round(freed_bytes / 1024.0, 1)} KB freed).",
        }

    @staticmethod
    def _classify_process(name: str, cmd: str, cpu: float, ram_mb: float, pid: int, self_pid: int) -> Dict[str, Any]:
        low_name = name.lower()
        low_cmd = cmd.lower()
        protected = pid <= 1 or pid == self_pid or low_name in PROTECTED_PROCESS_NAMES or "preet" in low_cmd

        reasons: List[str] = []
        severity = "normal"

        if any(marker in low_cmd for marker in SUSPICIOUS_PATH_MARKERS):
            reasons.append("Running from temporary directory")
            severity = "unusual"

        if cpu >= 35.0:
            reasons.append(f"High CPU load ({cpu:.1f}%)")
            if severity == "normal":
                severity = "heavy"

        if ram_mb >= 650.0:
            reasons.append(f"High RAM usage ({ram_mb:.0f} MB)")
            if severity == "normal":
                severity = "heavy"

        return {
            "severity": severity,
            "reasons": reasons,
            "protected": protected,
        }

    def scan_running_processes(self, limit: int = 35) -> Dict[str, Any]:
        sys_name = platform.system()
        processes: List[Dict[str, Any]] = []

        if sys_name in {"Darwin", "Linux"}:
            try:
                out = subprocess.check_output(
                    ["ps", "-axo", "pid=,ppid=,%cpu=,rss=,user=,comm="],
                    text=True,
                    stderr=subprocess.DEVNULL,
                    timeout=4,
                )
                for line in out.splitlines():
                    parts = line.strip().split(None, 5)
                    if len(parts) < 6:
                        continue
                    try:
                        pid = int(parts[0])
                        ppid = int(parts[1])
                        cpu = float(parts[2])
                        rss_kb = float(parts[3])
                        user = parts[4]
                        cmd = parts[5]
                    except ValueError:
                        continue
                    ram_mb = round(rss_kb / 1024.0, 1)
                    name = Path(cmd).name or cmd
                    cls = self._classify_process(name, cmd, cpu, ram_mb, pid, self.self_pid)
                    if pid in self.ignored_pids:
                        cls["severity"] = "normal"
                        cls["reasons"] = ["Ignored by owner"]
                    processes.append(
                        {
                            "pid": pid,
                            "ppid": ppid,
                            "name": name,
                            "command": cmd,
                            "user": user,
                            "cpu_percent": round(cpu, 1),
                            "ram_mb": ram_mb,
                            "severity": cls["severity"],
                            "reasons": cls["reasons"],
                            "protected": cls["protected"],
                        }
                    )
            except Exception as exc:
                return {
                    "error": str(exc),
                    "total_scanned": 0,
                    "heavy_count": 0,
                    "unusual_count": 0,
                    "processes": [],
                    "heavy_processes": [],
                    "unusual_processes": [],
                }

        # Sort highest CPU + RAM first
        processes.sort(key=lambda p: (p["cpu_percent"], p["ram_mb"]), reverse=True)
        heavy = [p for p in processes if p["severity"] == "heavy"]
        unusual = [p for p in processes if p["severity"] == "unusual"]

        return {
            "total_scanned": len(processes),
            "heavy_count": len(heavy),
            "unusual_count": len(unusual),
            "heavy_processes": heavy[:15],
            "unusual_processes": unusual[:15],
            "processes": processes[:limit],
        }

    def scan_apps_and_tasks(self) -> Dict[str, Any]:
        """Lists installed desktop apps and maps active running apps/tasks honestly."""
        installed_apps: List[str] = []
        if platform.system() == "Darwin":
            for app_dir in (Path("/Applications"), Path.home() / "Applications"):
                if app_dir.exists():
                    for item in sorted(app_dir.iterdir()):
                        if item.suffix == ".app":
                            installed_apps.append(item.stem)

        proc_scan = self.scan_running_processes(limit=25)
        active_apps = []
        for p in proc_scan["processes"]:
            if ".app/Contents/" in p["command"]:
                app_name = p["command"].split(".app/Contents/")[0].split("/")[-1]
                active_apps.append(
                    {
                        "app": app_name,
                        "pid": p["pid"],
                        "cpu_percent": p["cpu_percent"],
                        "ram_mb": p["ram_mb"],
                        "status": p["severity"],
                    }
                )

        return {
            "installed_apps_count": len(installed_apps),
            "installed_apps": installed_apps[:40],
            "active_gui_apps": active_apps,
            "heavy_processes": proc_scan["heavy_processes"],
            "unusual_processes": proc_scan["unusual_processes"],
        }

    def stop_process(self, pid: int) -> Dict[str, Any]:
        """Safely terminates an owner-approved non-protected process and verifies exit."""
        if pid <= 1 or pid == self.self_pid:
            return {"stopped": False, "error_code": "PROTECTED_PID", "message": "Cannot stop critical system or PREET process."}

        scan = self.scan_running_processes(limit=300)
        target = next((p for p in scan["processes"] if p["pid"] == pid), None)
        if not target:
            return {"stopped": False, "error_code": "PID_NOT_FOUND", "message": f"Process PID {pid} is no longer running."}
        if target["protected"]:
            return {"stopped": False, "error_code": "PROTECTED_PROCESS", "message": f"'{target['name']}' is a protected OS process and cannot be killed."}

        try:
            os.kill(pid, signal.SIGTERM)
        except PermissionError:
            return {"stopped": False, "error_code": "OS_PERMISSION_DENIED", "message": f"OS denied permission to stop PID {pid} ({target['name']})."}
        except ProcessLookupError:
            return {"stopped": True, "verified": True, "message": f"Process {target['name']} (PID {pid}) already exited."}

        # Verify process termination
        try:
            os.kill(pid, 0)
            still_alive = True
        except OSError:
            still_alive = False

        return {
            "stopped": True,
            "verified": not still_alive,
            "pid": pid,
            "name": target["name"],
            "freed_ram_mb": target["ram_mb"],
            "message": f"Sent SIGTERM to {target['name']} (PID {pid}). "
            + ("Verified terminated." if not still_alive else "Process is shutting down."),
        }
