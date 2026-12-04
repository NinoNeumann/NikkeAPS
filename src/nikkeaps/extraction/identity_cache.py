"""Fail-closed visual identity cache learned from confirmed individual searches."""
import hashlib
import json
import re
from pathlib import Path
import cv2
import numpy as np
from PIL import Image
from .nikke_extract import norm,atomic_json
POWER_BOX=(1628,269,1747,301)


class IdentityMismatch(RuntimeError):
    """Raised before opening equipment when a cached identity cannot be proved."""


class IdentityCache:
    def __init__(self,path,reader):
        self.path=Path(path); self.path.mkdir(parents=True,exist_ok=True)
        self.reader=reader; index=self.path/'index.json'
        self.entries=json.loads(index.read_text(encoding='utf-8')) if index.exists() else {}

    @staticmethod
    def portrait(image,col,row):
        dx=round(col*104.7); dy=row*180
        return np.asarray(image.crop((83+dx,332+dy,148+dx,411+dy)))

    def learn(self,name,folder,query):
        folder=Path(folder)
        proof=json.loads((folder/'搜索.json').read_text(encoding='utf-8'))
        matches=proof.get('matches',proof.get('cards',[]))
        if norm(proof['query'])!=norm(query) or len(matches)!=1: return False
        col,row=matches[0]
        card=Image.open(folder/'搜索.png').convert('RGB')
        detail=Image.open(folder/'角色.png').convert('RGB')
        power,score=self.reader.line(detail,POWER_BOX)
        other,other_score=self.reader.line(detail,(1628,270,1747,304))
        if power!=other or other_score<.90:return False
        if score<.90 or not re.fullmatch(r'\d{4,9}',power): return False
        filename=hashlib.sha256(name.encode()).hexdigest()[:20]+'.png'
        Image.fromarray(self.portrait(card,col,row)).save(self.path/filename)
        self.entries[name]={'portrait':filename,'power':power,'source':str(folder.resolve()),
                            'query':query,'power_score':score}
        atomic_json(self.path/'index.json',self.entries)
        return True

    def identify(self,image,col,row,min_score=.94,min_margin=.15):
        dx=round(col*104.7);dy=row*180
        roi=np.asarray(image.crop((80+dx,329+dy,151+dx,414+dy)))
        ranked=[]
        for name,entry in self.entries.items():
            path=self.path/entry['portrait']
            if not path.exists():continue
            ref=cv2.imdecode(np.fromfile(path,np.uint8),cv2.IMREAD_COLOR)
            scores=cv2.matchTemplate(cv2.cvtColor(roi,cv2.COLOR_RGB2BGR),ref,
                                    cv2.TM_CCOEFF_NORMED)
            score=float(scores.max())
            ranked.append((score,name))
        ranked.sort(reverse=True)
        if not ranked:return None,[]
        margin=ranked[0][0]-(ranked[1][0] if len(ranked)>1 else 0)
        # Correlation is not an OCR probability. Demand both a strong portrait
        # match and separation from every cached alternative. The live detail
        # page must independently match the cached battle power before reading.
        if ranked[0][0]<min_score or margin<min_margin:return None,ranked[:2]
        return ranked[0][1],ranked[:2]
