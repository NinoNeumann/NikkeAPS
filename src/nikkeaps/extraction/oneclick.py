"""Hall-to-workbook automation with honest per-character end-to-end timing."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
import json
import time
import cv2
import numpy as np
from PIL import Image
from ..data import EQUIPMENT_PANEL_BOX, SLOTS as SLOT_NAMES
from ..paths import OCR_RESOURCES, application_root
from .character_progress import (COLLECTIBLE_BACK, COLLECTIBLE_ENTRY, COLLECTIBLE_PANEL,
                                 EQUIPMENT_TAB, SKILL_PANEL, SKILL_TAB, empty_collectible_badge,
                                 read_collectible, read_skill_levels, shift_box)
from .identity_cache import POWER_BOX,IdentityMismatch
from .nikke_extract import (Desktop,template,search_queries,norm,canonical_role,parse_rows,equipment_icon_crop,
                           atomic_json,export_book,DEFAULT_BOOK,SLOTS,SLOT_POINTS)
from .owned_roster import EquipmentLayoutUnavailable
LAST_REPORT=None


def equipment_heading_offset(image, heading):
    gray = np.asarray(image.convert('L'))
    scores = cv2.matchTemplate(gray[460:555, 1533:1655], heading, cv2.TM_CCOEFF_NORMED)
    _, score, _, (x, y) = cv2.minMaxLoc(scores)
    if score < .93 or abs(1533 + x - 1551) > 4:
        return None
    return 460 + y - 525


class FastDesktop(Desktop):
    def __init__(self,args):
        super().__init__(args)
        self.pg.PAUSE=0
        self.delay=0
        self.pool=ThreadPoolExecutor(max_workers=1)
        self.modal_retries=[]
        self.sidebar_offset = 0
        self.equipment_heading = None
        if getattr(args, 'all_owned', False):
            self.equipment_heading = cv2.imdecode(
                np.fromfile(OCR_RESOURCES / 'detail-equipment-heading.png', np.uint8), 0)
        self.slot_templates=[]
        for slot in SLOTS:
            p=OCR_RESOURCES/f'slot-{slot}.png'
            self.slot_templates.append(cv2.imdecode(np.fromfile(p,np.uint8),0))

    def panel_shot(self):
        """Capture only the equipment panel, mapped to the reference canvas."""
        self.check()
        from PIL import Image
        l,t,w,h=self.rect
        x0=l+round(700*w/1793); x1=l+round(1100*w/1793)
        y0=t+round(45*h/800); y1=t+round(745*h/800)
        raw=self.sct.grab({'left':x0,'top':y0,'width':x1-x0,'height':y1-y0})
        crop=Image.frombytes('RGB',(x1-x0,y1-y0),raw.rgb).resize((400,700))
        canvas=Image.new('RGB',(1793,800),(0,0,0)); canvas.paste(crop,(700,45))
        return canvas

    def click(self,x,y,hold=.04):
        self.move(x,y)
        self.last_click=time.perf_counter()
        self.pg.mouseDown()
        time.sleep(hold)
        self.pg.mouseUp()

    def move(self,x,y):
        self.check()
        l,t,w,h=self.rect
        px=l+round(x*w/1793); py=t+round(y*h/800)
        # Generate an actual mouse motion event. SetCursorPos alone can leave
        # Unity's input position stale until its next input update.
        sw=self.u.GetSystemMetrics(0); sh=self.u.GetSystemMetrics(1)
        self.u.mouse_event(0x8001,round(px*65535/(sw-1)),round(py*65535/(sh-1)),0,0)
        time.sleep(.018)

    def wait_line(self,box,word,timeout=8):
        words = (word,) if isinstance(word, str) else word
        deadline=time.perf_counter()+timeout
        while True:
            img=self.shot()
            try:
                text,score=self.fast.line(img,box)
                if score >= .85 and any(marker in text for marker in words): return img
            except ValueError: pass
            if time.perf_counter()>deadline: raise RuntimeError(f'页面超时: {word}')
            time.sleep(.03)

    def navigate(self,source_box,source_word,point,target_box,target_word,timeout=10):
        deadline=time.perf_counter()+timeout; next_click=0
        while True:
            image=self.shot()
            try:
                target,prob=self.fast.line(image,target_box)
                if target_word in target and prob>=.85: return image
            except ValueError: pass
            if time.perf_counter()>deadline: raise RuntimeError(f'导航超时: {source_word} → {target_word}')
            if time.perf_counter()>=next_click:
                try:
                    source,prob=self.fast.line(image,source_box)
                    if source_word in source and prob>=.85:
                        self.click(*point,.08)
                        next_click=time.perf_counter()+1.2
                except ValueError: pass
            time.sleep(.03)

    def from_hall(self):
        # Recognize the hall by its Ark tile, not the footer label (the footer
        # also exists on the roster). If rerun on the roster, return to hall.
        img=self.shot()
        modal=False
        try:self.fast.locate(img);modal=True
        except ValueError:
            try:self.fast.locate_tier9(img);modal=True
            except ValueError:
                try:self.fast.locate_empty(img);modal=True
                except ValueError:pass
        if modal:
            for index in range(4):
                try:
                    _,proof=self.fast.read(img,index,self.allowed,self.args.confidence)
                    self.click(*proof['close']);break
                except ValueError:continue
            else:raise RuntimeError('启动时装备弹窗无法确认，停止')
            img=self.detail_frame()
        title,score=self.fast.line(img,(16,46,82,72))
        if '妮姬' in title and score>=.85:
            self.click(896,740,.08)
        elif '详细' in title and score>=.85:
            self.click(117,755,.08)
        self.wait_line((1160,529,1235,565),'方舟',8)
        self.hall_confirmed=True
        self.navigate((1160,529,1235,565),'方舟',(744,740),(16,46,82,72),'妮姬')
        self.navigate((16,46,82,72),'妮姬',(713,187),(745,239,984,268),'搜索')
        time.sleep(.3)

    def search_card(self,query,folder,elements=None):
        import pyperclip
        before=self.wait_line((16,46,82,72),'妮姬')
        old_text,old_prob=self.fast.line(before,(745,239,984,268))
        old_portrait=cv2.resize(np.asarray(before)[330:420,60:1740],(168,9)).astype(float)
        query_changed=norm(old_text)!=norm(query)
        for typing_attempt in range(3):
            self.click(855,254,.08)
            time.sleep(.15)
            self.pg.PAUSE=.01
            try:
                self.pg.keyDown('ctrl'); self.pg.keyDown('a'); time.sleep(.04)
                self.pg.keyUp('a'); self.pg.keyUp('ctrl')
                pyperclip.copy(query)
                self.pg.keyDown('ctrl'); self.pg.keyDown('v'); time.sleep(.04)
                self.pg.keyUp('v'); self.pg.keyUp('ctrl')
            finally: self.pg.PAUSE=0
            # Unity draws its cursor into the captured frame. Keep it away
            # from the text, and allow the pasted field to render first.
            self.click(1110,235)
            time.sleep(.06)
            rendered_until=time.perf_counter()+.5
            while True:
                img=self.shot(); text,score=self.fast.line(img,(745,239,984,268))
                if norm(text)==norm(query) and score>=.85:break
                # Centered text with large empty margins can lose the first
                # glyph. Read its actual ink bounds; still require exact text.
                gray=np.asarray(img.convert('L'))
                ys,xs=np.where(gray[242:266,755:976]<110)
                if len(xs):
                    box=(755+int(xs.min())-3,242+int(ys.min())-2,
                         755+int(xs.max())+4,242+int(ys.max())+3)
                    text,score=self.fast.line(img,box)
                    if norm(text)==norm(query) and score>=.85:break
                if time.perf_counter()>rendered_until:break
                time.sleep(.03)
            if norm(text)==norm(query) and score>=.85: break
            time.sleep(.2)
        else: raise RuntimeError(f'搜索文字不符: {query}/{text}')
        self.click(1028,254)
        # Filtering is outside the measured character interval. Wait for card
        # portrait region to settle; still insist on a unique visible result.
        time.sleep(.35)
        last=None; last_cards=None; stable=0; began=time.perf_counter(); deadline=began+3
        while True:
            img=self.shot(); a=np.asarray(img)
            cards=[]
            for row,y in enumerate((440,620)):
                for col in range(16):
                    x=65+round(col*104.7)
                    hsv=cv2.cvtColor(a[y:y+18,x:x+86],cv2.COLOR_RGB2HSV)
                    mask=cv2.inRange(hsv,np.array([10,90,100]),np.array([45,255,255]))
                    if float((mask>0).mean())>.12: cards.append((col,row))
            region=a[330:420,60:1740]
            fingerprint=cv2.resize(region,(168,9))
            changed=not query_changed or np.abs(fingerprint.astype(float)-old_portrait).mean()>1.0
            diff=999 if last is None else np.abs(fingerprint.astype(float)-last).mean()
            stable=stable+1 if diff<8 and cards==last_cards else 0
            last=fingerprint.astype(float); last_cards=cards
            if stable>=2 and changed and time.perf_counter()-began>=.65 and (cards or time.perf_counter()-began>2): break
            if time.perf_counter()>deadline: raise RuntimeError('筛选结果没有稳定')
            time.sleep(.05)
        img.save(folder/'搜索.png')
        matches=cards
        nameplate_scores=[];name_matches=[]
        if len(cards)>1:
            for col,row in cards:
                shift=round(col*104.7);dy=row*180
                label,lp=self.fast.line(img,(84+shift,436+dy,151+shift,458+dy))
                # A visible colon belongs to a variant name, even when the
                # suffix is clipped by the card. Do not strip that evidence.
                same_variant=(':' in label or '：' in label)==(':' in query or '：' in query)
                exact=norm(label)==norm(query) and lp>=.90 and same_variant and not any(
                    c in label for c in '.…')
                nameplate_scores.append({'card':[col,row],'text':label,'score':lp,'exact':exact})
                if exact:name_matches.append((col,row))
            if len(name_matches)==1:matches=name_matches
        element_scores=[]
        if len(cards)>1 and elements and len(name_matches)!=1:
            matches=[]
            for col,row in cards:
                shift=round(col*104.7); yshift=row*180
                roi=a[302+yshift:332+yshift,66+shift:91+shift]
                fits={}
                for element in elements:
                    p=OCR_RESOURCES/f'element-{element}.png'
                    ref=cv2.imdecode(np.fromfile(p,np.uint8),cv2.IMREAD_COLOR)
                    fits[element]=float(cv2.matchTemplate(cv2.cvtColor(roi,cv2.COLOR_RGB2BGR),ref,
                                                         cv2.TM_CCOEFF_NORMED)[0,0])
                element_scores.append({'card':[col,row],'scores':fits})
                if max(fits.values(),default=0)>=.80: matches.append((col,row))
            ranked=sorted(element_scores,key=lambda x:max(x['scores'].values(),default=0),reverse=True)
            if len(ranked)>1:
                margin=max(ranked[0]['scores'].values())-max(ranked[1]['scores'].values())
                if margin<.15: matches=[]
        atomic_json(folder/'搜索.json',{'query':query,'cards':cards,'matches':matches,
                    'nameplate_scores':nameplate_scores,
                    'element_scores':element_scores,'field':text,'score':score,
                    'typing_attempts':typing_attempt+1,'query_changed':query_changed,
                    'portrait_changed':bool(changed),'filter_wait_s':time.perf_counter()-began})
        if len(matches)!=1: raise ValueError(f'搜索返回{len(cards)}张卡片，无法唯一确认目标: {len(matches)}')
        col,row=matches[0]
        return (108+round(col*104.7),370+row*180)

    def detail_frame(self):
        if self.equipment_heading is not None:
            previous = None
            deadline = time.perf_counter() + 12
            while time.perf_counter() < deadline:
                image = self.shot()
                offset = equipment_heading_offset(image, self.equipment_heading)
                if offset is not None and offset == previous:
                    try:
                        title, score = self.fast.line(image, (16, 46, 115, 72))
                    except ValueError:
                        title, score = '', 0
                    if '详细' in title and score >= .85:
                        self.sidebar_offset = offset
                        return image
                previous = offset
                time.sleep(.08)
            raise EquipmentLayoutUnavailable('无法确认角色装备栏位置')
        return self.wait_line((1548,520,1625,546),'装备',15)

    def capture_skill_levels(self, folder):
        frames = self.capture_skill_frames()
        if frames is None:
            return {}
        levels = read_skill_levels(self.fast, *frames, self.args.confidence)
        if levels:
            frames[1].crop((1488, 517, 1751, 717)).save(folder / '技能.png')
        return levels

    def capture_skill_frames(self):
        opened = False
        offset = self.sidebar_offset
        try:
            self.detail_frame()
            offset = self.sidebar_offset
            self.wait_line(shift_box(SKILL_TAB, offset), '技能', 2)
            self.click(1515, 599 + offset)
            opened = True
            skill_panel = shift_box(SKILL_PANEL, offset)
            self.wait_line(skill_panel, '技能', 2)
            # The panel title appears while the three skill badges are still entering.
            time.sleep(.28)
            first = self.wait_line(skill_panel, '技能', 2)
            time.sleep(.12)
            second = self.wait_line(skill_panel, '技能', 2)
            return first, second
        except (RuntimeError, ValueError) as error:
            print(f'技能等级待核对: {error}', flush=True)
        finally:
            if opened:
                try:
                    self.wait_line(shift_box(EQUIPMENT_TAB, offset), '装备', 2)
                    self.click(1515, 552 + offset)
                    self.detail_frame()
                except (RuntimeError, ValueError) as error:
                    if getattr(self.args, 'all_owned', False):
                        raise RuntimeError('读取技能后无法确认已返回装备页') from error
                    print(f'装备页恢复待核对: {error}', flush=True)

    def capture_collectible(self, folder):
        frames = self.capture_collectible_frames()
        if frames is None:
            return {}
        if len(frames) == 1:
            return {'state': 'not_equipped'}
        record = read_collectible(self.fast, *frames, self.args.confidence)
        if record:
            frames[1].crop((698, 104, 1101, 710)).save(folder / '收藏品.png')
        return record

    def capture_collectible_frames(self):
        opened = False
        try:
            labels = ('收藏品', '珍藏品')
            entry = self.detail_frame()
            if empty_collectible_badge(entry):
                time.sleep(.08)
                proof = self.shot()
                if empty_collectible_badge(proof):
                    return (proof,)
            self.wait_line(COLLECTIBLE_ENTRY, labels, 1)
            self.click(44, 193)
            opened = True
            first = self.wait_line(COLLECTIBLE_PANEL, labels, 4)
            time.sleep(.12)
            second = self.wait_line(COLLECTIBLE_PANEL, labels, 3)
            return first, second
        except (RuntimeError, ValueError) as error:
            print(f'收藏品等级待核对: {error}', flush=True)
        finally:
            if opened:
                try:
                    self.wait_line(COLLECTIBLE_BACK, '返回', 2)
                    self.click(59, 750)
                    self.detail_frame()
                except (RuntimeError, ValueError) as error:
                    if getattr(self.args, 'all_owned', False):
                        raise RuntimeError('读取收藏品后无法确认已返回角色页') from error
                    print(f'角色页恢复待核对: {error}', flush=True)

    def overview(self,folder):
        """Clear the search and keep only fully visible cards on this page."""
        self.wait_line((16,46,82,72),'妮姬')
        self.click(990,254,.08)
        self.wait_line((745,239,984,268),'搜索',4)
        time.sleep(.7)
        img=self.shot();a=np.asarray(img);cards=[]
        for row,y in enumerate((440,620)):
            for col in range(16):
                x=65+round(col*104.7)
                hsv=cv2.cvtColor(a[y:y+18,x:x+86],cv2.COLOR_RGB2HSV)
                mask=cv2.inRange(hsv,np.array([10,90,100]),np.array([45,255,255]))
                if float((mask>0).mean())>.12:cards.append((col,row))
        img.save(folder/'总览.png')
        return img,cards

    def return_list(self):
        """Do not issue Back while the last equipment close still eats input."""
        self.wait_line((16,46,110,72),'详细',3)
        self.click(48,755,.08)
        started=time.perf_counter(); retried=False
        while True:
            img=self.shot()
            text,score=self.fast.line(img,(16,46,110,72))
            if '妮姬' in text and score>=.85: return time.perf_counter()-started
            if time.perf_counter()-started>.8 and not retried and '详细' in text and score>=.85:
                self.click(48,755,.10); retried=True
            if time.perf_counter()-started>5: raise RuntimeError('返回角色列表超时')
            time.sleep(.03)

    def visual_modal(self,img,index):
        try:x,y,score=self.fast.locate(img)
        except ValueError:
            try:x,y,score=self.fast.locate_tier9(img)
            except ValueError:
                x,y,score=self.fast.locate_empty(img);dx=x-883;dy=y-109
                pixels=np.asarray(img)
                return [1072+dx,118+dy],pixels[153+dy:239+dy,736+dx:966+dx]
            pixels=np.asarray(img)
            return [x+178,y+11],pixels[y:y+54,x-122:x+53]
        if score<.90: raise ValueError('弹窗文字尚不可辨认')
        dx=x-818
        sx,sy,fit=self.fast.locate_slot(img,index)
        gray=cv2.cvtColor(np.asarray(img),cv2.COLOR_RGB2GRAY)
        return [1048+dx,sy-20],gray[y+52:y+126,795+dx:1004+dx]

    def stable_modal(self,index,timeout=2):
        started=time.perf_counter(); deadline=started+timeout
        previous=None; previous_img=None; previous_at=0; retries=0
        interval=getattr(self,'current_retry_interval',.65);next_retry=started+interval
        last_error='';valid_frames=0;last_diff=None
        while True:
            img=self.shot() if self.args.full_capture else self.panel_shot()
            try:
                close,roi=self.visual_modal(img,index)
                valid_frames+=1
                last_diff=float(np.abs(previous.astype(float)-roi.astype(float)).mean()) if (
                    previous is not None and previous.shape==roi.shape) else None
                same=previous is not None and previous.shape==roi.shape and float(
                    np.abs(previous.astype(float)-roi.astype(float)).mean())<.8
                if same and time.perf_counter()-previous_at>=.03:
                    return previous_img,img,close
                if not same:
                    previous=roi.copy(); previous_img=img;previous_at=time.perf_counter()
            except ValueError as e:previous=None;last_error=str(e)
            if retries<4 and time.perf_counter()>next_retry:
                # A character transition can show the new power before its
                # input lock releases. Retry only on the proved detail page,
                # with no equipment overlay, and include the wait in timing.
                detail=self.shot(); pixels=np.asarray(detail)
                white=[float(np.median(pixels[y:y+6,x:x+6]))
                       for x,y in [(1740,300),(1720,250)]]
                label,prob=self.fast.line(detail,shift_box((1548,520,1625,546),self.sidebar_offset))
                if '装备' in label and prob>=.90 and white[0]>230 and white[1]>235:
                    x,y=SLOT_POINTS[index]
                    self.click(x,y+self.sidebar_offset);retries+=1
                    self.modal_retries.append({'slot':SLOTS[index],'at':self.last_click})
                next_retry=time.perf_counter()+interval
            if time.perf_counter()>deadline:
                img.crop((704,48,1092,743)).save(self.active_folder/f'{SLOTS[index]}-timeout.png')
                atomic_json(self.active_folder/f'{SLOTS[index]}-timeout.json',{
                    'last_error':last_error,'valid_frames':valid_frames,'last_pixel_difference':last_diff,
                    'retry_interval':interval,'retries':retries})
                raise RuntimeError(f'{SLOTS[index]} 弹窗未稳定: {last_error}')
            time.sleep(.008)

    def confirm_pair(self,images,index,allowed,reader=None):
        reader = reader or self.fast
        first,meta1=reader.read(images[0],index,allowed,self.args.confidence)
        second,meta2=reader.read(images[1],index,allowed,self.args.confidence)
        if first!=second: raise ValueError('两帧词条不一致')
        reader.confirm_equipment_level(images[0], images[1], meta1, meta2, self.args.confidence)
        return first,meta2

    def close_captured_modal(self, point):
        self.click(*point)
        deadline = time.perf_counter() + 2
        while True:
            shot = self.shot() if self.args.full_capture else self.panel_shot()
            for locate in (self.fast.locate, self.fast.locate_tier9, self.fast.locate_empty):
                try:
                    locate(shot)
                    break
                except ValueError:
                    continue
            else:
                return
            if time.perf_counter() > deadline:
                raise RuntimeError('关闭装备弹窗超时')
            time.sleep(.008)

    def collect(self,point,allowed,folder,expected_power=None,start_time=None,navigation='list_entry'):
        if point is not None:self.click(*point)
        start=self.last_click if start_time is None else start_time
        retry_start=len(self.modal_retries)
        self.active_folder=folder
        self.current_retry_interval=self.args.modal_retry_interval if navigation=='detail_arrow' else .65
        ready=self.detail_frame(); detail_at=time.perf_counter()
        if expected_power is not None:
            deadline=time.perf_counter()+3
            while True:
                ready=self.shot()
                actual,prob=self.fast.line(ready,POWER_BOX)
                if actual==expected_power and prob>=.90:break
                if time.perf_counter()>deadline:raise IdentityMismatch('角色战力与身份缓存不符，重新按姓名确认')
                time.sleep(.01)
            detail_at=time.perf_counter()
        reference=np.asarray(ready)
        self.detail_white_reference=[float(np.median(reference[y:y+6,x:x+6]))
                                     for x,y in [(1740,300),(1720,250)]]
        frames=[]; pairs=[]; jobs=[]; events=[]
        for i,slot in enumerate(SLOTS):
            self.click(*SLOT_POINTS[i]); opened=self.last_click
            a,b,close=self.stable_modal(i)
            captured=time.perf_counter()
            frames.append(b)
            pairs.append((a,b))
            jobs.append(self.pool.submit(self.confirm_pair,(a,b),i,allowed))
            events.append({'slot':slot,'open_at':opened-start,'captured_at':captured-start})
            if i!=3:
                self.close_captured_modal(close)
        record={}; metas=[]
        try:
            for i,job in enumerate(jobs):
                value,meta=job.result(); record[SLOTS[i]]=value; metas.append(meta)
        except Exception:
            for slot,image in zip(SLOTS,frames):
                image.crop((704,48,1092,743)).save(folder/f'{slot}-failed.png')
            for slot,pair in zip(SLOTS,pairs):
                for frame_index,image in enumerate(pair):
                    image.crop((704,48,1092,743)).save(folder/f'{slot}-failed-{frame_index}.png')
            atomic_json(folder/'耗时.json',{'entry_to_failure_s':time.perf_counter()-start,
                         'all_passed':False,'detail_ready_s':detail_at-start,'events':events})
            raise
        finished=time.perf_counter()
        timing={'entry_to_all_four_confirmed_s':finished-start,
                'detail_ready_s':detail_at-start,'events':events,
                'all_passed':True,'target_s':2.0,'under_2s':finished-start<2.0,
                'modal_retries':[{'slot':e['slot'],'at_s':e['at']-start}
                                 for e in self.modal_retries[retry_start:]],
                'navigation_mode':navigation}
        level_reviews = [f'{SLOT_NAMES[slot]}：{meta["equipment_level_review"]}'
                         for slot, meta in zip(SLOTS, metas) if meta.get('equipment_level_review')]
        if level_reviews:
            timing['equipment_level_reviews'] = level_reviews
        # End timestamp precedes only evidence saving, exporting and return UI.
        atomic_json(folder/'耗时.json',timing)
        for index, (slot, image, meta) in enumerate(zip(SLOTS, frames, metas)):
            image.crop(EQUIPMENT_PANEL_BOX).save(folder/f'{slot}.png')
            atomic_json(folder/f'{slot}.json',meta)
            if meta.get('kind') != 'unequipped':
                # The detail frame is in the same calibrated coordinate space as
                # the slot clicks. Crop the tile before any popup obscures it.
                equipment_icon_crop(ready,index).save(folder/f'{slot}-icon.png')
        ready.save(folder/'角色.png')
        reference=np.asarray(ready)
        self.detail_white_reference=[float(np.median(reference[y:y+6,x:x+6]))
                                     for x,y in [(1740,300),(1720,250)]]
        self.click(*metas[-1]['close'])
        skills = self.capture_skill_levels(folder)
        collectible = self.capture_collectible(folder)
        if skills or collectible:
            atomic_json(folder / '角色养成.json', {'skills': skills, 'collectible': collectible})
        return record,timing

    def next_character(self):
        # The last equipment close must have released the dimming overlay.
        deadline=time.perf_counter()+2
        while True:
            image=self.shot()
            pixels=np.asarray(image)
            white=[float(np.median(pixels[y:y+6,x:x+6])) for x,y in [(1740,300),(1720,250)]]
            if white[0]>230 and white[1]>235:break
            if time.perf_counter()>deadline:raise RuntimeError('详情页遮罩未消失')
            time.sleep(.01)
        self.click(1771,446)
        return self.last_click


def main():
    global LAST_REPORT
    p=argparse.ArgumentParser(description='从大厅一键采集装备词条')
    p.add_argument('--workbook',default=DEFAULT_BOOK)
    p.add_argument('--targets',help='可选：限定测试角色，英文逗号分隔')
    p.add_argument('--all-owned', action='store_true', help='按国服游戏列表顺序采集全部已拥有角色')
    p.add_argument('--ocr-workers', type=int, choices=(1, 2, 3), default=1,
                   help='全部导入在后台使用的并行识别工作数')
    p.add_argument('--owned-limit', type=int, help=argparse.SUPPRESS)
    p.add_argument('--owned-retry', type=Path, help='只采集指定全量批次中尚未确认的角色，结果生成新批次')
    p.add_argument('--out',default='runs')
    p.add_argument('--models',default='models')
    p.add_argument('--title',default='胜利女神：新的希望')
    p.add_argument('--confidence',type=float,default=.90)
    p.add_argument('--startup-delay',type=float,default=0)
    p.add_argument('--autofocus',action=argparse.BooleanOptionalAction,default=True)
    p.add_argument('--auto-layout',action=argparse.BooleanOptionalAction,default=True)
    p.add_argument('--check-startup',action='store_true',help='只验证启动、窗口布局、前台焦点和截图，然后退出')
    p.add_argument('--roster',action='store_true',help='调试：已在展开搜索框的列表')
    p.add_argument('--overwrite',action='store_true')
    p.add_argument('--full-capture',action='store_true',help='A/B对照：使用旧的整窗弹窗截图')
    p.add_argument('--group-query',help='实验：共用一次搜索并在详情内切换；身份不明时停止')
    p.add_argument('--identity-cache',default='cache/identities')
    p.add_argument('--roster-first',action='store_true',help='实验：先按身份缓存采集当前列表内可见角色')
    p.add_argument('--modal-retry-interval',type=float,default=.65,
                   help='已确认详情页、无遮罩时的装备点击重试间隔（秒）')
    args=p.parse_args(); args.delay=0
    if args.all_owned and (args.targets or args.roster_first or args.group_query or args.roster):
        p.error('游戏内全部导入不能与模板指定角色或实验遍历选项同时使用')
    if args.owned_limit is not None and (not args.all_owned or args.owned_limit < 1):
        p.error('采集数量上限只用于全量模式诊断，且必须大于零')
    if args.owned_retry is not None and (not args.all_owned or args.owned_limit is not None):
        p.error('补采必须使用游戏内全量模式，且不能同时限制数量')
    if not .10<=args.modal_retry_interval<=1.0:p.error('重试间隔必须在0.10至1.0秒之间')
    if args.roster_first and args.group_query:p.error('列表优先与单个分组搜索不能同时使用')
    if args.check_startup:
        desk=None
        try:
            desk=FastDesktop(args)
            root=application_root()
            folder=root/'logs';folder.mkdir(exist_ok=True)
            desk.shot().save(folder/'startup-check.png')
            print(f'启动预检通过：游戏已在前台，截图边界{desk.rect}。未进行角色点击或写表。',flush=True)
            return 0
        finally:
            if desk:desk.pool.shutdown(wait=True,cancel_futures=True)
    wall_start=time.perf_counter()
    wb,roles,allowed=template(args.workbook); queries=search_queries(wb,roles)
    selected=list(dict.fromkeys(canonical_role(x) for x in args.targets.split(','))) if args.targets else list(roles)
    if any(n not in roles for n in selected): raise ValueError('名单含表格外角色')
    run=Path(args.out)/datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    run.mkdir(parents=True); records={}; timing=[]; errors=[]; desk=None;fallback_started={}
    if args.all_owned:
        from .owned_batch import run_owned

        desk = FastDesktop(args)
        desk.allowed = allowed
        try:
            code, LAST_REPORT = run_owned(desk, wb, roles, allowed, run, wall_start)
            return code
        finally:
            desk.pool.shutdown(wait=True, cancel_futures=True)
    io_pool=ThreadPoolExecutor(max_workers=1); exports=[]
    try:
        desk=FastDesktop(args)
        desk.allowed=allowed
        from .identity_cache import IdentityCache
        identity=IdentityCache(args.identity_cache,desk.fast)
        if not args.roster: desk.from_hall()
        setup_s=time.perf_counter()-wall_start
        if args.roster_first and identity.entries:
            from .roster_plan import segments
            overview=run/'overview';overview.mkdir()
            image,cards=desk.overview(overview);plan=[]
            for col,row in cards:
                name,scores=identity.identify(image,col,row,.85,.25)
                plan.append({'card':[col,row],'role':name,'scores':scores})
            from collections import Counter
            powers_count=Counter(entry['power'] for entry in identity.entries.values())
            eligible={name for name in selected if name in identity.entries
                      and powers_count[identity.entries[name]['power']]==1}
            groups=segments(plan,eligible)
            atomic_json(overview/'计划.json',{'cards':plan,'segments':groups})
            rechecks=[]
            for group in groups:
                names=[item['role'] for item in group]
                powers=[identity.entries[name]['power'] for name in names]
                if len(set(powers))!=len(powers):continue
                returned=False
                for j,item in enumerate(group):
                    name=item['role'];col,row=item['card']
                    if j==0:
                        live=desk.wait_line((16,46,82,72),'妮姬')
                        actual,scores=identity.identify(live,col,row,.85,.25)
                        if actual!=name:raise RuntimeError('列表位置或头像发生变化，停止')
                        point=(108+round(col*104.7),370+row*180);start=None
                    else:point=None;start=desk.next_character()
                    folder=run/f'{selected.index(name):03d}-{name}';folder.mkdir()
                    try:
                        value,measure=desk.collect(point,allowed,folder,powers[j],start,
                                                  'list_entry' if j==0 else 'detail_arrow')
                    except IdentityMismatch as e:
                        fallback_started[name]=desk.last_click
                        rechecks.append({'role':name,'reason':str(e)})
                        atomic_json(overview/'缓存回退.json',rechecks)
                        # The mismatch is raised before opening any equipment.
                        # Return from the proved detail page; the normal search
                        # pass below will collect and refresh this identity.
                        desk.return_list();returned=True;break
                    records[name]=value;measure['role']=name;timing.append(measure)
                    atomic_json(run/'records.json',records);atomic_json(run/'timing.json',timing)
                    exports.append(io_pool.submit(export_book,args.workbook,
                        run/'NIKKE练度统计-自动采集.xlsx',dict(records),args.overwrite))
                    print(f'{name}: {measure["entry_to_all_four_confirmed_s"]:.3f}s {measure["navigation_mode"]}',flush=True)
                if not returned:desk.return_list()
        if args.group_query:
            group=run/'group';group.mkdir()
            try:desk.search_card(args.group_query,group)
            except ValueError:pass
            proof=json.loads((group/'搜索.json').read_text(encoding='utf-8'))
            image=Image.open(group/'搜索.png').convert('RGB')
            plan=[]
            for col,row in proof['cards']:
                name,scores=identity.identify(image,col,row)
                plan.append({'card':[col,row],'role':name,'scores':scores})
            atomic_json(group/'身份计划.json',plan)
            # Only contiguous, fully identified requested characters are eligible.
            indexes=[i for i,p in enumerate(plan) if p['role'] in selected]
            if len(indexes)<2 or indexes!=list(range(min(indexes),max(indexes)+1)):
                raise RuntimeError('没有至少两位连续且可验证的目标，分组未执行')
            powers=[identity.entries[plan[i]['role']]['power'] for i in indexes]
            if len(set(powers))!=len(powers):raise RuntimeError('角色战力重复，分组未执行')
            for j,index in enumerate(indexes):
                name=plan[index]['role']; folder=run/f'{j:03d}-{name}';folder.mkdir()
                if j==0:
                    col,row=plan[index]['card'];point=(108+round(col*104.7),370+row*180);start=None
                else: point=None; start=desk.next_character()
                value,measure=desk.collect(point,allowed,folder,powers[j],start,
                                          'list_entry' if j==0 else 'detail_arrow')
                records[name]=value;measure['role']=name;timing.append(measure)
                atomic_json(run/'records.json',records);atomic_json(run/'timing.json',timing)
                exports.append(io_pool.submit(export_book,args.workbook,
                    run/'NIKKE练度统计-自动采集.xlsx',dict(records),args.overwrite))
                print(f'{name}: {measure["entry_to_all_four_confirmed_s"]:.3f}s {measure["navigation_mode"]}',flush=True)
            desk.return_list()
        for i,name in enumerate(selected):
            if name in records:continue
            cycle_start=time.perf_counter()
            folder=run/f'{i:03d}-{name}'; folder.mkdir(exist_ok=True)
            try: point=desk.search_card(queries[name],folder,{s for s,_,_ in roles[name]})
            except ValueError as e:
                errors.append({'role':name,'error':str(e)}); continue
            search_s=time.perf_counter()-cycle_start
            value,measure=desk.collect(point,allowed,folder,
                start_time=fallback_started.get(name),
                navigation='cache_recheck' if name in fallback_started else 'list_entry')
            records[name]=value; measure['role']=name; timing.append(measure)
            identity.learn(name,folder,queries[name])
            measure['search_and_list_wait_s']=search_s
            measure['cycle_before_return_s']=time.perf_counter()-cycle_start
            atomic_json(run/'records.json',records)
            atomic_json(run/'timing.json',timing)
            exports.append(io_pool.submit(export_book,args.workbook,
                run/'NIKKE练度统计-自动采集.xlsx',dict(records),args.overwrite))
            print(f'{name}: {measure["entry_to_all_four_confirmed_s"]:.3f}s '
                  f'{"达标" if measure["under_2s"] else "未达标"}',flush=True)
            measure['return_list_s']=desk.return_list()
            measure['cycle_total_s']=time.perf_counter()-cycle_start
            atomic_json(run/'timing.json',timing)
    except (Exception,KeyboardInterrupt) as e:
        errors.append({'error':f'{type(e).__name__}: {e}'})
        if desk:
            try: desk.shot().save(run/'停止时.png')
            except Exception: pass
        print('停止:',type(e).__name__,str(e),flush=True)
    finally:
        if desk: desk.pool.shutdown(wait=True,cancel_futures=True)
        io_pool.shutdown(wait=True)
        for future in exports:
            try: future.result()
            except Exception as e: errors.append({'写表失败':str(e)})
        errors.extend({'role': measure['role'], 'error': review}
                      for measure in timing for review in measure.get('equipment_level_reviews', ()))
        LAST_REPORT={'已采集':list(records),'未采集':[n for n in selected if n not in records],
                    '待核对':errors,'timing':timing,'大厅入口已验证':bool(desk and getattr(desk,'hall_confirmed',False)),
                    '两秒目标达标':bool(timing) and all(t['under_2s'] for t in timing),
                    '整批总耗时秒':time.perf_counter()-wall_start,
                    '启动和大厅导航秒':locals().get('setup_s'),
                    '弹窗截图模式':'full' if args.full_capture else 'panel',
                    '列表优先模式':args.roster_first,'装备重试间隔秒':args.modal_retry_interval,
                    '计时口径':'进入角色详情的鼠标按下至四件装备OCR全部校验完成',
                    '结果目录':str(run.resolve())}
        atomic_json(run/'完成情况.json',LAST_REPORT)
        print(f'已采集 {len(records)}/{len(selected)} 位；未采集 {len(selected)-len(records)} 位。',flush=True)
        print('结果:',run.resolve(),flush=True)
    return 1 if errors else 0


def cli():
    from .desktop_worker import collector_lock

    with collector_lock():
        return main()


if __name__ == '__main__':
    raise SystemExit(cli())
