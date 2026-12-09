"""One still picture of a window's client area (lavd-resize-scheduler R7).

A window drag repaints every visible widget on each step. The launcher can show
one picture of the window for the length of the drag instead, so a step repaints
one widget. This module takes that picture.

Windows only: the pixels are copied from the screen with GDI. On another system,
or when a GDI call fails, ``grab_ppm`` returns ``None`` and the caller keeps its
other drag modes. No third-party package is used.

Spec: docs/specs/lavd-resize-scheduler/spec.md (R7).
"""

from __future__ import annotations

import sys

# Larger than any real client area. Guards a bad size from allocating gigabytes.
MAX_SIDE = 16384

_SRCCOPY = 0x00CC0020
_BI_RGB = 0
_DIB_RGB_COLORS = 0


def bgrx_to_ppm(pixels: bytes | bytearray, width: int, height: int) -> bytes:
    """Binary PPM (P6) from top-down 32-bit BGRX rows. Tk reads PPM without any add-on."""
    width, height = int(width), int(height)
    if width < 1 or height < 1:
        raise ValueError("width and height must be at least 1")
    if len(pixels) != width * height * 4:
        raise ValueError("pixel buffer does not match width x height x 4")
    rgb = bytearray(width * height * 3)
    rgb[0::3] = pixels[2::4]
    rgb[1::3] = pixels[1::4]
    rgb[2::3] = pixels[0::4]
    return b"P6\n%d %d\n255\n" % (width, height) + bytes(rgb)


def grab_ppm(screen_x: int, screen_y: int, width: int, height: int) -> bytes | None:
    """PPM picture of one screen rectangle, or ``None`` when it cannot be taken."""
    width, height = int(width), int(height)
    if width < 1 or height < 1 or width > MAX_SIDE or height > MAX_SIDE:
        return None
    if sys.platform != "win32":
        return None
    try:
        pixels = _grab_bgrx(int(screen_x), int(screen_y), width, height)
    except (OSError, AttributeError, ImportError, ValueError, MemoryError):
        return None
    if pixels is None:
        return None
    return bgrx_to_ppm(pixels, width, height)


def _grab_bgrx(screen_x: int, screen_y: int, width: int, height: int) -> bytes | None:
    import ctypes
    from ctypes import wintypes

    class _BitmapInfoHeader(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD),
            ("biWidth", wintypes.LONG),
            ("biHeight", wintypes.LONG),
            ("biPlanes", wintypes.WORD),
            ("biBitCount", wintypes.WORD),
            ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD),
            ("biXPelsPerMeter", wintypes.LONG),
            ("biYPelsPerMeter", wintypes.LONG),
            ("biClrUsed", wintypes.DWORD),
            ("biClrImportant", wintypes.DWORD),
        ]

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    # Handles are pointer sized. Without these, a 64-bit handle is cut to 32 bits.
    user32.GetDC.argtypes = [wintypes.HWND]
    user32.GetDC.restype = wintypes.HDC
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    user32.ReleaseDC.restype = ctypes.c_int
    gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
    gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
    gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    gdi32.SelectObject.restype = wintypes.HGDIOBJ
    gdi32.BitBlt.argtypes = [
        wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.DWORD,
    ]
    gdi32.BitBlt.restype = wintypes.BOOL
    gdi32.GetDIBits.argtypes = [
        wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT,
        ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT,
    ]
    gdi32.GetDIBits.restype = ctypes.c_int
    gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    gdi32.DeleteObject.restype = wintypes.BOOL
    gdi32.DeleteDC.argtypes = [wintypes.HDC]
    gdi32.DeleteDC.restype = wintypes.BOOL

    screen = user32.GetDC(None)
    if not screen:
        return None
    memory = bitmap = previous = None
    try:
        memory = gdi32.CreateCompatibleDC(screen)
        if not memory:
            return None
        bitmap = gdi32.CreateCompatibleBitmap(screen, width, height)
        if not bitmap:
            return None
        previous = gdi32.SelectObject(memory, bitmap)
        if not gdi32.BitBlt(memory, 0, 0, width, height, screen, screen_x, screen_y, _SRCCOPY):
            return None
        # GetDIBits needs the bitmap out of the memory context.
        gdi32.SelectObject(memory, previous)
        previous = None
        header = _BitmapInfoHeader()
        header.biSize = ctypes.sizeof(_BitmapInfoHeader)
        header.biWidth = width
        header.biHeight = -height  # negative: rows run top to bottom
        header.biPlanes = 1
        header.biBitCount = 32
        header.biCompression = _BI_RGB
        buffer = ctypes.create_string_buffer(width * height * 4)
        rows = gdi32.GetDIBits(memory, bitmap, 0, height, buffer, ctypes.byref(header), _DIB_RGB_COLORS)
        if rows != height:
            return None
        return buffer.raw
    finally:
        if previous is not None and memory:
            gdi32.SelectObject(memory, previous)
        if bitmap:
            gdi32.DeleteObject(bitmap)
        if memory:
            gdi32.DeleteDC(memory)
        user32.ReleaseDC(None, screen)
