"""Read an owned 640p CS2 client window into RAM for numeric comparison."""

import ctypes as c
from ctypes import wintypes as w
import os
from pathlib import Path
import struct
import subprocess
import sys


WIDTH, HEIGHT = 1136, 640


def pixels(pid):
    user = c.WinDLL('user32', use_last_error=True)
    gdi = c.WinDLL('gdi32', use_last_error=True)
    callback = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    user.EnumWindows.argtypes = [callback, w.LPARAM]
    user.GetWindowThreadProcessId.argtypes = [w.HWND, c.POINTER(w.DWORD)]
    user.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, c.c_int]
    user.IsWindowVisible.argtypes = user.IsIconic.argtypes = [w.HWND]
    user.GetClientRect.argtypes = [w.HWND, c.POINTER(w.RECT)]
    user.PrintWindow.argtypes = [w.HWND, w.HDC, w.UINT]
    gdi.CreateCompatibleDC.argtypes = [w.HDC]
    gdi.CreateCompatibleDC.restype = w.HDC
    gdi.CreateDIBSection.argtypes = [w.HDC, c.c_void_p, w.UINT, c.POINTER(c.c_void_p), w.HANDLE, w.DWORD]
    gdi.CreateDIBSection.restype = w.HANDLE
    gdi.SelectObject.argtypes = [w.HDC, w.HANDLE]
    gdi.SelectObject.restype = w.HANDLE
    gdi.DeleteObject.argtypes = [w.HANDLE]
    gdi.DeleteDC.argtypes = [w.HDC]

    matches = []

    @callback
    def collect(hwnd, _):
        owner = w.DWORD()
        user.GetWindowThreadProcessId(hwnd, c.byref(owner))
        if owner.value == pid and user.IsWindowVisible(hwnd) and not user.IsIconic(hwnd):
            title = c.create_unicode_buffer(256)
            user.GetWindowTextW(hwnd, title, len(title))
            if title.value == 'Counter-Strike 2':
                matches.append(hwnd)
        return True

    if not user.EnumWindows(collect, 0) or len(matches) != 1:
        raise ValueError('One visible window of the owned CS2 process required')
    hwnd, = matches
    rect = w.RECT()
    if not user.GetClientRect(hwnd, c.byref(rect)) or (rect.right, rect.bottom) != (WIDTH, HEIGHT):
        raise ValueError(f'Owned CS2 window size differs: {rect.right} × {rect.bottom}')
    dc = gdi.CreateCompatibleDC(None)
    if not dc:
        raise c.WinError(c.get_last_error())
    bitmap = previous = None
    try:
        info = c.create_string_buffer(struct.pack('<IiiHHIIiiII', 40, WIDTH, -HEIGHT, 1, 32, 0, 0, 0, 0, 0, 0))
        address = c.c_void_p()
        bitmap = gdi.CreateDIBSection(dc, info, 0, c.byref(address), None, 0)
        if not bitmap or not address.value:
            raise c.WinError(c.get_last_error())
        previous = gdi.SelectObject(dc, bitmap)
        if not previous or previous == c.c_void_p(-1).value:
            previous = None
            raise c.WinError(c.get_last_error())
        if not user.PrintWindow(hwnd, dc, 3):
            raise c.WinError(c.get_last_error())
        return c.string_at(address, WIDTH * HEIGHT * 4)
    finally:
        if previous:
            gdi.SelectObject(dc, previous)
        if bitmap:
            gdi.DeleteObject(bitmap)
        gdi.DeleteDC(dc)


def read_window(process):
    if process.poll() is not None:
        raise ValueError('Owned CS2 process exited before window read')
    worker = subprocess.run([sys.executable, '-B', str(Path(__file__).absolute()), str(process.pid)],
                            capture_output=True, timeout=8, creationflags=subprocess.CREATE_NO_WINDOW)
    if worker.returncode != 0:
        raise ValueError('Owned window read refused: ' + worker.stderr.decode('utf8', 'replace')[-400:])
    if process.poll() is not None or len(worker.stdout) != WIDTH * HEIGHT * 4:
        raise ValueError('Complete in-memory read of the owned window required')
    return worker.stdout


if __name__ == '__main__':
    import msvcrt
    file_type = c.WinDLL('kernel32').GetFileType
    file_type.argtypes = [w.HANDLE]
    if file_type(msvcrt.get_osfhandle(sys.stdout.fileno())) != 3:
        raise SystemExit('An in-memory pipe is required')
    msvcrt.setmode(sys.stdout.fileno(), os.O_BINARY)
    sys.stdout.buffer.write(pixels(int(sys.argv[1])))
