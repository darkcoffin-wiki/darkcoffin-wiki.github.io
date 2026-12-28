import gzip,json,os,sys,re,io
sys.stdout=io.TextIOWrapper(sys.stdout.buffer,encoding='utf-8')
root=r'E:\DSHwork\heijiu\wiki\docs\assets\ft'
docs=[]
for s in ['huaxu_entry.json.gz','lore_entry.json.gz','report_entry.json.gz','trpg_season.json.gz','trpg_session.json.gz','trpg_raw.json.gz']:
    docs+=json.load(gzip.open(os.path.join(root,s),'rt',encoding='utf-8'))
alltext='\n'.join(d['text'] for d in docs)
def rare_in_mid(d, fracs=(0.4,0.55,0.7)):
    t=d['text']
    if len(t)<3000: return
    for f in fracs:
        p=int(len(t)*f)
        seg=t[p:p+800]
        cands=re.findall(r'[\u4e00-\u9fa5]{2,4}',seg)
        for c in cands:
            if len(c)==4 and 3<=alltext.count(c)<=12:
                # not a common word likely
                print(d['site'],'|',d['kind'],'|',d['title'],'| len',len(t),'| frac',f,'| term',c,'| ctx',t[max(0,p-20):p+80].replace('\n',' / ')[:110])
                return
for site in ('huaxu','report','trpg'):
    if site=='trpg':
        ds=[d for d in docs if d['site']=='trpg' and d['kind'] in ('季志','场次','跑团记录')]
    else:
        ds=[d for d in docs if d['site']==site]
    ds.sort(key=lambda d:-len(d['text']))
    for d in ds[:8]:
        rare_in_mid(d)
