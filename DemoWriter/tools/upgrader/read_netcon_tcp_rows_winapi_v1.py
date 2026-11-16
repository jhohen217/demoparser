"""Read port-matching Windows TCP rows without spawning PowerShell.

The returned row dictionaries intentionally use the exact keys and values
consumed by the frozen capture_renderer_bone_owned_2000924_v12 verifier.
This module only reads GetExtendedTcpTable; it does not open, close, or mutate
any network endpoint.
"""
from __future__ import annotations

import ctypes
import ipaddress
import socket
import struct
import sys
from typing import Any

ERROR_INSUFFICIENT_BUFFER = 122
NO_ERROR = 0
AF_INET = 2
AF_INET6 = 23
TCP_TABLE_OWNER_PID_ALL = 5
MAX_TABLE_BYTES = 64 * 1024 * 1024
MAX_QUERY_ATTEMPTS = 4

_STATE_NAMES = {
    1: "Closed",
    2: "Listen",
    3: "SynSent",
    4: "SynReceived",
    5: "Established",
    6: "FinWait1",
    7: "FinWait2",
    8: "CloseWait",
    9: "Closing",
    10: "LastAck",
    11: "TimeWait",
    12: "DeleteTcb",
}


class TcpRowsError(RuntimeError):
    pass


class _TcpRowOwnerPid(ctypes.Structure):
    _fields_ = [
        ("state", ctypes.c_uint32),
        ("local_addr", ctypes.c_uint32),
        ("local_port", ctypes.c_uint32),
        ("remote_addr", ctypes.c_uint32),
        ("remote_port", ctypes.c_uint32),
        ("owning_pid", ctypes.c_uint32),
    ]


class _Tcp6RowOwnerPid(ctypes.Structure):
    _fields_ = [
        ("local_addr", ctypes.c_ubyte * 16),
        ("local_scope_id", ctypes.c_uint32),
        ("local_port", ctypes.c_uint32),
        ("remote_addr", ctypes.c_ubyte * 16),
        ("remote_scope_id", ctypes.c_uint32),
        ("remote_port", ctypes.c_uint32),
        ("state", ctypes.c_uint32),
        ("owning_pid", ctypes.c_uint32),
    ]


class _TableApi:
    def __init__(self, function: Any):
        self.function = function

    @classmethod
    def load(cls) -> "_TableApi":
        if sys.platform != "win32":
            raise TcpRowsError("GetExtendedTcpTable is available only on Windows")
        library = ctypes.WinDLL("iphlpapi.dll", use_last_error=True)
        function = library.GetExtendedTcpTable
        function.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32), ctypes.c_int,
                             ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
        function.restype = ctypes.c_uint32
        return cls(function)

    def query(self, family: int) -> bytes:
        if family not in (AF_INET, AF_INET6):
            raise TcpRowsError(f"Unsupported address family: {family}")
        size = ctypes.c_uint32(0)
        status = int(self.function(None, ctypes.byref(size), 0, family,
                                   TCP_TABLE_OWNER_PID_ALL, 0))
        if status not in (NO_ERROR, ERROR_INSUFFICIENT_BUFFER):
            raise TcpRowsError(f"GetExtendedTcpTable size query failed: {status}")
        for attempt in range(MAX_QUERY_ATTEMPTS):
            requested = int(size.value)
            if requested < ctypes.sizeof(ctypes.c_uint32) or requested > MAX_TABLE_BYTES:
                raise TcpRowsError(f"GetExtendedTcpTable returned an invalid table size: {requested}")
            buffer = ctypes.create_string_buffer(requested)
            size.value = requested
            status = int(self.function(ctypes.cast(buffer, ctypes.c_void_p), ctypes.byref(size),
                                       0, family, TCP_TABLE_OWNER_PID_ALL, 0))
            if status == NO_ERROR:
                actual = int(size.value)
                if actual < ctypes.sizeof(ctypes.c_uint32) or actual > requested:
                    raise TcpRowsError(f"GetExtendedTcpTable returned an invalid used size: {actual}")
                return bytes(buffer.raw[:actual])
            if status != ERROR_INSUFFICIENT_BUFFER:
                raise TcpRowsError(f"GetExtendedTcpTable query failed: {status}")
        raise TcpRowsError("TCP table changed size during all bounded read attempts")


class _FileTime(ctypes.Structure):
    _fields_ = [("low", ctypes.c_uint32), ("high", ctypes.c_uint32)]


def get_process_start_ticks(pid: int) -> int:
    """Return .NET DateTime UTC ticks from the process creation FILETIME."""
    if sys.platform != "win32":
        raise TcpRowsError("GetProcessTimes is available only on Windows")
    if type(pid) is not int or not 0 < pid <= 0xFFFFFFFF:
        raise TcpRowsError("Invalid process id")
    kernel32 = ctypes.WinDLL("kernel32.dll", use_last_error=True)
    open_process = kernel32.OpenProcess
    open_process.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    open_process.restype = ctypes.c_void_p
    get_times = kernel32.GetProcessTimes
    get_times.argtypes = [ctypes.c_void_p, ctypes.POINTER(_FileTime), ctypes.POINTER(_FileTime),
                          ctypes.POINTER(_FileTime), ctypes.POINTER(_FileTime)]
    get_times.restype = ctypes.c_int
    close_handle = kernel32.CloseHandle
    close_handle.argtypes = [ctypes.c_void_p]
    close_handle.restype = ctypes.c_int
    handle = open_process(0x1000, 0, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        raise TcpRowsError(f"OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION) failed: {ctypes.get_last_error()}")
    created, exited, kernel_time, user_time = _FileTime(), _FileTime(), _FileTime(), _FileTime()
    try:
        if not get_times(handle, ctypes.byref(created), ctypes.byref(exited),
                         ctypes.byref(kernel_time), ctypes.byref(user_time)):
            raise TcpRowsError(f"GetProcessTimes failed: {ctypes.get_last_error()}")
        filetime_ticks = (int(created.high) << 32) | int(created.low)
        if filetime_ticks <= 0:
            raise TcpRowsError("GetProcessTimes returned a nonpositive creation time")
        # .NET DateTime ticks start at year 0001; FILETIME starts at 1601.
        return filetime_ticks + 504_911_232_000_000_000
    finally:
        close_handle(handle)


def _host_port(network_order_value: int) -> int:
    return int(socket.ntohs(int(network_order_value) & 0xFFFF))


def _state(value: int) -> str:
    try:
        return _STATE_NAMES[int(value)]
    except KeyError as exc:
        raise TcpRowsError(f"Unknown Windows TCP state value: {value}") from exc


def _ipv4(raw_value: int) -> str:
    # The DWORD is in network byte order in memory; little-endian unpacking
    # recreates the address octets on Windows hosts.
    return str(ipaddress.IPv4Address(struct.pack("<I", int(raw_value))))


def _ipv6(raw: bytes, scope_id: int) -> str:
    address = ipaddress.IPv6Address(raw)
    suffix = f"%{int(scope_id)}" if int(scope_id) else ""
    return f"{address.compressed}{suffix}"


def _decode_table(raw: bytes, family: int, requested_port: int) -> list[dict[str, Any]]:
    if len(raw) < ctypes.sizeof(ctypes.c_uint32):
        raise TcpRowsError("TCP table is shorter than its row count")
    count = struct.unpack_from("<I", raw, 0)[0]
    row_type = _TcpRowOwnerPid if family == AF_INET else _Tcp6RowOwnerPid
    row_size = ctypes.sizeof(row_type)
    expected = ctypes.sizeof(ctypes.c_uint32) + count * row_size
    if count > 1_000_000 or expected > len(raw):
        raise TcpRowsError("TCP table row count exceeds the returned buffer")
    rows: list[dict[str, Any]] = []
    offset = ctypes.sizeof(ctypes.c_uint32)
    for index in range(count):
        item = row_type.from_buffer_copy(raw, offset + index * row_size)
        if family == AF_INET:
            local_address = _ipv4(item.local_addr)
            remote_address = _ipv4(item.remote_addr)
        else:
            local_address = _ipv6(bytes(item.local_addr), item.local_scope_id)
            remote_address = _ipv6(bytes(item.remote_addr), item.remote_scope_id)
        row = {
            "LocalAddress": local_address,
            "LocalPort": _host_port(item.local_port),
            "RemoteAddress": remote_address,
            "RemotePort": _host_port(item.remote_port),
            "State": _state(item.state),
            "OwningProcess": int(item.owning_pid),
        }
        if row["LocalPort"] == requested_port or row["RemotePort"] == requested_port:
            rows.append(row)
    return rows


def read_netcon_tcp_rows(port: int, *, table_api: _TableApi | None = None) -> list[dict[str, Any]]:
    """Return every AF_INET and AF_INET6 owner-PID row touching ``port``."""
    if type(port) is not int or not 1 <= port <= 65535:
        raise TcpRowsError("Invalid TCP port")
    api = table_api or _TableApi.load()
    rows = _decode_table(api.query(AF_INET), AF_INET, port)
    rows.extend(_decode_table(api.query(AF_INET6), AF_INET6, port))
    return rows

