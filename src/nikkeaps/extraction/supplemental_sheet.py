"""Add a sheet to the exported copy without reserializing the original template."""

from lxml import etree
from openpyxl.utils import get_column_letter

from ..data import SLOTS
from .nikke_extract import FIELDS, NS


REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PACKAGE_REL = 'http://schemas.openxmlformats.org/package/2006/relationships'
CONTENT_TYPES = 'http://schemas.openxmlformats.org/package/2006/content-types'
HEADERS = ('列表顺序', '角色', '技能 1', '技能 2', '爆裂技能',
           '收藏品', '收藏品稀有度', '收藏品阶段', '收藏品状态') + tuple(
    f'{slot} {label}' for slot in SLOTS.values()
    for label in ('强化等级', '状态', *(f'{field} (%)' for field in FIELDS))
)


def supplemental_row(index, name, equipment, metadata, progress):
    skills = progress.get('skills', {})
    collectible = progress.get('collectible', {})
    row = [index, name, skills.get('skill1'), skills.get('skill2'), skills.get('burst'),
           collectible.get('name'), collectible.get('rarity'), collectible.get('level'),
           '未装备' if collectible.get('state') == 'not_equipped' else None]
    for slot in SLOTS:
        info = metadata.get(slot, {})
        lines = equipment.get(slot)
        state = ('待核对' if lines is None else
                 {'unequipped': '未穿戴', 'ordinary_tier9': '普通装备', 'overload': '改造装备'}.get(
                     info.get('kind'), '已识别'))
        row.extend((info.get('equipment_level'), state))
        row.extend(lines.get(field) if lines is not None else None for field in FIELDS)
    return tuple(row)


def append_sheet(source, workbook, relationships, rows):
    def xml(element):
        return etree.tostring(element, encoding='utf-8', xml_declaration=True)

    sheets = workbook.find(f'{{{NS}}}sheets')
    existing_names = {sheet.get('name') for sheet in sheets}
    name = '模板外角色'
    suffix = 2
    while name in existing_names:
        name = f'模板外角色（{suffix}）'
        suffix += 1
    sheet_id = max(int(sheet.get('sheetId')) for sheet in sheets) + 1
    index = sheet_id
    existing_parts = set(source.namelist())
    while f'xl/worksheets/sheet{index}.xml' in existing_parts:
        index += 1
    target = f'worksheets/sheet{index}.xml'
    existing_ids = {rel.get('Id') for rel in relationships}
    rid_index = 1
    while f'rId{rid_index}' in existing_ids:
        rid_index += 1
    rid = f'rId{rid_index}'
    etree.SubElement(sheets, f'{{{NS}}}sheet',
                     {'name': name, 'sheetId': str(sheet_id), f'{{{REL}}}id': rid})
    etree.SubElement(relationships, f'{{{PACKAGE_REL}}}Relationship',
                     {'Id': rid, 'Type': f'{REL}/worksheet', 'Target': target})
    types = etree.fromstring(source.read('[Content_Types].xml'))
    etree.SubElement(types, f'{{{CONTENT_TYPES}}}Override',
                     {'PartName': f'/xl/{target}',
                      'ContentType': 'application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml'})
    root = etree.Element(f'{{{NS}}}worksheet', nsmap={None: NS})
    sheet_data = etree.SubElement(root, f'{{{NS}}}sheetData')
    for i, values in enumerate((HEADERS, *rows), 1):
        row = etree.SubElement(sheet_data, f'{{{NS}}}row', r=str(i))
        for j, value in enumerate(values, 1):
            if value is None:
                continue
            cell = etree.SubElement(row, f'{{{NS}}}c', r=f'{get_column_letter(j)}{i}')
            if isinstance(value, str):
                cell.set('t', 'inlineStr')
                inline = etree.SubElement(cell, f'{{{NS}}}is')
                etree.SubElement(inline, f'{{{NS}}}t').text = value
            else:
                etree.SubElement(cell, f'{{{NS}}}v').text = str(value)

    return name, {
        f'xl/{target}': xml(root),
        'xl/_rels/workbook.xml.rels': xml(relationships),
        '[Content_Types].xml': xml(types),
    }
