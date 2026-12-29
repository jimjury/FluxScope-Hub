"""Opaque Windows backing surface for the two opt-in desktop tools.

Use OS redirected painting, not WS_EX_COMPOSITED child-tree repainting.
Never changes global DWM settings, focus, geometry or the visible opacity.
"""
import sys
import ctypes
from ctypes import wintypes as W

LAYERED=0x00080000

def prepare(window):
    if sys.platform!='win32':return False
    if float(window.attributes('-alpha'))!=1.0 or window.attributes('-transparentcolor'):return False
    u=ctypes.WinDLL('user32',use_last_error=True)
    u.GetAncestor.argtypes=[W.HWND,W.UINT];u.GetAncestor.restype=W.HWND
    hwnd=u.GetAncestor(window.winfo_id(),2)
    if not hwnd:raise ctypes.WinError(ctypes.get_last_error())
    get=u.GetWindowLongPtrW if ctypes.sizeof(ctypes.c_void_p)==8 else u.GetWindowLongW
    put=u.SetWindowLongPtrW if ctypes.sizeof(ctypes.c_void_p)==8 else u.SetWindowLongW
    get.argtypes=[W.HWND,ctypes.c_int];get.restype=ctypes.c_ssize_t
    put.argtypes=[W.HWND,ctypes.c_int,ctypes.c_ssize_t];put.restype=ctypes.c_ssize_t
    before=get(hwnd,-20)
    # Preserve an existing caller's alpha/color-key policy. Our windows are
    # opaque; do not take ownership of any pre-existing layered surface.
    if before&LAYERED:return getattr(window,'_fluxscope_surface_hwnd',None)==hwnd
    ctypes.set_last_error(0)
    previous=put(hwnd,-20,before|LAYERED)
    if previous==0 and ctypes.get_last_error():raise ctypes.WinError(ctypes.get_last_error())
    u.SetLayeredWindowAttributes.argtypes=[W.HWND,W.DWORD,ctypes.c_ubyte,W.DWORD]
    u.SetLayeredWindowAttributes.restype=W.BOOL
    if not u.SetLayeredWindowAttributes(hwnd,0,255,2):
        error=ctypes.get_last_error();put(hwnd,-20,before)
        raise ctypes.WinError(error)
    window._fluxscope_surface_hwnd=hwnd
    return True
