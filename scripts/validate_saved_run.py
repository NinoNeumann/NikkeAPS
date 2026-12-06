"""Re-read saved screenshots without controlling the game."""
import argparse
import json
from pathlib import Path
from PIL import Image
from rapidocr import RapidOCR
from nikkeaps.data import EQUIPMENT_PANEL_BOX, read_object
from nikkeaps.extraction.nikke_extract import atomic_json,template,parse_rows,DEFAULT_BOOK,SLOTS
from nikkeaps.extraction.ocr_fast import FastEquipmentOCR


def main():
    p=argparse.ArgumentParser(description='离线重读一次采集保存的装备截图')
    p.add_argument('run',type=Path)
    p.add_argument('--workbook',default=DEFAULT_BOOK)
    p.add_argument('--save-equipment-levels', action='store_true', help='保存从历史弹窗截图重新识别的装备等级')
    args=p.parse_args()
    records=json.loads((args.run/'records.json').read_text(encoding='utf-8'))
    _,_,allowed=template(args.workbook)
    engine=RapidOCR(params={'EngineConfig.onnxruntime.intra_op_num_threads':4,
                            'EngineConfig.onnxruntime.inter_op_num_threads':1})
    reader=FastEquipmentOCR(engine,parse_rows)
    count=0; errors=[]; levels=[]
    for folder in args.run.iterdir():
        if not folder.is_dir() or '-' not in folder.name: continue
        name=folder.name.split('-',1)[1]
        if name not in records: continue
        for index,slot in enumerate(SLOTS):
            path=folder/(slot+'.png')
            if not path.exists(): errors.append(f'缺少截图: {path}'); continue
            image=Image.new('RGB',(1793,800),(0,0,0))
            with Image.open(path) as panel:
                image.paste(panel, EQUIPMENT_PANEL_BOX[:2])
            try:
                value,metadata=reader.read(image,index,allowed,.90)
                if value!=records[name][slot]: errors.append(f'结果不符: {name}/{slot}')
                else:
                    count+=1
                    if args.save_equipment_levels:
                        reader.confirm_equipment_level(image,image,metadata,metadata)
                        if 'equipment_level' in metadata and 'equipment_level_review' not in metadata:
                            destination=folder/f'{slot}.json'
                            previous=read_object(destination)
                            if type(previous.get('equipment_level')) is not int:
                                previous=previous or metadata.copy()
                                previous['equipment_level']=metadata['equipment_level']
                                previous['equipment_level_score']=metadata['equipment_level_score']
                                levels.append((destination,previous))
            except Exception as e: errors.append(f'{name}/{slot}: {e}')
    if count!=len(records)*4: errors.append('截图覆盖不完整')
    if not errors:
        for destination, metadata in levels:
            atomic_json(destination,metadata)
    print(json.dumps({'verified_equipment_images':count,'characters':len(records),
                      'saved_equipment_levels':len(levels) if not errors else 0,
                      'errors':errors},ensure_ascii=False,indent=2))
    if errors: raise SystemExit(1)


if __name__=='__main__':main()
