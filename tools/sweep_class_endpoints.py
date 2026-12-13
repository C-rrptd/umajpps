import json,re,sys,tempfile,pathlib,collections
from fastapi.testclient import TestClient
from server.config import Settings
from server.main import create_app
cls=json.load(open('data/response_schema.json'))
jp=sorted(json.load(open('data/jp/response_schema.json'))['endpoints'])
cats={e.split('/')[0] for e in jp}|{e.split('/')[0] for e in ()}
def words(n): return re.findall(r'[A-Z][a-z0-9]*|[0-9]+',n)
def to_ep(name):
    w=[x.lower() for x in words(name)]
    for i in range(len(w)-1,0,-1):   # longest known category prefix
        if "_".join(w[:i]) in cats: return "_".join(w[:i])+"/"+"_".join(w[i:])
    return w[0]+"/"+"_".join(w[1:]) if len(w)>1 else w[0]+"/index"
def pas(e): return "".join(x[:1].upper()+x[1:] for x in re.split(r"[/_]",e) if x)
resp=[k[7:-8] for k in cls if re.fullmatch(r'Gallop\.\w+Response',k)]
have={pas(e) for e in jp}
extra=sorted(set(resp)-have)
t=pathlib.Path(tempfile.mkdtemp())
cfg=Settings(db_path=t/"t.db",backup_dir=t/"b",asset_override_dir=t/"o",asset_backup_dir=t/"ab",master_mdb_path=t/"n.mdb",meta_sqlite_path=t/"n.sqlite")
(t/"response_schema.json").write_bytes(pathlib.Path("data/response_schema.json").read_bytes())
bad=[];ok=0
with TestClient(create_app(cfg),raise_server_exceptions=False) as c:
    vid=c.post("/umamusume/tool/signup",json={"device_id":"x"}).json()["data_headers"]["viewer_id"]
    c.post("/umamusume/single_mode_festa/start",json={"viewer_id":vid,"single_mode_start_request_common":{"start_chara":{"card_id":100603,"scenario_id":15}}})
    for n in extra:
        ep=to_ep(n)
        r=c.post("/umamusume/"+ep,json={"viewer_id":vid,"sid":"s"})
        j=r.json() if r.headers.get("content-type","").startswith("application/json") else {}
        if r.status_code!=200 or j.get("response_code")!=1 or not isinstance(j.get("data"),dict):
            bad.append((ep,r.status_code,r.text[:100]))
        else: ok+=1
print(len(extra),"ok",ok,"bad",len(bad))
for b in bad[:60]: print(b)

# shape check: reply keys must cover the class's CommonResponse keys
from server import schema
miss=[];empty=0
with TestClient(create_app(cfg),raise_server_exceptions=False) as c:
    vid=c.post("/umamusume/tool/signup",json={"device_id":"x"}).json()["data_headers"]["viewer_id"]
    for n in extra:
        ep=to_ep(n)
        want=schema.response_for(ep,t/"response_schema.json") or {}
        got=c.post("/umamusume/"+ep,json={"viewer_id":vid,"sid":"s"}).json()["data"]
        if not want: empty+=1
        m=[k for k in want if k not in got]
        if m: miss.append((ep,m[:4]))
print("no class fields:",empty,"missing keys:",len(miss)); print(miss[:25])
