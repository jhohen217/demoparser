#!/usr/bin/env python3
"""Prepare one owned-process, SourceTV-only current-build Deagle control.

Default invocation is a read-only plan. ``--execute`` is intentionally separate
and requires a new C: output directory. It launches only the pinned CS2 path,
records a short human-T ``give weapon_deagle`` control, quits normally, and
retains full process/listener census plus fenced NetCon replies. Phoenix model,
recorded CDEagle/subclass, active-handle continuity, and public-tick pose are
explicitly left pending offline SourceTV qualification; the script never
assumes a model or RTTI class.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable


GAME_ROOT = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Counter-Strike Global Offensive\game")
CS2_EXE = GAME_ROOT / "bin" / "win64" / "cs2.exe"
GAME_CSGO = GAME_ROOT / "csgo"
EXPECTED_EXE_SHA256 = "BB25389A10B381B0B50C984087F34E6B30F2919108751A0FDD97CF0DFC142C7B"
SCHEMA = "current14188-deagle-control.v1"
MAX_NETCON_BYTES = 2 * 1024 * 1024


class ControlError(RuntimeError):
    pass


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def _powershell_snapshot() -> dict[str, Any]:
    """Read all process identities and TCP listeners. This never controls a process."""
    script = r'''
$ErrorActionPreference = 'Stop'
$p = @(Get-CimInstance Win32_Process | ForEach-Object {
  [pscustomobject]@{ pid=[int]$_.ProcessId; ppid=[int]$_.ParentProcessId;
    name=[string]$_.Name; path=[string]$_.ExecutablePath;
    created=if ($_.CreationDate) { $_.CreationDate.ToUniversalTime().ToString('o') } else { '' };
    command=[string]$_.CommandLine }
})
$l = @(Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | ForEach-Object {
  [pscustomobject]@{ address=[string]$_.LocalAddress; port=[int]$_.LocalPort;
    pid=[int]$_.OwningProcess }
})
[pscustomobject]@{ processes=$p; listeners=$l } | ConvertTo-Json -Depth 5 -Compress
'''
    cp = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                        capture_output=True, text=True, timeout=20, check=False)
    if cp.returncode != 0:
        raise ControlError(f"read-only host census failed: {cp.stderr.strip()[:500]}")
    try:
        result = json.loads(cp.stdout)
    except json.JSONDecodeError as exc:
        raise ControlError("read-only host census returned malformed JSON") from exc
    if not isinstance(result, dict) or not isinstance(result.get("processes"), list) or not isinstance(result.get("listeners"), list):
        raise ControlError("read-only host census omitted process/listener arrays")
    return result


def _hash_and_validate_exe(path: Path, expected: str = EXPECTED_EXE_SHA256) -> None:
    if not path.is_absolute() or not path.is_file():
        raise ControlError("pinned current CS2 executable is missing or not absolute")
    if path.resolve() != CS2_EXE.resolve():
        raise ControlError("refusing an executable path other than the pinned current CS2 path")
    if sha256_file(path) != expected:
        raise ControlError("current CS2 executable SHA256 changed")


def choose_port(snapshot: dict[str, Any], low: int = 31441, high: int = 31540) -> int:
    occupied = {int(row["port"]) for row in snapshot["listeners"] if isinstance(row, dict) and "port" in row}
    for port in range(low, high + 1):
        if port in occupied:
            continue
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                sock.bind(("127.0.0.1", port))
                return port
        except OSError:
            continue
    raise ControlError("no unoccupied loopback NetCon port in the assigned range")


def preflight(snapshot: dict[str, Any], port: int) -> None:
    procs = snapshot.get("processes")
    listeners = snapshot.get("listeners")
    if not isinstance(procs, list) or not isinstance(listeners, list):
        raise ControlError("incomplete host census")
    existing = [p for p in procs if isinstance(p, dict) and str(p.get("name", "")).lower() == "cs2.exe"]
    if existing:
        raise ControlError("refusing to launch while any CS2 process exists")
    if any(isinstance(x, dict) and int(x.get("port", -1)) == port for x in listeners):
        raise ControlError("requested NetCon port is already listening")


def verify_owned(snapshot: dict[str, Any], pid: int, exe: Path, creation: str, port: int) -> None:
    cs2_rows = [p for p in snapshot.get("processes", []) if isinstance(p, dict) and
                str(p.get("name", "")).lower() == "cs2.exe"]
    if len(cs2_rows) != 1 or cs2_rows[0].get("pid") != pid:
        raise ControlError("owned process is not the sole current CS2 process")
    rows = [p for p in snapshot.get("processes", []) if isinstance(p, dict) and p.get("pid") == pid]
    if len(rows) != 1:
        raise ControlError("owned CS2 process is absent or duplicated")
    row = rows[0]
    if (Path(str(row.get("path", ""))).resolve() != exe.resolve() or
            row.get("created") != creation or str(row.get("name", "")).lower() != "cs2.exe" or
            f"-netconport {port}" not in str(row.get("command", "")).lower()):
        raise ControlError("CS2 executable/start identity/NetCon argument no longer matches owner receipt")
    ports = [l for l in snapshot.get("listeners", []) if isinstance(l, dict) and l.get("port") == port]
    if len(ports) != 1 or ports[0].get("pid") != pid:
        raise ControlError("NetCon listener is not uniquely owned by the launched CS2 PID")


def verify_process_identity(snapshot: dict[str, Any], pid: int, exe: Path, creation: str, port: int) -> None:
    rows = [p for p in snapshot.get("processes", []) if isinstance(p, dict) and p.get("pid") == pid]
    if len(rows) != 1:
        raise ControlError("owned CS2 process is absent or duplicated")
    row = rows[0]
    if (Path(str(row.get("path", ""))).resolve() != exe.resolve() or
            row.get("created") != creation or str(row.get("name", "")).lower() != "cs2.exe" or
            f"-netconport {port}" not in str(row.get("command", "")).lower()):
        raise ControlError("CS2 executable/start identity/NetCon argument no longer matches owner receipt")


def _fenced_netcon(port: int, command: str, raw_path: Path, *, connect_s: float = 3.0,
                   fence_s: float = 8.0) -> str:
    if "\n" in command or "\r" in command or not command.strip():
        raise ValueError("NetCon command must be one nonempty line")
    nonce = secrets.token_hex(16)
    begin, end = f"AG2DEAGLE_BEGIN_{nonce}", f"AG2DEAGLE_END_{nonce}"
    deadline = time.monotonic() + fence_s
    seen_begin = seen_end = False
    pending = b""
    total = bytearray()
    with raw_path.open("xb") as raw:
        with socket.create_connection(("127.0.0.1", port), timeout=connect_s) as sock:
            sock.settimeout(0.2)
            for line in (f"echo {begin}", command, f"echo {end}"):
                sock.sendall(line.encode("utf-8") + b"\n")
            while time.monotonic() < deadline:
                try:
                    data = sock.recv(65536)
                except socket.timeout:
                    continue
                if not data:
                    break
                if len(total) + len(data) > MAX_NETCON_BYTES:
                    raise ControlError("NetCon reply exceeded 2 MiB")
                total.extend(data)
                raw.write(data)
                raw.flush()
                pending += data
                while b"\n" in pending:
                    line, pending = pending.split(b"\n", 1)
                    line = line.rstrip(b"\r").decode("utf-8", "replace")
                    if line == begin:
                        if seen_begin or seen_end:
                            raise ControlError("NetCon BEGIN fence duplicated/reordered")
                        seen_begin = True
                    if line == end:
                        if not seen_begin or seen_end:
                            raise ControlError("NetCon END fence duplicated/reordered")
                        seen_end = True
                if seen_end:
                    return bytes(total).decode("utf-8", "replace")
    raise ControlError("NetCon response did not contain a complete fence")


@dataclass
class Config:
    exe: Path
    out: Path
    port: int | None = None
    map_name: str = "de_nuke"
    record_seconds: float = 3.0
    ready_seconds: float = 180.0
    close_seconds: float = 90.0


class DeagleControl:
    """Injectable production flow: only launcher is Popen; cleanup is normal `quit`."""
    def __init__(self, config: Config, *, snapshot: Callable[[], dict[str, Any]] = _powershell_snapshot,
                 popen: Callable[..., Any] = subprocess.Popen,
                 net: Callable[..., str] = _fenced_netcon,
                 sleep: Callable[[float], None] = time.sleep,
                 monotonic: Callable[[], float] = time.monotonic):
        self.cfg = config
        self.snapshot = snapshot
        self.popen = popen
        self.net = net
        self.sleep = sleep
        self.monotonic = monotonic
        self.proc = None
        self.creation = None
        self.port = None
        self.recording = False
        self.result: dict[str, Any] = {"schema": SCHEMA, "status": "not_started", "native_validation": "pending"}

    def _save(self) -> None:
        path = self.cfg.out / "result.json"
        path.write_text(json.dumps(self.result, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    def _owned(self) -> dict[str, Any]:
        current = self.snapshot()
        verify_owned(current, self.proc.pid, self.cfg.exe, self.creation, self.port)
        return current

    def _send(self, command: str, name: str, wait: float = 0.0) -> str:
        self._owned()
        raw = self.cfg.out / "netcon" / f"{name}.txt"
        reply = self.net(self.port, command, raw)
        self.result.setdefault("commands", []).append({"name": name, "command": command,
                                                      "raw": str(raw), "raw_sha256": sha256_file(raw),
                                                      "reply_bytes": len(reply.encode("utf-8"))})
        if wait:
            self.sleep(wait)
        self._save()
        return reply

    def _wait_map(self) -> None:
        deadline = self.monotonic() + self.cfg.ready_seconds
        while self.monotonic() < deadline:
            reply = self._send("status", f"status-{len(self.result.get('commands', [])):03d}")
            if self.cfg.map_name in reply:
                return
            self.sleep(2.0)
        raise ControlError("map readiness was not observed before deadline")

    def run(self) -> dict[str, Any]:
        if not self.cfg.out.is_absolute() or self.cfg.out.drive.lower() != "c:":
            raise ControlError("output directory must be absolute on C:")
        if self.cfg.out.exists():
            raise ControlError("output path must be create-new")
        if self.cfg.map_name != "de_nuke":
            raise ControlError("only the reviewed de_nuke control map is admitted")
        if not (0.1 <= self.cfg.record_seconds <= 10):
            raise ControlError("record duration outside the bounded control window")
        _hash_and_validate_exe(self.cfg.exe)
        self.cfg.out.mkdir(parents=True, exist_ok=False)
        (self.cfg.out / "netcon").mkdir()
        try:
            before = self.snapshot()
            self.result["host_before"] = before
            self._save()
            port = self.cfg.port if self.cfg.port is not None else choose_port(before)
            preflight(before, port)
            self.port = port
            self.result.update({"port": port, "launch_token": secrets.token_hex(16),
                                "exe": str(self.cfg.exe), "exe_sha256": sha256_file(self.cfg.exe),
                                "started_utc": dt.datetime.now(dt.timezone.utc).isoformat()})
            args = [str(self.cfg.exe), "-insecure", "-novid", "-nojoy", "-windowed", "-console",
                    "-netconport", str(port)]
            self.result["argv"] = args
            self.proc = self.popen(args, cwd=str(GAME_ROOT), stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.result["owned_pid"] = int(self.proc.pid)
            self._save()
            deadline = self.monotonic() + self.cfg.ready_seconds
            while self.monotonic() < deadline:
                current = self.snapshot()
                rows = [p for p in current["processes"] if isinstance(p, dict) and p.get("pid") == self.proc.pid]
                if rows:
                    self.creation = rows[0].get("created")
                    verify_process_identity(current, self.proc.pid, self.cfg.exe, self.creation, port)
                    listeners = [l for l in current["listeners"] if l.get("port") == port]
                    if listeners:
                        verify_owned(current, self.proc.pid, self.cfg.exe, self.creation, port)
                        break
                if self.proc.poll() is not None:
                    raise ControlError("owned CS2 exited before NetCon became ready")
                self.sleep(1.0)
            else:
                raise ControlError("owned CS2 process did not appear in host census")
            self.result["creation_utc"] = self.creation
            self.result["ownership_ready"] = True
            self._save()
            # First transaction is a nonce echo probe; never replay a mutation after uncertainty.
            challenge = f"AG2DEAGLE_TOKEN_{self.result['launch_token']}"
            challenge_reply = self._send(f"echo {challenge}", "ready")
            if challenge not in challenge_reply:
                raise ControlError("NetCon challenge did not echo the unique launch token")
            self._send("tv_enable 1", "tv-enable")
            self._send("tv_delay 0", "tv-delay")
            self._send("game_type 0", "game-type")
            self._send("game_mode 1", "game-mode")
            self._send(f"map {self.cfg.map_name}", "map-load", wait=5.0)
            self._wait_map()
            # Existing weapon-zoo plans set sv_cheats for stock `give`; do it on
            # the already-loaded disposable map so it applies to this server.
            self._send("sv_cheats 1", "enable-stock-give")
            self._send("jointeam 2 1", "join-team", wait=2.0)
            self._send("status", "status-after-join")
            stem = f"ag2_deagle_{self.result['launch_token']}"
            game_demo = GAME_CSGO / f"{stem}.dem"
            if game_demo.exists():
                raise ControlError("unique SourceTV destination unexpectedly exists")
            self.result["game_demo_path"] = str(game_demo)
            self._send(f'tv_record "{stem}"', "record-start")
            self.recording = True
            self._send("give weapon_deagle", "give-deagle", wait=0.5)
            self._send("slot2", "select-pistol", wait=self.cfg.record_seconds)
            self._send("tv_stoprecord", "record-stop", wait=1.0)
            self.recording = False
            self._send("quit", "normal-quit")
            self.result["normal_quit_sent"] = True
            try:
                self.proc.wait(timeout=self.cfg.close_seconds)
            except subprocess.TimeoutExpired as exc:
                raise ControlError("owned CS2 did not exit normally before close deadline; do not force-kill") from exc
            self.result["exit_code"] = self.proc.returncode
            if self.proc.returncode != 0:
                raise ControlError(f"owned CS2 exit code was {self.proc.returncode}")
            if not game_demo.is_file() or game_demo.stat().st_size <= 0:
                raise ControlError("SourceTV demo was not produced")
            demo_dst = self.cfg.out / "deagle-control.dem"
            shutil.move(str(game_demo), str(demo_dst))
            self.result["demo"] = {"path": str(demo_dst), "size": demo_dst.stat().st_size,
                                    "sha256": sha256_file(demo_dst)}
            self.result["host_after"] = self.snapshot()
            self.result["owned_pid_absent"] = not any(p.get("pid") == self.proc.pid for p in self.result["host_after"]["processes"])
            self.result["all_cs2_absent"] = not any(str(p.get("name", "")).lower() == "cs2.exe"
                                                    for p in self.result["host_after"]["processes"])
            self.result["port_clear"] = not any(l.get("port") == port for l in self.result["host_after"]["listeners"])
            if not self.result["owned_pid_absent"] or not self.result["all_cs2_absent"] or not self.result["port_clear"]:
                raise ControlError("owned process or NetCon listener remains after normal exit")
            self.result["status"] = "captured_pending_sourcetv_qualification"
            self.result["validation_required"] = {
                "recorded_weapon_class": "CDEagle", "subclass": 628863847,
                "phoenix_model": "must be established from exact recorded pawn model data",
                "active_handle_continuity": "same exact full handle for at least two public ticks",
                "limitation": "a successful give/slot console reply alone is not identity or pose proof",
            }
            return self.result
        except Exception as exc:
            self.result["status"] = "failed_or_unqualified"
            self.result["failure"] = f"{type(exc).__name__}: {exc}"
            # Cleanup only while the exact process and port ownership still match. Never kill.
            if self.proc is not None and self.proc.poll() is None:
                try:
                    self._owned()
                    if self.recording:
                        self._send("tv_stoprecord", "cleanup-record-stop")
                        self.recording = False
                    self._send("quit", "cleanup-normal-quit")
                    self.result["cleanup_quit_sent"] = True
                    self.proc.wait(timeout=self.cfg.close_seconds)
                    self.result["cleanup_exit_code"] = self.proc.returncode
                except Exception as cleanup_exc:
                    self.result["cleanup_error"] = f"{type(cleanup_exc).__name__}: {cleanup_exc}"
                    self.result["owned_process_retained"] = self.proc.poll() is None
            try:
                self.result["host_after"] = self.snapshot()
            except Exception as census_exc:
                self.result["post_census_error"] = str(census_exc)
            return self.result
        finally:
            self.result.setdefault("finished_utc", dt.datetime.now(dt.timezone.utc).isoformat())
            self._save()


def plan_summary() -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "execution_default": False,
        "commands": ["tv_enable 1", "tv_delay 0", "game_type 0", "game_mode 1",
                     "map de_nuke", "sv_cheats 1", "jointeam 2 1", "tv_record <unique>",
                     "give weapon_deagle", "slot2", "tv_stoprecord", "quit"],
        "expected_recording_assertions": {"class": "CDEagle", "subclass": 628863847,
                                          "model": "measure from captured player entity; no assumed bot/model cvar"},
        "cleanup": "normal owned quit only; process is never terminated/forced",
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--execute", action="store_true", help="launch the isolated current-build control")
    ap.add_argument("--out", type=Path, help="fresh absolute C: output path; required with --execute")
    ap.add_argument("--port", type=int, help="optional unoccupied loopback NetCon port")
    args = ap.parse_args(argv)
    if not args.execute:
        print(json.dumps(plan_summary(), indent=2))
        return 0
    if args.out is None:
        ap.error("--execute requires --out")
    try:
        result = DeagleControl(Config(CS2_EXE, args.out, port=args.port)).run()
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0 if result.get("status") == "captured_pending_sourcetv_qualification" else 2
    except Exception as exc:
        print(json.dumps({"status": "refused", "error": str(exc), "native_run_performed": False}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
