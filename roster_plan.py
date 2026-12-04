"""Build bounded, visible roster segments; unknown cards always split a segment."""
from collections import Counter


def segments(plan,selected):
    counts=Counter(item['role'] for item in plan if item['role'])
    groups=[];current=[]
    for item in plan:
        name=item['role']
        if name in selected and counts[name]==1:
            current.append(item)
        else:
            if current:groups.append(current)
            current=[]
    if current:groups.append(current)
    return groups
