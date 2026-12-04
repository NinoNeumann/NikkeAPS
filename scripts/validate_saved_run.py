"""Re-read saved screenshots without controlling the game."""
import argparse
import json
from pathlib import Path
from PIL import Image
from rapidocr import RapidOCR
from nikkeaps.extraction.nikke_extract import template,parse_rows,DEFAULT_BOOK,SLOTS
from nikkeaps.extraction.ocr_fast import FastEquipmentOCR


def main():
    p=argparse.ArgumentParser(description='离线重读一次采集保存的装备截图')
    p.add_argument('run',type=Path)
    p.add_argument('--workbook',default=DEFAULT_BOOK)
    args=p.parse_args()
    records=json.loads((args.run/'records.json').read_text(encoding='utf-8'))
    _,_,allowed=template(args.workbook)
    engine=RapidOCR(params={'EngineConfig.onnxruntime.intra_op_num_threads':4,
                            'EngineConfig.onnxruntime.inter_op_num_threads':1})
    reader=FastEquipmentOCR(engine,parse_rows)
    count=0; errors=[]
    for folder in args.run.iterdir():
        if not folder.is_dir() or '-' not in folder.name: continue
        name=folder.name.split('-',1)[1]
        if name not in records: continue
        for index,slot in enumerate(SLOTS):
            path=folder/(slot+'.png')
            if not path.exists(): errors.append(f'缺少截图: {path}'); continue
            image=Image.new('RGB',(1793,800),(0,0,0))
            image.paste(Image.open(path),(704,48))
            try:
                value,_=reader.read(image,index,allowed,.90)
                if value!=records[name][slot]: errors.append(f'结果不符: {name}/{slot}')
                else: count+=1
            except Exception as e: errors.append(f'{name}/{slot}: {e}')
    if count!=len(records)*4: errors.append('截图覆盖不完整')
    print(json.dumps({'verified_equipment_images':count,'characters':len(records),
                      'errors':errors},ensure_ascii=False,indent=2))
    if errors: raise SystemExit(1)


if __name__=='__main__':main()
