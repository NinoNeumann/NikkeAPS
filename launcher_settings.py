"""Translate the user-editable launch settings to existing CLI options."""
import json
from pathlib import Path


def settings_arguments(root):
    root=Path(root);path=root/'启动设置.json'
    if not path.exists():return []
    try:data=json.loads(path.read_text(encoding='utf-8-sig'))
    except json.JSONDecodeError as e:
        raise ValueError(f'启动设置.json 第{e.lineno}行格式错误：{e.msg}') from e
    if not isinstance(data,dict):raise ValueError('启动设置.json 必须为JSON对象')
    unknown=set(data)-{'原始表格','保存目录','只采集角色'}
    if unknown:raise ValueError('无法识别的设置项：'+','.join(sorted(unknown)))
    args=[]
    for key,flag in [('原始表格','--workbook'),('保存目录','--out')]:
        if key not in data:continue
        value=data[key]
        if not isinstance(value,str) or not value.strip():raise ValueError(key+'必须填写路径')
        target=Path(value).expanduser()
        if not target.is_absolute():target=root/target
        args.extend([flag,str(target.resolve())])
    names=data.get('只采集角色',[])
    if not isinstance(names,list) or any(not isinstance(n,str) or not n.strip() for n in names):
        raise ValueError('只采集角色必须为角色名列表；全部采集时填写[]')
    if names:args.extend(['--targets',','.join(n.strip() for n in names)])
    return args
