"""Compare a reply dict with the dump.cs class tree: lists missing fields, nulls, wrong types. check(reply, 'Gallop.SingleModeStartCommon')"""
import json
C = json.load(open(__import__('pathlib').Path(__file__).resolve().parent.parent / 'decoded' / 'classes.json'))
PRIM = {'System.Int32': int, 'System.Int64': int, 'System.Int16': int, 'System.Byte': int, 'System.UInt32': int, 'System.UInt64': int,
        'System.Single': (int, float), 'System.Double': (int, float), 'System.Boolean': (bool, int), 'System.String': str}
def check(val, t, path='', out=None):
    out = [] if out is None else out
    arr = t.endswith('[]'); t0 = t[:-2] if arr else t
    if t0.startswith('System.Collections.Generic.List`1<'): arr, t0 = True, t0[34:-1]
    if arr:
        if not isinstance(val, list): out.append(f'{path}: want array got {type(val).__name__}'); return out
        for i, v in enumerate(val[:2]): check(v, t0, f'{path}[{i}]', out)
        return out
    if t0 in PRIM:
        if val is None or not isinstance(val, PRIM[t0]) : out.append(f'{path}: want {t0} got {val!r}'[:120])
        return out
    k = t0.replace('Gallop.', '')
    c = C.get(k)
    if c is None: return out
    if not isinstance(val, dict): out.append(f'{path}: want object {k} got {type(val).__name__}'); return out
    for n, ft in c['fields']:
        if n not in val: out.append(f'{path}.{n}: MISSING ({ft})')
        else: check(val[n], ft, f'{path}.{n}', out)
    return out
