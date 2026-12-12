"""dump.cs -> decoded/: classes.json (every class, base, fields), enums.json, endpoints.json (request fields + resolved reply tree).
Run: python tools/decode_dump.py <dump.cs> <out_dir>"""
import re, json, sys
from pathlib import Path

HEAD = re.compile(r'^(?:namespace ([\w.`]+) )?(class|struct|enum|interface) ([\w`.<>,+]+)(?: : ([^{\n]*?))? \{$')
FIELD = re.compile(r'^\s+(?:public|private|protected|internal)(?: static| const| readonly)* ([^(;=]+?) (\w+)(?: = [^;]*)?; // (0x[0-9A-Fa-f]+)')
ENUMV = re.compile(r'^\s+public static \S+ (\w+); // (0x[0-9A-Fa-f]+)')

def parse(path):
    classes, enums = [], {}
    cur = None; pending = []
    for line in open(path, encoding='utf-8', errors='replace'):
        line = line.rstrip('\r\n')
        m = HEAD.match(line)
        if m:
            ns, kind, name, base = m.groups()
            cur = {'ns': ns, 'kind': kind, 'name': name, 'base': (base or '').strip(), 'fields': []}
            if ns is None: pending.append(cur)   # nested: owner is the next namespaced class
            else:
                for p in pending: p['ns'] = ns; p['owner'] = name
                pending = []
            classes.append(cur); continue
        if cur is None: continue
        if line == '}': cur = None; continue
        if cur['kind'] == 'enum':
            e = ENUMV.match(line)
            if e: enums.setdefault(key(cur) if cur.get('owner') else cur['name'], {})[e.group(1)] = e.group(2)  # runtime dump: value = static slot offset, names/order are reliable
            continue
        f = FIELD.match(line)
        if f and ' static ' not in line and ' const ' not in line:
            cur['fields'].append({'type': f.group(1).strip(), 'name': f.group(2), 'off': f.group(3)})
    return classes, enums

def key(c):
    return f"{c['owner']}.{c['name']}" if c.get('owner') else c['name']

def main(src, out):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    classes, enums = parse(src)
    by = {}
    for c in classes:
        if c['kind'] != 'enum': by[key(c)] = c
    (out / 'enums.json').write_text(json.dumps(enums, ensure_ascii=False, indent=1))
    slim = {k: {'base': v['base'], 'fields': [(f['name'], f['type']) for f in v['fields']]} for k, v in by.items() if v['fields']}
    (out / 'classes.json').write_text(json.dumps(slim, ensure_ascii=False))
    def short(t): return t.split('.')[-1] if 'Gallop.' in t and '.CommonResponse' not in t else t.replace('Gallop.', '')
    def tree(t, depth=0, seen=()):
        arr = t.endswith('[]'); t0 = t[:-2] if arr else t
        gen = re.match(r'System\.Collections\.Generic\.List`1<(.+)>$', t0)
        if gen: arr, t0 = True, gen.group(1)
        k = t0.replace('Gallop.', '')
        c = by.get(k)
        if not c or not c['fields'] or depth > 6 or k in seen:
            return t0 + ('[]' if arr else '')
        node = {f['name']: tree(f['type'], depth + 1, seen + (k,)) for f in c['fields']}
        return [node] if arr else node
    eps = {}
    for k, c in by.items():
        m = re.fullmatch(r'(\w+)Request', k)
        if not m or 'RequestBase' not in c['base']: continue
        resp = by.get(m.group(1) + 'Response')
        eps[m.group(1)] = {'request': {f['name']: f['type'] for f in c['fields']},
                           'response': tree(resp['fields'][0]['type']) if resp and resp['fields'] else None}
    (out / 'endpoints.json').write_text(json.dumps(eps, ensure_ascii=False, indent=1))
    # runtime files: endpoint (lowercase, no underscores) -> reply data type, and only the classes those replies reach
    rtypes = {}
    for k, c in by.items():
        m = re.fullmatch(r'(\w+)Response', k)
        if m and 'ResponseCommon' in c['base'] and c['fields']:
            rtypes[m.group(1).lower()] = c['fields'][0]['type'].replace('Gallop.', '')
    need, todo = {}, list(rtypes.values())
    while todo:
        t = todo.pop(); t = t[:-2] if t.endswith('[]') else t
        g = re.match(r'System\.Collections\.Generic\.List`1<(.+)>$', t)
        t = (g.group(1) if g else t).replace('Gallop.', '')
        if t in need or t not in slim: continue
        need[t] = slim[t]['fields']; todo += [ft for _, ft in slim[t]['fields']]
    (out / 'response_types.json').write_text(json.dumps(rtypes, ensure_ascii=False, indent=0))
    (out / 'reply_classes.json').write_text(json.dumps(need, ensure_ascii=False))
    print(len(by), 'classes', len(enums), 'enums', len(eps), 'endpoints')

if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
