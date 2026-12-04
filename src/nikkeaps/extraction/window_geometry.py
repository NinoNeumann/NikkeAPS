"""Windows frame geometry, kept separate from screenshot calibration."""
import ctypes
from ctypes import wintypes


def frame_bounds(user32,hwnd):
    raw=wintypes.RECT()
    if not user32.GetWindowRect(hwnd,ctypes.byref(raw)):
        raise RuntimeError('无法读取游戏窗口边界')
    visible=wintypes.RECT()
    dwm=ctypes.windll.dwmapi.DwmGetWindowAttribute
    dwm.argtypes=[wintypes.HWND,wintypes.DWORD,wintypes.LPVOID,wintypes.DWORD]
    hr=dwm(hwnd,9,ctypes.byref(visible),ctypes.sizeof(visible))
    values=lambda r:(r.left,r.top,r.right,r.bottom)
    return values(raw),values(visible) if hr==0 else values(raw)


def inside_primary(visible,screen):
    l,t,r,b=visible;sw,sh=screen
    return 0<=l<r<=sw and 0<=t<b<=sh


def placement(raw,visible,screen):
    """Return a centered outer frame for the calibrated visible 1793x800 UI."""
    sw,sh=screen;l,t,r,b=raw;vl,vt,vr,vb=visible
    pads=(max(0,vl-l),max(0,vt-t),max(0,r-vr),max(0,b-vb))
    scale=min(1.0,(sw-24-pads[0]-pads[2])/1793,
                         (sh-24-pads[1]-pads[3])/800)
    if scale<=0:raise RuntimeError('主屏幕无法容纳游戏窗口')
    w=round(1793*scale)+pads[0]+pads[2]
    h=round(800*scale)+pads[1]+pads[3]
    return ((sw-w)//2,(sh-h)//2,w,h)


def prepare_window(user32,hwnd):
    raw,visible=frame_bounds(user32,hwnd)
    screen=(user32.GetSystemMetrics(0),user32.GetSystemMetrics(1))
    width,height=raw[2]-raw[0],raw[3]-raw[1]
    needs_fit=(not inside_primary(visible,screen) or raw[0]<0 or raw[1]<0 or
               height<=0 or abs(width/height-1793/800)>.10)
    if needs_fit:
        x,y,w,h=placement(raw,visible,screen)
        user32.SetWindowPos.argtypes=[wintypes.HWND,wintypes.HWND,ctypes.c_int,ctypes.c_int,
                                     ctypes.c_int,ctypes.c_int,wintypes.UINT]
        if not user32.SetWindowPos(hwnd,None,x,y,w,h,0x0014):
            raise RuntimeError('自动调整游戏窗口失败')
        print(f'已调整游戏窗口: 位置({x},{y})，外框{w}×{h}',flush=True)
