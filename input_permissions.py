"""Read process integrity levels and explain Windows input permission mismatches."""
import ctypes
from ctypes import wintypes as W
import os


class InputPermissionError(RuntimeError):
    pass


def process_integrity(pid):
    kernel=ctypes.windll.kernel32;adv=ctypes.windll.advapi32
    kernel.OpenProcess.argtypes=[W.DWORD,W.BOOL,W.DWORD];kernel.OpenProcess.restype=W.HANDLE
    kernel.CloseHandle.argtypes=[W.HANDLE]
    adv.OpenProcessToken.argtypes=[W.HANDLE,W.DWORD,ctypes.POINTER(W.HANDLE)]
    adv.GetTokenInformation.argtypes=[W.HANDLE,ctypes.c_int,W.LPVOID,W.DWORD,ctypes.POINTER(W.DWORD)]
    adv.GetSidSubAuthorityCount.argtypes=[W.LPVOID]
    adv.GetSidSubAuthorityCount.restype=ctypes.POINTER(ctypes.c_ubyte)
    adv.GetSidSubAuthority.argtypes=[W.LPVOID,W.DWORD]
    adv.GetSidSubAuthority.restype=ctypes.POINTER(W.DWORD)
    class Label(ctypes.Structure):_fields_=[('sid',W.LPVOID),('attributes',W.DWORD)]
    process=kernel.OpenProcess(0x1000,False,pid)
    if not process:return None
    token=W.HANDLE()
    try:
        if not adv.OpenProcessToken(process,8,ctypes.byref(token)):return None
        needed=W.DWORD();adv.GetTokenInformation(token,25,None,0,ctypes.byref(needed))
        if not needed.value:return None
        buffer=ctypes.create_string_buffer(needed.value)
        if not adv.GetTokenInformation(token,25,buffer,needed,ctypes.byref(needed)):return None
        sid=ctypes.cast(buffer,ctypes.POINTER(Label)).contents.sid
        count=adv.GetSidSubAuthorityCount(sid)[0]
        return int(adv.GetSidSubAuthority(sid,count-1)[0])
    finally:
        if token:kernel.CloseHandle(token)
        kernel.CloseHandle(process)


def validate_levels(current,target):
    if current is not None and target is not None and current<target:
        raise InputPermissionError('游戏的权限高于采集脚本，Windows会阻止模拟点击。'
            '请右键 start-oneclick.cmd，选择“以管理员身份运行”，并在Windows确认框中选择“是”。')


def check_input_permissions(user32,hwnd):
    user32.GetWindowThreadProcessId.argtypes=[W.HWND,ctypes.POINTER(W.DWORD)]
    pid=W.DWORD();user32.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
    current=process_integrity(os.getpid());target=process_integrity(pid.value)
    print(f'输入权限检查：脚本完整性级别={current}，游戏完整性级别={target}',flush=True)
    validate_levels(current,target)
