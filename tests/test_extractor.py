import json
from pathlib import Path
import tempfile
import unittest
import zipfile
from decimal import Decimal
from lxml import etree as ET
from nikkeaps.extraction.nikke_extract import (FIELDS, NS, DEFAULT_BOOK, parse_rows, match_role,
                           template, export_book)


class ParserTests(unittest.TestCase):
    def setUp(self):
        self.allowed={k:{Decimal('11.11'),Decimal('27.76'),Decimal('17.42')} for k in FIELDS}

    def line(self,text,score=.99,x=0):
        return {'text':text,'score':score,'x':x}

    def test_split_label_value_and_empty_slot(self):
        rows=[[self.line('攻击力增加'),self.line('11.11%',x=200)],
              [self.line('优越代码伤害增加27.76%')], [self.line('未获得效果')]]
        self.assertEqual(parse_rows(rows,self.allowed),{'攻击':11.11,'优越':27.76})

    def test_invalid_or_incomplete_never_becomes_zero(self):
        for rows in ([[self.line('未获得效果')]],
                     [[self.line('攻击力增加11.12%')],[self.line('未获得效果')],[self.line('未获得效果')]],
                     [[self.line('攻击力增加11.11%',.5)],[self.line('未获得效果')],[self.line('未获得效果')]]):
            with self.assertRaises(ValueError): parse_rows(rows,self.allowed)

    def test_duplicate_stat_rejected(self):
        with self.assertRaises(ValueError):
            parse_rows([[self.line('攻击力增加11.11%')],[self.line('攻击力增加11.11%')],
                        [self.line('未获得效果')]],self.allowed)

    def test_long_invalid_number_cannot_match_valid_suffix(self):
        for bad in ('111.11%', '0.11.11%', '11.111%'):
            with self.assertRaises(ValueError):
                parse_rows([[self.line('攻击力增加'+bad)],
                            [self.line('未获得效果')],[self.line('未获得效果')]],self.allowed)

    def test_names_and_scrolling_variant(self):
        names=['拉毗小红帽','小红帽','爱丽丝','灰姑娘','灰姑娘波光琉璃']
        self.assertEqual(match_role(['拉毗：小红','小红帽'],names),'拉毗小红帽')
        self.assertIsNone(match_role(['小红帽'],names))
        self.assertIsNone(match_role(['灰姑娘'],names))
        self.assertEqual(match_role(['灰姑娘波光琉璃'],names),'灰姑娘波光琉璃')
        self.assertIsNone(match_role(['爱丽丝','灰姑娘波光琉璃'],names))


@unittest.skipUnless(Path(DEFAULT_BOOK).exists(),'需要用户原始模板做集成验证')
class WorkbookTests(unittest.TestCase):
    def test_original_template_roundtrip(self):
        import openpyxl
        record={'拉毗小红帽':{'head':{'攻击':11.11,'优越':27.76,'暴伤':17.42},
                             'body':{'攻击':14.63,'装弹':85.37,'优越':19.35},
                             'arms':{'攻击':14.63,'装弹':27.84,'优越':26.36},
                             'feet':{'攻击':9.70,'装弹':85.37,'优越':20.75}}}
        source,roles,allowed=template(DEFAULT_BOOK)
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/'test.xlsx'
            self.assertEqual(export_book(DEFAULT_BOOK,out,record),72)
            check=openpyxl.load_workbook(out)
            for sheet,row,col in roles['拉毗小红帽']:
                self.assertAlmostEqual(check[sheet].cell(row+1,col).value,.1111)
                self.assertEqual(check[sheet].cell(row+4,col).value,0)
                self.assertEqual(check[sheet].cell(row,col+4).value,source[sheet].cell(row,col+4).value)
            with zipfile.ZipFile(DEFAULT_BOOK) as a,zipfile.ZipFile(out) as b:
                self.assertEqual(a.namelist(),b.namelist())
                for name in a.namelist():
                    if not (name.startswith('xl/worksheets/sheet') and name.endswith('.xml')) and name!='xl/workbook.xml':
                        self.assertEqual(a.read(name),b.read(name),name)
                for sh in range(1,8):
                    name=f'xl/worksheets/sheet{sh}.xml'
                    ar,br=ET.fromstring(a.read(name)),ET.fromstring(b.read(name))
                    for tag in ['dataValidations','conditionalFormatting','mergeCells','drawing','cols','sheetViews']:
                        x=ar.findall('{'+NS+'}'+tag); y=br.findall('{'+NS+'}'+tag)
                        self.assertEqual([ET.tostring(z) for z in x],[ET.tostring(z) for z in y],name+tag)
            # Existing nonblank source inputs cannot be overwritten silently.
            record['拉毗小红帽']['head']['攻击']=14.63
            with self.assertRaises(ValueError): export_book(out,Path(d)/'conflict.xlsx',record)

    def test_partial_character_not_written(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/'partial.xlsx'
            self.assertEqual(export_book(DEFAULT_BOOK,out,{'爱丽丝':{'head':{}}}),0)
            self.assertFalse(out.exists())


if __name__=='__main__': unittest.main()
