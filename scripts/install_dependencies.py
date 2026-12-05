"""Install into this project's .venv using a discovered Python interpreter."""
import argparse
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--check-only',action='store_true')
    args=parser.parse_args()
    if sys.version_info[:2] not in ((3,11),(3,12)) or struct.calcsize('P')!=8:
        print('需要64位Python 3.11或3.12。',flush=True)
        return 1
    print(f'Python检测通过：{sys.version.split()[0]}，64位，{sys.executable}',flush=True)
    if args.check_only:return 0
    root=Path(__file__).resolve().parents[1]
    python=root/'.venv'/'Scripts'/'python.exe'
    log_path=root/'setup-install.log'
    env=dict(os.environ,PYTHONIOENCODING='utf-8',PYTHONUTF8='1')
    with log_path.open('w',encoding='utf-8',buffering=1) as log:
        def run(command):
            process=subprocess.Popen(command,cwd=root,env=env,stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace')
            for line in process.stdout:
                print(line,end='',flush=True);log.write(line)
            if process.wait():raise RuntimeError('命令执行失败：'+command[0])
        try:
            if not python.exists():
                print('[1/3] 创建项目专用虚拟环境',flush=True)
                run([sys.executable,'-m','venv',str(root/'.venv')])
            else:print('[1/3] 使用项目现有虚拟环境',flush=True)
            run([str(python),'-c',"import sys,struct; assert sys.version_info[:2] in ((3,11),(3,12)) and struct.calcsize('P')==8"])
            print('[2/3] 安装项目和依赖（首次需要联网）',flush=True)
            run([str(python),'-m','pip','install','--disable-pip-version-check',
                 '--editable',str(root)])
            print('[3/3] 检查依赖并准备配置',flush=True)
            run([str(python),'-c','import nikkeaps,rapidocr,onnxruntime,mss,pyautogui,PIL,numpy,openpyxl,lxml,cv2,pyperclip; from PySide6 import QtWidgets, QtWebEngineWidgets; from qfluentwidgets import FluentWindow; print("Dependency imports OK")'])
            settings=root/'启动设置.json'
            if not settings.exists():shutil.copyfile(root/'启动设置示例.json',settings)
            print('Setup completed. 请编辑启动设置.json，再按README启动。',flush=True)
            print('安装日志：'+str(log_path),flush=True)
            return 0
        except Exception as exc:
            message=f'安装失败：{exc}。详情见 {log_path}'
            print(message,flush=True);log.write(message+'\n')
            return 1


if __name__=='__main__':raise SystemExit(main())
