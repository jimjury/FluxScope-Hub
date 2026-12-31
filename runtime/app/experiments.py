"""Versioned experiment metadata, independent display and inference domains."""
import json,math,re
from pathlib import Path

FORMAT='fluxscope.experiment.v1'


def finite(value):
    return isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value)


def validate(value):
    if not isinstance(value,dict) or value.get('format')!=FORMAT:
        raise ValueError('Unsupported experiment packet')
    profile=value.get('task_profile',{});features=value.get('features');groups=value.get('display_groups');rows=value.get('data')
    if profile.get('id')!='soh' or profile.get('group_column')!='segment' or profile.get('key_column')!='Cycle' or profile.get('display_column')!='display_index':
        raise ValueError('Unsupported experiment sample-key declaration')
    if not isinstance(features,list) or not features or len(features)>128 or any(not isinstance(x,str) or not x.strip() for x in features) or len(set(features))!=len(features):
        raise ValueError('Invalid experiment features')
    if not isinstance(groups,list) or not 1<=len(groups)<=200 or not isinstance(rows,list) or not 1<=len(rows)<=250000:
        raise ValueError('Invalid experiment size')
    by={};count=0
    for group in groups:
        ident=group.get('id');full=group.get('rows')
        if not isinstance(ident,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',ident) or ident in by or not isinstance(full,list) or not full:
            raise ValueError('Duplicate or missing experiment group')
        keys=set()
        for row in full:
            key=row.get('key');vector=row.get('features');truth=row.get('truth')
            if not finite(key) or key in keys or not isinstance(vector,list) or len(vector)!=len(features) or not all(finite(x) for x in vector) or truth is not None and not finite(truth):
                raise ValueError('Invalid complete display sample')
            keys.add(key)
        count+=len(full)
        if count>1000000:raise ValueError('Complete display exceeds one million rows')
        by[ident]=group
    seen=set()
    for row in rows:
        ident=row.get('segment');index=row.get('display_index');key=row.get('Cycle');group=by.get(ident)
        if group is None or type(index) is not int or not 0<=index<len(group['rows']) or not finite(key) or group['rows'][index]['key']!=key or (ident,key) in seen:
            raise ValueError('Inference sample does not map uniquely to the complete display')
        if not all(finite(row.get(f)) for f in features) or row.get('SOH') is not None and not finite(row.get('SOH')):
            raise ValueError('Invalid original inference sample')
        if [row[f] for f in features] != group['rows'][index]['features']:
            raise ValueError('Inference features differ from the original display sample')
        seen.add((ident,key))
    return value


def read(path):
    path=Path(path)
    if path.suffix.lower()!='.json' or path.stat().st_size>32*1024**2:
        raise ValueError('Experiment packet must be a JSON file of at most 32MiB')
    return validate(json.loads(path.read_text(encoding='utf-8-sig')))


def select(context,selection):
    known={group['id'] for group in context['display_groups']}
    if not isinstance(selection,list) or not selection or len(selection)>len(known) or any(not isinstance(x,str) or x not in known for x in selection) or len(set(selection))!=len(selection):
        raise ValueError('Explicitly select valid, distinct experiment groups')
    wanted=set(selection)
    indexes=[i for i,row in enumerate(context['data']) if row['segment'] in wanted]
    if not indexes or {context['data'][i]['segment'] for i in indexes}!=wanted:
        raise ValueError('Selected group has no original inference samples')
    return indexes,[{'group':context['data'][i]['segment'],'sample_key':context['data'][i]['Cycle'],'display_row':context['data'][i]['display_index']} for i in indexes]
