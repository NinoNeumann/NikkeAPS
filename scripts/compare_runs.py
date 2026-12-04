"""Compare saved runs without interacting with the game."""
import argparse
import json
import statistics
from pathlib import Path


def summary(folder):
    result=json.loads((folder/'完成情况.json').read_text(encoding='utf-8'))
    times=result['timing']
    return {'run':str(folder.resolve()),'capture':result.get('弹窗截图模式'),
            'characters':len(result['已采集']),'errors':result['待核对'],
            'uncollected':result['未采集'],
            'total_s':result.get('整批总耗时秒'),
            'setup_s':result.get('启动和大厅导航秒'),
            'sum_cycles_s':sum(t['cycle_total_s'] for t in times)
                           if times and all('cycle_total_s' in t for t in times) else None,
            'navigation_modes':{t['role']:t.get('navigation_mode','list_entry') for t in times},
            'median_character_s':statistics.median(t['entry_to_all_four_confirmed_s'] for t in times),
            'per_character':{t['role']:t['entry_to_all_four_confirmed_s'] for t in times}}


def main():
    p=argparse.ArgumentParser(description='比较两次采集的耗时和识别结果')
    p.add_argument('baseline',type=Path); p.add_argument('candidate',type=Path)
    p.add_argument('--out',type=Path)
    p.add_argument('--allow-same-skips',action='store_true',help='允许两次相同的角色级跳过，仍拒绝全局错误')
    args=p.parse_args()
    a,b=summary(args.baseline),summary(args.candidate)
    av=json.loads((args.baseline/'records.json').read_text(encoding='utf-8'))
    bv=json.loads((args.candidate/'records.json').read_text(encoding='utf-8'))
    if set(av)!=set(bv): raise ValueError('两次已采集角色集合不相同，不能作为同角色比较')
    report={'baseline':a,'candidate':b,'records_identical':av==bv,
            'median_character_reduction_percent':100*(1-b['median_character_s']/a['median_character_s']),
            'cycle_sum_reduction_percent':100*(1-b['sum_cycles_s']/a['sum_cycles_s'])
                         if a['sum_cycles_s'] and b['sum_cycles_s'] is not None else None,
            'whole_batch_reduction_percent':100*(1-b['total_s']/a['total_s'])
                         if a['total_s'] and b['total_s'] is not None else None,
            'same_navigation_modes':a['navigation_modes']==b['navigation_modes'],
            'all_under_2s':all(v<2 for v in b['per_character'].values()),
            'scope':'仅证明这些角色本轮耗时及两次结果一致，不能推出全账号准确率'}
    text=json.dumps(report,ensure_ascii=False,indent=2)
    if args.out: args.out.write_text(text,encoding='utf-8')
    print(text)
    same_skips=set(a['uncollected'])==set(b['uncollected']) and all(
        e.get('role') in a['uncollected'] for e in a['errors']+b['errors'])
    if av!=bv or ((a['errors'] or b['errors']) and not(args.allow_same_skips and same_skips)):
        raise SystemExit(1)


if __name__=='__main__':main()
