"""NIKKE equipment OCR. Desktop input only when run with --scan/--name.
No game memory, network requests for account data, or equipment mutations.
"""
from __future__ import annotations
import argparse
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import re
import time
import zipfile
from lxml import etree as ET
from decimal import Decimal

from ..data import EQUIPMENT_PANEL_BOX, SLOTS as SLOT_NAMES, read_object
from ..paths import WORKBOOK_TEMPLATE, application_root

FIELDS = ['优越', '攻击', '装弹', '暴伤', '暴率', '蓄速', '蓄伤', '命中', '防御']
SLOTS = ['head', 'body', 'arms', 'feet']
SLOT_LABELS = [('头部',), ('身躯', '身体'), ('臂部', '手部'), ('腿部', '脚部')]
SLOT_POINTS = [(1595, 583), (1695, 583), (1595, 663), (1695, 666)]
LABELS = {'优越': ['优越代码伤害'], '攻击': ['攻击力增加'],
          '装弹': ['最大装弹数', '最大装弹量'], '暴伤': ['暴击伤害'],
          '暴率': ['暴击率'], '蓄速': ['蓄力速度'], '蓄伤': ['蓄力伤害'],
          '命中': ['命中率'], '防御': ['防御力增加']}
DEFAULT_BOOK = os.environ.get('NIKKE_WORKBOOK', str(application_root() / WORKBOOK_TEMPLATE))
NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
ROLE_ALIASES = {'赛莲': '小美人鱼', '赛连': '小美人鱼'}


def equipment_icon_crop(detail_frame, slot_index, offset=0):
    """Crop a game equipment tile from the calibrated character detail frame."""
    x, y = SLOT_POINTS[slot_index]
    y += offset
    return detail_frame.crop((x - 46, y - 43, x + 46, y + 43))


def norm(s):
    return re.sub(r'[^\u4e00-\u9fffA-Za-z]', '', str(s))


def canonical_role(name):
    key = norm(name)
    return ROLE_ALIASES.get(key, key)


def template(path):
    import openpyxl
    wb = openpyxl.load_workbook(path, data_only=False)
    roles, allowed = {}, {k: set() for k in FIELDS}
    for sh in wb:
        for col in (2, 10):
            for row in range(4, sh.max_row + 1):
                value = sh.cell(row, col).value
                if not isinstance(value, str) or not re.match(r'^\d+\s*\n', value):
                    continue
                name = canonical_role(value)
                if not name or sh.cell(row, col + 1).value != '优越':
                    continue
                if [sh.cell(row+i, col+1).value for i in range(9)] != FIELDS:
                    raise ValueError(f'模板词条行顺序不符: {sh.title} {row}')
                roles.setdefault(name, []).append((sh.title, row, col + 2))
        for dv in sh.data_validations.dataValidation:
            f = dv.formula1 or ''
            if not f.startswith('"') or '%' not in f:
                continue
            vals = {Decimal(v.strip().rstrip('%')) for v in f.strip('"').split(',')}
            for name, locations in roles.items():
                for sheet, row, col in locations:
                    if sheet != sh.title:
                        continue
                    for i, field in enumerate(FIELDS):
                        if sh.cell(row+i, col).coordinate in dv:
                            allowed[field].update(vals)
    if not roles or any(not v for v in allowed.values()):
        raise ValueError('未找到角色块或九类词条的下拉数值，请检查模板。')
    return wb, roles, allowed


def match_role(texts, names):
    # Exact matches only; longer variants take priority over their base name.
    parts = [norm(x) for x in texts if norm(x)]
    combined = list(parts)
    combined.append(''.join(t for i,t in enumerate(parts) if i==0 or t!=parts[i-1]))
    for a in parts:
        for b in parts:
            for n in range(min(len(a), len(b)), 1, -1):
                if a.endswith(b[:n]):
                    combined.append(a + b[n:])
                    break
    matches = []
    for name in names:
        alias = name.replace('珍藏品', '')
        if any(alias in t for t in combined):
            matches.append(name)
    matches = [n for n in matches if not any(n != m and n in m for m in matches)]
    # A scrolling variant can expose just its base name. Never assign that base
    # automatically; --name is the explicit fallback for these ambiguous names.
    if len(matches)==1 and any(matches[0]!=n and matches[0] in n for n in names):
        return None
    return matches[0] if len(matches) == 1 else None


def search_queries(wb,roles):
    queries={}
    for name,locs in roles.items():
        sheet,row,col=locs[0]
        parts=[s.strip() for s in str(wb[sheet].cell(row,col-2).value).splitlines()[1:] if s.strip()]
        parts=[s for s in parts if s!='珍藏品']
        query='：'.join(parts)
        queries[name]=ROLE_ALIASES.get(query,query)
    queries.update({'红莲暗影':'红莲：暗影','索达闪亮兔女郎':'索达：闪亮兔女郎'})
    return queries


def parse_rows(rows, allowed, confidence=.80):
    """Rows are OCR lines grouped by y; require all three effect slots."""
    if len(rows) != 3:
        raise ValueError(f'应有3个词条槽，识别到{len(rows)}个')
    result = {}
    for row in rows:
        if min(float(item['score']) for item in row) < confidence:
            raise ValueError('词条 OCR 置信度不足')
        text = ''.join(item['text'] for item in sorted(row, key=lambda x:x['x']))
        if '未获得效果' in text:
            continue
        keys = [k for k, aliases in LABELS.items() if any(a in text for a in aliases)]
        values = re.findall(r'(?<![\d.．])(\d{1,2}[.．]\d{2})\s*[%％]', text)
        if len(keys) != 1 or len(values) != 1 or keys[0] in result:
            raise ValueError(f'词条无法唯一解析: {text}')
        k, value = keys[0], Decimal(values[0].replace('．', '.'))
        if value not in allowed[k] or value == 0:
            raise ValueError(f'数值不在模板下拉档位: {k} {value}%')
        result[k] = float(value)
    return result


def atomic_json(path, data):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    temp.replace(path)


def export_book(source, destination, records, overwrite=False, *, supplemental=None, allow_partial=False):
    # Patch numeric cells in the original ZIP, preserving styles, validations,
    # drawings and unsupported native features. Never round-trip via openpyxl.
    wb, roles, allowed = template(source)
    changes = {}
    for recorded_name, record in records.items():
        name = canonical_role(recorded_name)
        if recorded_name != name and name in records:
            continue
        if name not in roles or (not allow_partial and not all(s in record for s in SLOTS)):
            continue
        for slot in SLOTS:
            for key, value in record[slot].items():
                if key not in allowed or Decimal(str(value)) not in allowed[key]:
                    raise ValueError(f'记录含无效档位: {name}/{slot}/{key}/{value}')
        for sheet, row, col in roles[name]:
            for j, slot in enumerate(SLOTS):
                if slot not in record:
                    continue
                for i, field in enumerate(FIELDS):
                    cell = wb[sheet].cell(row+i, col+j)
                    value = record[slot].get(field, 0) / 100
                    if cell.value is not None and cell.value != value and not overwrite:
                        raise ValueError(f'{sheet}!{cell.coordinate} 已有内容，拒绝覆盖')
                    changes[(sheet, cell.coordinate)] = value
    if not changes and not supplemental:
        return 0
    if Path(source).resolve() == Path(destination).resolve():
        raise ValueError('输出必须为副本，不能与原表相同')
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    def q(s): return '{'+NS+'}'+s
    with zipfile.ZipFile(source) as zin:
        wr = ET.fromstring(zin.read('xl/workbook.xml'))
        rels = ET.fromstring(zin.read('xl/_rels/workbook.xml.rels'))
        targets = {r.attrib['Id']:r.attrib['Target'] for r in rels}
        paths = {}
        for s in wr.find(q('sheets')):
            rid = s.attrib['{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id']
            target = targets[rid]
            paths[s.attrib['name']] = target.lstrip('/') if target.startswith('/') else 'xl/'+target
        roots = {s: ET.fromstring(zin.read(p)) for s,p in paths.items()}
        for (sheet, addr), value in changes.items():
            data = roots[sheet].find(q('sheetData'))
            rn = int(re.search(r'\d+', addr).group())
            row = next((r for r in data if int(r.attrib['r']) == rn), None)
            if row is None:
                raise ValueError(f'模板缺少行 {sheet}!{addr}')
            cell = next((c for c in row if c.attrib['r']==addr), None)
            if cell is None:
                cell = ET.SubElement(row, q('c'), {'r':addr})
                row[:] = sorted(row, key=lambda c: openpyxl_col(c.attrib['r']))
            cell.attrib['t'] = 'n'
            for child in list(cell):
                if child.tag in (q('f'), q('v'), q('is')): cell.remove(child)
            ET.SubElement(cell, q('v')).text = format(value, '.12g')
        # Drop stale formula caches; Excel recalculates the preserved formulas.
        for root in roots.values():
            for c in root.iter(q('c')):
                if c.find(q('f')) is not None:
                    v = c.find(q('v'))
                    if v is not None: c.remove(v)
        cp = wr.find(q('calcPr'))
        if cp is None: cp = ET.SubElement(wr, q('calcPr'))
        cp.attrib.update({'calcMode':'autoNoTable','fullCalcOnLoad':'1','forceFullCalc':'1'})
        updates = {paths[s]:ET.tostring(root,encoding='utf-8',xml_declaration=True) for s,root in roots.items()}
        if supplemental:
            from .supplemental_sheet import HEADERS, append_sheet

            sheet_name, new_parts = append_sheet(zin, wr, rels, supplemental)
            updates.update(new_parts)
        updates['xl/workbook.xml'] = ET.tostring(wr,encoding='utf-8',xml_declaration=True)
        tmp = destination.with_suffix('.tmp.xlsx')
        with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED) as zout:
            for info in zin.infolist(): zout.writestr(info, updates.get(info.filename,zin.read(info.filename)))
            for name in updates.keys() - set(zin.namelist()):
                zout.writestr(name, updates[name])
        # Validate edited cells before replacing previous output.
        import openpyxl
        check = openpyxl.load_workbook(tmp, data_only=False)
        for (s,a),v in changes.items():
            if abs(check[s][a].value-v)>1e-10: raise ValueError(f'保存验证失败: {s}!{a}')
        if supplemental:
            rows = list(check[sheet_name].iter_rows(min_row=2, max_col=len(HEADERS), values_only=True))
            if rows != list(supplemental):
                raise ValueError(f'模板外角色工作表保存验证失败: {sheet_name}')
        tmp.replace(destination)
    return len(changes)


def openpyxl_col(addr):
    n = 0
    for c in re.match('[A-Z]+',addr).group(): n=n*26+ord(c)-64
    return n


def make_reader(model_dir, threads):
    import numpy as np
    from rapidocr import RapidOCR
    from .ocr_fast import FastEquipmentOCR

    model_dir = str(Path(model_dir).resolve())
    params = {f'{stage}.model_root_dir': model_dir for stage in ('Det', 'Cls', 'Rec')}
    params.update({'EngineConfig.onnxruntime.intra_op_num_threads': threads,
                   'EngineConfig.onnxruntime.inter_op_num_threads': 1})
    engine = RapidOCR(params=params)
    engine(np.full((48, 300, 3), 255, dtype=np.uint8), use_det=False, use_cls=False, use_rec=True)
    return FastEquipmentOCR(engine, parse_rows)


class Desktop:
    def __init__(self, args):
        if not hasattr(ctypes, 'windll'): raise RuntimeError('界面采集仅支持 Windows')
        try: ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception: ctypes.windll.user32.SetProcessDPIAware()
        import pyautogui as pg
        import mss
        import numpy as np
        self.pg, self.np, self.sct = pg, np, mss.mss()
        pg.FAILSAFE, pg.PAUSE = True, .04
        self.u = ctypes.windll.user32
        self.u.GetForegroundWindow.restype = wintypes.HWND
        self.u.IsWindowVisible.argtypes = [wintypes.HWND]
        self.u.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        self.u.GetWindowTextW.argtypes = [wintypes.HWND,wintypes.LPWSTR,ctypes.c_int]
        self.u.GetWindowRect.argtypes = [wintypes.HWND,ctypes.POINTER(wintypes.RECT)]
        self.delay, self.args = args.delay, args
        found = []
        cbtype = ctypes.WINFUNCTYPE(wintypes.BOOL,wintypes.HWND,wintypes.LPARAM)
        def enum(h, _):
            title = ctypes.create_unicode_buffer(self.u.GetWindowTextLengthW(h)+1)
            self.u.GetWindowTextW(h,title,len(title))
            if self.u.IsWindowVisible(h) and args.title in title.value: found.append(h)
            return True
        self.u.EnumWindows(cbtype(enum),0)
        if len(found)!=1: raise RuntimeError(f'游戏窗口应唯一，实际为 {len(found)}')
        self.hwnd = found[0]
        from .input_permissions import check_input_permissions
        check_input_permissions(self.u,self.hwnd)
        print('正在加载本地 OCR；首次可能下载模型。',flush=True)
        self.fast = make_reader(args.models, 2 if getattr(args, 'all_owned', False) else 4)
        self.engine = self.fast.engine
        print(f'{args.startup_delay}秒后开始。Esc 或鼠标移至屏幕左上角停止。',flush=True)
        time.sleep(args.startup_delay)
        if getattr(args,'autofocus',False):
            message=wintypes.MSG()
            self.u.PeekMessageW(ctypes.byref(message),None,0,0,0)
            self.u.SetForegroundWindow.argtypes=[wintypes.HWND]
            self.u.GetWindowThreadProcessId.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.DWORD)]
            foreground=self.u.GetForegroundWindow()
            thread=self.u.GetWindowThreadProcessId(foreground,None)
            target_thread=self.u.GetWindowThreadProcessId(self.hwnd,None)
            mine=ctypes.windll.kernel32.GetCurrentThreadId()
            self.u.AttachThreadInput.argtypes=[wintypes.DWORD,wintypes.DWORD,wintypes.BOOL]
            attached=[]
            for other in {thread,target_thread}-{mine,0}:
                if self.u.AttachThreadInput(mine,other,True):attached.append(other)
            try:
                self.u.ShowWindow.argtypes=[wintypes.HWND,ctypes.c_int]
                self.u.ShowWindow(self.hwnd,9)
                if getattr(args,'auto_layout',True):
                    from .window_geometry import prepare_window
                    prepare_window(self.u,self.hwnd)
                self.u.BringWindowToTop.argtypes=[wintypes.HWND]
                self.u.SetActiveWindow.argtypes=[wintypes.HWND]
                self.u.SetFocus.argtypes=[wintypes.HWND]
                for attempt in range(4):
                    self.u.BringWindowToTop(self.hwnd)
                    activated=bool(self.u.SetForegroundWindow(self.hwnd))
                    self.u.SetActiveWindow(self.hwnd);self.u.SetFocus(self.hwnd)
                    time.sleep(.05)
                    if self.u.GetForegroundWindow()==self.hwnd:break
                print(f'游戏前台激活: {self.u.GetForegroundWindow()==self.hwnd}',flush=True)
            finally:
                for other in reversed(attached):self.u.AttachThreadInput(mine,other,False)
            time.sleep(.10)
        self.check()

    def check(self):
        if self.u.GetAsyncKeyState(0x1B)&0x8000: raise KeyboardInterrupt
        self.pg.failSafeCheck()
        if self.u.GetForegroundWindow()!=self.hwnd:
            raise RuntimeError('游戏失去前台焦点，已停止，避免点击其他窗口')
        from .window_geometry import frame_bounds,inside_primary
        raw,visible=frame_bounds(self.u,self.hwnd)
        screen=(self.u.GetSystemMetrics(0),self.u.GetSystemMetrics(1))
        if not inside_primary(visible,screen):
            raise RuntimeError(f'游戏可见区域超出主屏幕: 可见边界{visible}，主屏幕{screen}')
        # Retain the outer-frame transform used to calibrate screenshots.
        self.rect=(raw[0],raw[1],raw[2]-raw[0],raw[3]-raw[1])
        if abs(self.rect[2]/self.rect[3]-1793/800)>.10:
            raise RuntimeError('窗口比例与已观察的布局不同，请使用约1793×800窗口或先修改坐标配置')

    def shot(self):
        self.check()
        from PIL import Image
        x,y,w,h = self.rect
        return Image.frombytes('RGB',(w,h),self.sct.grab({'left':x,'top':y,'width':w,'height':h}).rgb).resize((1793,800))

    def click(self,x,y):
        self.check()
        l,t,w,h = self.rect
        self.pg.moveTo(l+round(x*w/1793),t+round(y*h/800))
        self.pg.mouseDown(); time.sleep(.06); self.pg.mouseUp()
        time.sleep(self.delay)

    def ocr(self, img, box):
        crop = img.crop(box).resize(((box[2]-box[0])*3,(box[3]-box[1])*3))
        out = self.engine(self.np.asarray(crop)[:,:,::-1].copy(),use_det=True,use_cls=True,use_rec=True)
        if out.txts is None or out.boxes is None: return []
        return [{'text':t,'score':float(s),'x':float(b[:,0].mean()/3+box[0]),
                 'y':float(b[:,1].mean()/3+box[1])}
                for t,s,b in zip(out.txts,out.scores,out.boxes)]

    def role(self, names):
        texts = []
        for _ in range(self.args.name_samples):
            img = self.shot()
            # Require the detail page, not roster/home or an open equipment popup.
            if not texts:
                sidebar = ''.join(x['text'] for x in self.ocr(img,(1490,395,1758,745)))
                if '同步' not in sidebar or '装备' not in sidebar:
                    raise RuntimeError('未确认角色装备详情页，请关闭装备弹窗并打开角色详情')
            crop=img.crop((1640,190,1756,226)).resize((464,144))
            out=self.engine(self.np.asarray(crop)[:,:,::-1].copy(),use_det=False,use_cls=False)
            if out.txts:
                texts.extend(t for t,s in zip(out.txts,out.scores) if s>=.80)
            time.sleep(.25)
        print('名字片段: '+repr(texts),flush=True)
        return match_role(texts,names), texts, img

    def detail_ready(self,timeout=4.0):
        deadline=time.perf_counter()+timeout; last=''
        while True:
            img=self.shot()
            try:
                a,sa=self.fast.line(img,(1547,402,1629,433))
                b,sb=self.fast.line(img,(1548,520,1625,546))
                last=f'{a} ({sa:.2f})/{b} ({sb:.2f})'
                if '同步' in a and '装备' in b and min(sa,sb)>=.8: return img
            except ValueError as e: last=str(e)
            if time.perf_counter()>=deadline:
                if hasattr(self,'debug_folder'): img.save(self.debug_folder/'页面未就绪.png')
                raise RuntimeError(f'未确认角色装备页: {last}')
            time.sleep(.15)

    def select_search(self,query,folder):
        import cv2
        import pyperclip
        # Caller must start on the roster with the search box open.
        self.debug_folder=folder
        deadline=time.perf_counter()+6.0
        while True:
            img=self.shot()
            try:
                title,title_score=self.fast.line(img,(16,46,82,72))
                text,score=self.fast.line(img,(745,239,984,268))
                if ('妮姬' in title and title_score>=.8 and score>=.75
                        and len(norm(text))>=2): break
            except ValueError: pass
            if time.perf_counter()>=deadline:
                img.save(folder/'搜索框未确认.png')
                raise RuntimeError('未确认角色列表和搜索框，请点击列表放大镜展开搜索框')
            time.sleep(.15)
        self.click(855,254)
        self.check(); self.pg.hotkey('ctrl','a')
        pyperclip.copy(query); self.pg.hotkey('ctrl','v'); time.sleep(.08)
        self.click(1028,254)
        time.sleep(1.0)
        img=self.shot(); img.save(folder/'搜索结果.png')
        text,score=self.fast.line(img,(745,239,984,268))
        if score<.85 or norm(query)!=norm(text):
            raise RuntimeError(f'搜索框文字不符: {query}/{text}')
        rgb=self.np.asarray(img)
        hsv=cv2.cvtColor(rgb,cv2.COLOR_RGB2HSV)
        mask=cv2.inRange(hsv,self.np.array([10,90,100]),self.np.array([45,255,255]))
        # Golden nameplates in rows of cards. Count every visible row.
        candidates=[]
        for y0,y1 in [(440,458),(620,638)]:
            for col in range(16):
                a=65+round(col*104.7); b=a+86
                if b>1740: continue
                if float((mask[y0:y1,a:b]>0).mean())>.12:
                    candidates.append((a,b,y0,y1))
        atomic_json(folder/'搜索校验.json',{'query':query,'ocr':text,'score':score,'cards':candidates})
        if len(candidates)!=1:
            raise ValueError(f'搜索结果不是唯一可确认角色: {len(candidates)}')
        a,b,y0,y1=candidates[0]
        if y0!=440: raise ValueError('唯一结果未在第一行，布局不符')
        self.click((a+b)//2,370)
        time.sleep(.8)
        return self.detail_ready()

    def equipment(self, index, allowed, folder):
        if not self.args.legacy_ocr:
            return self.equipment_fast(index,allowed,folder)
        self.click(*SLOT_POINTS[index])
        parsed, last = [], None
        for attempt in range(3):
            img = self.shot()
            img.crop((704,48,1092,743)).save(folder/f'{SLOTS[index]}-{attempt}.png')
            lines = self.ocr(img,(718,70,1068,647))
            atomic_json(folder/f'{SLOTS[index]}-{attempt}.json',lines)
            labels = ''.join(x['text'] for x in lines if x['y']<145)
            if not any(k in labels for k in SLOT_LABELS[index]):
                raise RuntimeError('装备弹窗/部位校验失败，停止输入；请检查证据截图')
            headers = [x['y'] for x in lines if '改造装备效果' in x['text']]
            if len(headers)!=1: raise RuntimeError('未确认改造装备效果区域，已停止')
            candidates = [x for x in lines if headers[0]+30<x['y']<headers[0]+115 and x['x']<1010]
            rows=[]
            for item in sorted(candidates,key=lambda x:x['y']):
                if rows and abs(item['y']-rows[-1][0]['y'])<9: rows[-1].append(item)
                else: rows.append([item])
            try:
                value = parse_rows(rows,allowed,self.args.confidence)
                parsed.append(value)
                if len(parsed)>1 and parsed[-1]==parsed[-2]:
                    # Click only the observed close button, never effect-change controls.
                    self.click(1048,74 if headers[0]<520 else 93)
                    return value
            except ValueError as e: last=str(e)
            time.sleep(.20)
        # Modal is confirmed, so close it before reporting uncertain OCR.
        self.click(1048,74 if headers[0]<520 else 93)
        raise ValueError(last or '连续两帧识别不一致')

    def equipment_fast(self,index,allowed,folder):
        started=time.perf_counter()
        self.click(*SLOT_POINTS[index])
        previous=None; last=''; meta=None
        for attempt in range(4):
            img=self.shot()
            try:
                value,meta=self.fast.read(img,index,allowed,self.args.confidence)
                if previous is not None and previous[0]==value:
                    self.fast.confirm_equipment_level(previous[1], img, previous[2], meta, self.args.confidence)
                    img.crop(EQUIPMENT_PANEL_BOX).save(folder/f'{SLOTS[index]}.png')
                    meta['total_seconds']=time.perf_counter()-started
                    atomic_json(folder/f'{SLOTS[index]}.json',meta)
                    self.click(*meta['close'])
                    print(f'  {SLOTS[index]} {meta["total_seconds"]:.2f}s {value}',flush=True)
                    return value
                previous=(value,img,meta)
            except ValueError as e:
                previous=None; last=str(e)
            time.sleep(.10)
        img.crop((704,48,1092,743)).save(folder/f'{SLOTS[index]}-failed.png')
        # Never close an unconfirmed modal at guessed coordinates.
        if meta is not None: self.click(*meta['close'])
        raise RuntimeError('快速词条校验失败，停止: '+last)


def saved_level_issues(folder, name):
    for slot, label in SLOT_NAMES.items():
        review = read_object(folder / f'{slot}.json').get('equipment_level_review')
        if review:
            yield {'role': name, 'error': f'{label}：{review}'}


def main():
    p=argparse.ArgumentParser(description='NIKKE 装备词条本地OCR采集，保留原表')
    p.add_argument('--workbook',default=DEFAULT_BOOK)
    p.add_argument('--out',default='runs')
    p.add_argument('--title',default='胜利女神：新的希望')
    p.add_argument('--models',default='models',help='OCR 模型缓存目录')
    p.add_argument('--startup-delay',type=float,default=5.0)
    p.add_argument('--sequence',type=Path,help='已人工确认的角色切换顺序JSON；null表示跳过')
    modes=p.add_mutually_exclusive_group(required=True)
    modes.add_argument('--scan',action='store_true',help='从当前角色开始，向右遍历')
    modes.add_argument('--search',action='store_true',help='从已展开搜索框的角色列表按表格名单逐个搜索')
    modes.add_argument('--name',help='只采集当前角色，填写模板中的完整角色名')
    modes.add_argument('--replay',type=Path,help='不操作游戏，从records.json生成表格')
    p.add_argument('--limit',type=int,default=80)
    p.add_argument('--targets',help='搜索模式限定角色，用英文逗号分隔')
    p.add_argument('--delay',type=float,default=.30)
    p.add_argument('--name-samples',type=int,default=6)
    p.add_argument('--confidence',type=float,default=.90)
    p.add_argument('--legacy-ocr',action='store_true',help='使用原整窗OCR，供对照测试')
    p.add_argument('--overwrite',action='store_true',help='允许覆盖副本中原有数值')
    args=p.parse_args()
    wb,roles,allowed=template(args.workbook)
    run=Path(args.out)/time.strftime('%Y%m%d-%H%M%S')
    run.mkdir(parents=True,exist_ok=True)
    output=run/'NIKKE练度统计-自动采集.xlsx'
    records=json.loads(args.replay.read_text(encoding='utf-8')) if args.replay else {}
    errors=[]
    sequence=json.loads(args.sequence.read_text(encoding='utf-8')) if args.sequence else None
    try:
        if not args.replay:
            if args.name and canonical_role(args.name) not in roles:
                raise ValueError('角色名不存在。可选：'+ '、'.join(roles))
            desk=Desktop(args)
            if args.search:
                selected=[canonical_role(x) for x in args.targets.split(',')] if args.targets else list(roles)
                queries=search_queries(wb,roles)
                for i,name in enumerate(selected[:args.limit]):
                    if name not in roles: raise ValueError(f'未知角色: {name}')
                    folder=run/f'{i:03d}-{name}'; folder.mkdir()
                    t0=time.perf_counter()
                    try:
                        image=desk.select_search(queries[name],folder)
                    except ValueError as e:
                        errors.append({'role':name,'error':str(e)})
                        atomic_json(run/'待核对.json',errors)
                        continue
                    image.save(folder/'角色.png')
                    record={slot:desk.equipment(j,allowed,folder) for j,slot in enumerate(SLOTS)}
                    desk.detail_ready()
                    records[name]=record
                    errors.extend(saved_level_issues(folder, name))
                    atomic_json(run/'records.json',records)
                    export_book(args.workbook,output,records,args.overwrite)
                    atomic_json(folder/'耗时.json',{'seconds':time.perf_counter()-t0})
                    print(f'{name}: {time.perf_counter()-t0:.2f}s',flush=True)
                    desk.click(48,755); time.sleep(.4)
                return
            for i in range(len(sequence) if sequence is not None else (1 if args.name else args.limit)):
                if args.name or sequence is not None:
                    img=desk.detail_ready(); name=None; texts=[]
                else:
                    name,texts,img=desk.role(roles)
                name=canonical_role(args.name) if args.name else name
                if sequence is not None:
                    name=canonical_role(sequence[i]) if sequence[i] else None
                    if name and name not in roles: raise RuntimeError('顺序文件中的角色不在模板内')
                folder=run/f'{i:03d}-{name or "未匹配"}'
                folder.mkdir()
                img.save(folder/'角色.png')
                atomic_json(folder/'角色OCR.json',texts)
                if name and name in records:
                    print('再次遇到已采集角色，停止遍历。',flush=True)
                    break
                if name:
                    print(f'[{i+1}] 采集 {name}',flush=True)
                    record={}
                    try:
                        for j,slot in enumerate(SLOTS): record[slot]=desk.equipment(j,allowed,folder)
                        if not args.name and sequence is None:
                            after,_,_=desk.role(roles)
                            if after!=name: raise RuntimeError('采集前后角色身份不一致，停止')
                        records[name]=record
                        errors.extend(saved_level_issues(folder, name))
                        atomic_json(run/'records.json',records)
                        export_book(args.workbook,output,records,args.overwrite)
                    except ValueError as e:
                        print(f'跳过 {name}: {e}',flush=True)
                        errors.append({'index':i,'role':name,'error':str(e)})
                else:
                    errors.append({'index':i,'role':None,'ocr':texts,'error':'角色名未能唯一匹配'})
                    print(f'[{i+1}] 未匹配，保存截图后跳过',flush=True)
                atomic_json(run/'待核对.json',errors)
                if not args.name:
                    before=desk.shot().crop((1545,270,1745,390)).tobytes()
                    desk.click(1771,446)
                    if before==desk.shot().crop((1545,270,1745,390)).tobytes():
                        raise RuntimeError('切换角色后战力及属性区域未变化，停止以免错位')
        else:
            atomic_json(run/'records.json',records)
            export_book(args.workbook,output,records,args.overwrite)
    except (KeyboardInterrupt,Exception) as e:
        print(f'已停止: {type(e).__name__}: {e}',flush=True)
        errors.append({'error':f'{type(e).__name__}: {e}'})
        atomic_json(run/'待核对.json',errors)
    finally:
        atomic_json(run/'完成情况.json',{'已采集':list(records),'待核对':errors,
                    '未采集':[n for n in roles if n not in records]})
        print(f'结果目录: {run.resolve()}\n成功采集: {len(records)} 位。原表未修改。',flush=True)


if __name__=='__main__': main()
