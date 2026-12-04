"""Windowless entry point with persistent diagnostics and a single worker."""
import ctypes
from ctypes import wintypes
from datetime import datetime
import json
import os
import sys
import traceback

from .paths import application_root


def main():
    root=application_root();os.chdir(root)
    logs=root/'logs';logs.mkdir(exist_ok=True)
    kernel=ctypes.windll.kernel32
    kernel.CreateMutexW.argtypes=[wintypes.LPVOID,wintypes.BOOL,wintypes.LPCWSTR]
    kernel.CreateMutexW.restype=wintypes.HANDLE
    kernel.GetLastError.restype=wintypes.DWORD
    handle=kernel.CreateMutexW(None,False,'Local\\NIKKEEquipmentCollector')
    if not handle:raise ctypes.WinError()
    if kernel.GetLastError()==183:
        ctypes.windll.user32.MessageBoxW(None,'采集脚本已在运行，请勿重复启动。','NIKKE采集',0x40)
        kernel.CloseHandle.argtypes=[wintypes.HANDLE];kernel.CloseHandle(handle)
        return 1
    stamp=datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    log_path=logs/f'启动-{stamp}.log';status_path=logs/'启动状态.json'
    state={'pid':os.getpid(),'state':'running','log':str(log_path),'arguments':sys.argv[1:]}
    status_path.write_text(json.dumps(state,ensure_ascii=False,indent=2),encoding='utf-8')
    old_out,old_err=sys.stdout,sys.stderr;code=1
    try:
        with log_path.open('w',encoding='utf-8',buffering=1) as log:
            sys.stdout=sys.stderr=log
            print('NIKKE隐藏启动器；日志：'+str(log_path),flush=True)
            try:
                from .launcher_settings import settings_arguments
                configured=settings_arguments(root)
                sys.argv[1:]=configured+sys.argv[1:]
                state['effective_arguments']=sys.argv[1:]
                print('当前启动参数：'+repr(sys.argv[1:]),flush=True)
                from .extraction import oneclick
                code=oneclick.main()
                report=oneclick.LAST_REPORT
                if report:
                    state['result_directory']=report['结果目录']
                    state['collected']=len(report['已采集'])
                    state['uncollected']=len(report['未采集'])
                    fatal=[str(e.get('error') or e.get('写表失败')) for e in report['待核对']
                           if 'role' not in e]
                    if fatal:state['error']='；'.join(fatal)
            except (Exception,KeyboardInterrupt) as exc:
                traceback.print_exc();state['error']=f'{type(exc).__name__}: {exc}'
            print('退出码：'+str(code),flush=True)
    finally:
        sys.stdout,sys.stderr=old_out,old_err
        state.update(state='finished',exit_code=code)
        status_path.write_text(json.dumps(state,ensure_ascii=False,indent=2),encoding='utf-8')
        kernel.CloseHandle.argtypes=[wintypes.HANDLE];kernel.CloseHandle(handle)
    if 'error' in state and '--check-startup' not in sys.argv:
        ctypes.windll.user32.MessageBoxW(None,'启动失败：'+state['error']+'\n日志：'+str(log_path),
                                       'NIKKE采集',0x10)
    elif 'result_directory' in state and '--check-startup' not in sys.argv:
        ctypes.windll.user32.MessageBoxW(None,
            f'本次已采集{state["collected"]}位，未采集{state["uncollected"]}位。\n'
            '结果目录：\n'+state['result_directory'],'NIKKE采集完成',0x40)
    return code


if __name__=='__main__':raise SystemExit(main())
