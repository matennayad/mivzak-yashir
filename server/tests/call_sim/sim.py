import json,os,re,subprocess,sys,tempfile,random
from pathlib import Path
seed=int(sys.argv[1]); level=sys.argv[2]; rnd=random.Random(seed)
# Simulated call: real server code + the app's compiled decoder and ReceivePolicy, with line faults.
# Usage: sim.py <seed> clean|real|bad   (needs numpy, and cp.txt here: classpath of W, FastText, ReceivePolicy, kotlin-stdlib)
S=str(Path(__file__).resolve().parents[2]); sys.path.insert(0,S)
d=tempfile.mkdtemp(); os.environ.update(MIVZAK_DATA_DIR=d,MIVZAK_NO_BACKGROUND="1",LINE_SECRET="t"); os.environ.pop("YEMOT_TOKEN",None)
import numpy as np
from mivzak import edition,line,wire,db,fasttone
try: db.init()
except AttributeError: pass
ed=edition.assemble("daily",json.loads(Path(S+"/tests/data/sample_edition_raw.json").read_text()),None); edition.save(ed,None,None)
line.add_device("phone1","48151623"); nseg=len(wire.build_segments(ed))
w=subprocess.Popen(["java","-cp",open(os.path.dirname(os.path.abspath(__file__))+"/cp.txt").read().strip(),"W"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
def ask(x): w.stdin.write(x+"\n"); w.stdin.flush(); return w.stdout.readline().strip()
P={"clean":(0,0,0,0),"real":(1/40,1/40,.03,.05),"bad":(1/15,1/15,.10,.15)}[level]  # slips/s, dropouts/s, lost command, lost start
A=np.random.RandomState(seed).normal(0,8,8000*1500).astype(np.int16)
n=0
def server(dg):
    global n
    q={"ApiCallId":"c","ApiPhone":"050"}
    if n: q[f"P{n}"]=dg
    r=line.handle(q); m=re.match(r"read=(.*?)=P(\d+),",r)
    if not m: return None
    n=int(m.group(2)); return [f[2:] for f in m.group(1).split(".") if f.startswith("f-")]
def impaired(name):
    b=line.STORE.path(name).read_bytes(); x=np.frombuffer(b[44:],np.int16).copy()
    if "mvsil" in name: return x
    if rnd.random()<P[3]: x[:8000]=0
    L=len(x)/8000
    for _ in range(np.random.RandomState(rnd.randrange(10**6)).poisson(P[1]*L)):
        a=rnd.randrange(len(x)); x[a:a+rnd.randrange(400,4000)]=0
    for _ in range(np.random.RandomState(rnd.randrange(10**6)).poisson(P[0]*L)):
        a=rnd.randrange(len(x)); k=rnd.randrange(200,2400)
        x=np.concatenate([x[:a],x[a+k:]]) if rnd.random()<.5 else np.concatenate([x[:a],np.zeros(k,np.int16),x[a:]])
    return x[:-8000]
playEnd=0; pend=None   # pend=(time, digits) request reaching the server
def play(t,files):
    global playEnd
    for f in files:
        x=impaired(f); i=int(t*8000); A[i:i+len(x)]=x; t+=len(x)/8000
    playEnd=t
def advance(t):         # run server events up to t
    global pend
    while True:
        if pend and pend[0]<=t: tt,dg=pend; pend=None; play(tt,server(dg))
        elif not pend and playEnd+25<=t: play(playEnd+25+1.5,server("None"))
        else: return
def key(t,cmd):
    global pend,playEnd,cap,asked,prog
    advance(t); dur=len(cmd)*.035+.12; i=int((t+dur+.25)*8000)
    A[i:]=0; A[i:i+8000*0+1]=0; playEnd=min(playEnd,t+dur)
    if rnd.random()>=P[2] or cmd[0]=="9": pend=(t+dur+rnd.uniform(1,9),cmd.rstrip("#"))
    else: stats["lost"]+=1; pend=None; playEnd=t+dur
    cap=asked=prog=t+dur+.3
stats=dict(lost=0,asks=0,all=0,bad=0); log=[]
server(""); t=5.0; play(t,[]); asks=0; got={}; rec=0; hello=None; cur=0; res="timeout"
def cmd(t,c): global_=ask("reset"); key(t,c)
def request(t):
    miss=[i for i in range(nseg) if i not in got]
    if 0 in got: cmd(t,"7%06d1"%ed["no"]+"".join("%03d"%i for i in miss)+"#")
    else: cmd(t,"1#")
cmd(t,"948151623#"); last=0; relog=0
while t<1400:
    t+=3.0
    if t<cap: continue
    advance(t); snap=t; buf=A[int(cap*8000):int(snap*8000)]
    fr=buf[:len(buf)//160*160].reshape(-1,160).astype(float); loud=np.nonzero(np.sqrt((fr**2).mean(1))>393)[0]
    f=d+"/b.raw"; buf.tofile(f); o=ask("dec "+f).split(" "); t+=2.0
    h,tot,comp=int(o[0]),int(o[1]),o[2]=="true"; miss=o[3][1:-1]
    if h>last:
        prog=t
        if last>0: asks=0
    last=h
    if comp:
        raw=bytes.fromhex(o[4].rstrip(".")); last=0
        try: hd=wire.HEADER.unpack_from(raw); hdr,obj=wire.parse_segment(raw[:wire.HEADER.size+hd[7]])
        except Exception as e:
            stats["bad"]+=1; asks+=1; ask("reset"); key(t,"4#"); continue
        if hdr["part"]==3:
            if obj["t"]=="hello": hello=obj; request(t); continue
            if obj["t"]=="done":
                if len(got)==nseg: res="ok"; break
                rec+=1
                if rec>3: res="incomplete"; break
                request(t); continue
            res="ctl "+str(obj); break
        if hdr["index"] not in got: asks=0
        got[hdr["index"]]=raw; cmd(t,"8#"); continue
    if hello is None and h==0:
        if t-asked>20: cmd(t,"948151623#"); relog+=1
        continue
    ms=lambda x:str(int(x*1000)); ll=cap+(loud[-1]+1)*.02 if len(loud) else 0
    r=ask(" ".join(["pol",ms(t),ms(snap),ms(asked),"1" if len(loud)>=15 else "0",ms(ll),ms(prog),str(h),str(tot),str(asks)]))
    if r=="GIVE_UP": res="GIVE_UP seg %d have %d/%d"%(len(got),h,tot); break
    if r!="WAIT": asks+=1; stats["asks"]+=1; stats["all"]+=r=="ASK_ALL"; key(t,"4"+("" if r=="ASK_ALL" else miss)+"#")
print(f"{level} seed {seed}: {res} segs {len(got)}/{nseg} t={t:.0f}s {stats} relog={relog} rec={rec}"); w.kill()
