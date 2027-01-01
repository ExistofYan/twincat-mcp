"""The window of start.bat. Selecting text in it stops every write of the program into it, and with QuickEdit one click selects.
Requests do not depend on the window (common.log), but a window that stands still looks like a service that hangs."""
import atexit, os

QUICK_EDIT, EXTENDED = 0x40, 0x80


def without_selecting(mode):
    return (mode | EXTENDED) & ~QUICK_EDIT


def no_selecting():
    """After the questions of the start: a click no longer selects. Text can still be copied: right click on the title, Edit, Mark."""
    if os.name != 'nt':
        return None
    import ctypes
    from ctypes import wintypes as w
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.GetStdHandle.restype, k.GetStdHandle.argtypes = w.HANDLE, [w.DWORD]
    k.GetConsoleMode.argtypes, k.SetConsoleMode.argtypes = [w.HANDLE, ctypes.POINTER(w.DWORD)], [w.HANDLE, w.DWORD]
    h, was = k.GetStdHandle(0xFFFFFFF6), w.DWORD()          # STD_INPUT_HANDLE
    if not h or not k.GetConsoleMode(h, ctypes.byref(was)):
        return False                        # no console: output goes into a file
    ok = bool(k.SetConsoleMode(h, without_selecting(was.value)))
    if ok:
        atexit.register(k.SetConsoleMode, h, was.value | EXTENDED)
    return ok
