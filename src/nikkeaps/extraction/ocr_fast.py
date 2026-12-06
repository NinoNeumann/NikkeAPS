"""Targeted OCR for the observed NIKKE desktop layout (1793 x 800).

Template locates the effect panel; OCR verifies the equipment slot and reads
three complete rows. No fuzzy number correction or nearest-tier guessing.
"""
import re
import time
import cv2
import numpy as np

from ..data import equipment_panel_close
from ..paths import OCR_RESOURCES


class FastEquipmentOCR:
    def __init__(self, engine, parser):
        self.engine, self.parser = engine, parser
        path=OCR_RESOURCES/'overload-header.png'
        self.anchor=cv2.imdecode(np.fromfile(path,dtype=np.uint8),cv2.IMREAD_GRAYSCALE)
        if self.anchor is None: raise RuntimeError(f'定位模板缺失: {path}')
        self.tier9=cv2.imdecode(np.fromfile(OCR_RESOURCES/'tier9.png',dtype=np.uint8),
                                cv2.IMREAD_GRAYSCALE)
        self.slot_refs=[cv2.imdecode(np.fromfile(OCR_RESOURCES/f'slot-{s}.png',
                        dtype=np.uint8),cv2.IMREAD_GRAYSCALE) for s in ('head','body','arms','feet')]
        self.empty_ref=cv2.imdecode(np.fromfile(OCR_RESOURCES/'empty-header.png',
                                   dtype=np.uint8),cv2.IMREAD_GRAYSCALE)
        self.empty_slots=[cv2.imdecode(np.fromfile(OCR_RESOURCES/f'empty-slot-{s}.png',
                          dtype=np.uint8),0) for s in ('head','body','arms','feet')]
        self.empty_slots_full=[cv2.imdecode(np.fromfile(OCR_RESOURCES/f'empty-slot-{s}-full.png',
                               dtype=np.uint8),0) for s in ('head','body','arms','feet')]

    def line(self, image, box, scale=3):
        crop=image.crop(tuple(int(x) for x in box))
        crop=crop.resize((crop.width*scale,crop.height*scale))
        out=self.engine(np.asarray(crop)[:,:,::-1].copy(),
                        use_det=False,use_cls=False,use_rec=True)
        if not out.txts or len(out.txts)!=1:
            raise ValueError('单行文字未识别')
        return str(out.txts[0]),float(out.scores[0])

    def read_equipment_level(self, image, metadata, confidence=.90, *, scale=3):
        """Read the two digits printed on the equipment tile's lower left."""
        close = equipment_panel_close(metadata)
        if metadata.get("kind") == "unequipped" or close is None:
            return None
        x, y = close
        box = (x - 186, y + 83, x - 169, y + 103)
        if not (0 <= box[0] < box[2] <= image.width and 0 <= box[1] < box[3] <= image.height):
            return None
        try:
            text, score = self.line(image, box, scale)
        except ValueError:
            return None
        if score >= confidence and re.fullmatch(r"[0-9]{2}", text.strip()):
            return int(text), score
        return None

    def confirm_equipment_level(self, first, second, first_metadata, second_metadata, confidence=.90):
        first_level = self.read_equipment_level(first, first_metadata, 0)
        second_level = self.read_equipment_level(second, second_metadata, 0, scale=4)
        if (first_level is not None and second_level is not None and first_level[0] == second_level[0]
                and min(first_level[1], second_level[1]) >= confidence):
            second_metadata["equipment_level"] = second_level[0]
            second_metadata["equipment_level_score"] = min(first_level[1], second_level[1])
            return

        # The second frame wins a tie. Preserve both reads for later review.
        candidates = [reading for reading in (second_level, first_level) if reading is not None]
        if any(score < confidence for _, score in candidates):
            level, score = max(candidates, key=lambda reading: reading[1])
            second_metadata["equipment_level"] = level
            second_metadata["equipment_level_score"] = score
            second_metadata["equipment_level_candidates"] = [first_level, second_level]
            second_metadata["equipment_level_review"] = (
                f"装备等级采用 Top 1：{level:02d}（置信度 {score:.1%}），可能有误，待核实"
            )

    def locate(self,image):
        gray=cv2.cvtColor(np.asarray(image),cv2.COLOR_RGB2GRAY)
        area=gray[470:561,800:1005]
        scores=cv2.matchTemplate(area,self.anchor,cv2.TM_CCOEFF_NORMED)
        _,score,_,point=cv2.minMaxLoc(scores)
        if score<.90: raise ValueError(f'词条标题图像校验失败: {score:.3f}')
        x,y=point[0]+800,point[1]+470
        return x,y,score

    def read(self,image,index,allowed,confidence=.90):
        started=time.perf_counter()
        try:x,y,score=self.locate(image)
        except ValueError:
            try:x,y,score=self.locate_tier9(image)
            except ValueError:return self.read_empty(image,index,confidence)
            tier,tp=self.line(image,(x,y,x+53,y+27))
            slot,sp=self.line(image,(x-122,y+29,x-73,y+53))
            expected=[('头部',),('身躯','身体'),('臂部','手部'),('腿部','脚部')][index]
            if ''.join(c for c in tier.upper() if c.isalnum())!='TIER9' or tp<confidence:
                raise ValueError(f'普通T9标识未确认: {tier}/{tp}')
            if sp<confidence or not any(s in slot for s in expected):
                raise ValueError(f'普通T9部位未确认: {slot}/{sp}')
            return {},{'kind':'ordinary_tier9','tier':tier,'tier_score':tp,
                       'slot':slot,'slot_score':sp,'anchor_score':score,'anchor':[x,y],
                       'rows':[],'seconds':time.perf_counter()-started,'close':[x+178,y+11]}
        dx=x-818
        sx,sy,_=self.locate_slot(image,index)
        slot,slot_score=self.line(image,(sx,sy,sx+49,sy+23))
        expected=[('头部',),('身躯','身体'),('臂部','手部'),('腿部','脚部')][index]
        if slot_score<confidence or not any(s in slot for s in expected):
            raise ValueError(f'部位校验失败: {slot} ({slot_score:.3f})')
        rows=[]
        for offset in (63,89,114):
            cy=y+offset
            text,prob=self.line(image,(795+dx,cy-10,1004+dx,cy+11))
            rows.append([{'text':text,'score':prob,'x':795+dx,'y':cy}])
        try:
            result=self.parser(rows,allowed,confidence)
        except ValueError:
            # Read label and number separately if the long combined line was
            # ambiguous. Values still require an exact workbook tier match.
            original_rows=rows;rows=[]
            for offset,original in zip((63,89,114),original_rows):
                cy=y+offset
                if original[0]['text']=='未获得效果' and original[0]['score']>=confidence:
                    rows.append(original);continue
                empty,ep=self.line(image,(855+dx,cy-10,953+dx,cy+11),4)
                if empty=='未获得效果' and ep>=confidence:
                    rows.append([{'text':empty,'score':ep,'x':855+dx,'y':cy}]);continue
                label,lp=self.line(image,(795+dx,cy-10,908+dx,cy+11),4)
                number,np_=self.line(image,(908+dx,cy-10,1004+dx,cy+11),4)
                rows.append([{'text':label+number,'score':min(lp,np_),'x':795+dx,'y':cy}])
            result=self.parser(rows,allowed,confidence)
        return result,{'kind':'overload','slot':slot,'slot_score':slot_score,'anchor_score':score,
                       'anchor':[x,y],'rows':rows,'seconds':time.perf_counter()-started,
                       'close':[1048+dx,sy-20]}

    def locate_slot(self,image,index):
        gray=cv2.cvtColor(np.asarray(image),cv2.COLOR_RGB2GRAY)
        scores=cv2.matchTemplate(gray[85:210,735:810],self.slot_refs[index],cv2.TM_CCOEFF_NORMED)
        _,score,_,point=cv2.minMaxLoc(scores)
        if score<.90:raise ValueError('部位标识不符或仍在渐入')
        return point[0]+735,point[1]+85,score

    def locate_empty(self,image):
        gray=cv2.cvtColor(np.asarray(image),cv2.COLOR_RGB2GRAY)
        scores=cv2.matchTemplate(gray[70:170,820:1000],self.empty_ref,cv2.TM_CCOEFF_NORMED)
        _,score,_,point=cv2.minMaxLoc(scores)
        if score<.95:raise ValueError('未确认空装备管理窗口')
        return point[0]+820,point[1]+70,score

    def read_empty(self,image,index,confidence=.90):
        x,y,score=self.locate_empty(image);dx=x-883;dy=y-109
        message,mp=self.line(image,(830+dx,204+dy,966+dx,239+dy))
        slot,sp=self.line(image,(736+dx,153+dy,783+dx,179+dy))
        if sp<confidence:
            slot,sp=self.line(image,(742+dx,153+dy,780+dx,179+dy),4)
        expected=[('头部',),('身躯','身体'),('臂部','手部'),('腿部','脚部')][index]
        if message.strip('。 .')!='无穿戴中的道具' or mp<confidence:
            raise ValueError(f'空装备提示未确认: {message}/{mp}')
        gray=cv2.cvtColor(np.asarray(image),cv2.COLOR_RGB2GRAY)
        area=gray[153+dy:179+dy,736+dx:783+dx]
        fits=[max(float(cv2.matchTemplate(area,ref,cv2.TM_CCOEFF_NORMED)[0,0])
                  for ref in refs) for refs in zip(self.empty_slots,self.empty_slots_full)]
        first=[float(cv2.matchTemplate(area[6:20,7:20],ref[6:20,7:20],
               cv2.TM_CCOEFF_NORMED)[0,0]) for ref in self.empty_slots]
        visual=fits[index]>=.97 and int(np.argmax(fits))==index
        if (sp<confidence and not visual) or not any(s in slot for s in expected):
            raise ValueError(f'空装备部位未确认: {slot}/{sp}')
        return {},{'kind':'unequipped','message':message,'message_score':mp,
                   'slot':slot,'slot_score':sp,'anchor_score':score,'rows':[],
                   'slot_template_scores':fits,'slot_method':'ocr' if sp>=confidence else 'template+ocr_text',
                   'slot_first_glyph_scores':first,
                   'close':[1072+dx,118+dy]}

    def locate_tier9(self,image):
        if self.tier9 is None:raise ValueError('没有普通T9定位模板')
        gray=cv2.cvtColor(np.asarray(image),cv2.COLOR_RGB2GRAY)
        area=gray[70:300,835:960]
        scores=cv2.matchTemplate(area,self.tier9,cv2.TM_CCOEFF_NORMED)
        _,score,_,point=cv2.minMaxLoc(scores)
        if score<.94:raise ValueError('未确认普通T9装备弹窗')
        x,y=point[0]+835,point[1]+70
        h,w=self.tier9.shape
        error=float(np.abs(gray[y:y+h,x:x+w].astype(float)-self.tier9).mean())
        # The smaller panel capture resamples slightly differently from the
        # full-window reference (observed steady error 4.8, fading 17 to 31).
        if error>7:raise ValueError('普通T9弹窗仍在渐入')
        return x,y,score
