from guard import guard
import time,resource,sys
clock=time.perf_counter
start=clock()
guard()
import numpy as np, onnxruntime as ort, tokenizers as tk, re, json,statistics
from collections import Counter
tok=tk.Tokenizer.from_file('tokenizer.json')
cfg=ort.SessionOptions()
cfg.intra_op_num_threads=2
cfg.inter_op_num_threads=1
sess=ort.InferenceSession('onnx/model_q4.onnx',cfg,providers=['CPUExecutionProvider'])
rss=lambda:round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,1)
print('load_s',round(clock()-start,3),'peak_MiB',rss(),[x.name for x in sess.get_inputs()])
def run(ids):
    a=np.array([ids],np.int64)
    return sess.run(None,{'input_ids':a,'attention_mask':np.ones_like(a)})[0][0]
if len(sys.argv)>1:
    n=int(sys.argv[1])
    base=tok.encode('我叫林星禾，今天晚上一起吃饭吗？\n').ids
    ids=(base*n)[:n]
    if len(sys.argv)>2:
        t=clock(); count=0
        for i in range(0,n,384):
            out=run(ids[i:i+512]); assert np.isfinite(out).all()
            count+=1
            if i+512>=n: break
        print(count,"windows",clock()-t,"s peak_MiB",rss());quit()
    for _ in range(3):
        t=clock()
        out=run(ids)
        assert out.shape==(n,33) and np.isfinite(out).all()
        print(n,'s',round(clock()-t,4),'peak_MiB',rss())
    quit()
def decode(logits,bias):
    # O, B I E S for each type
    edges=np.full((33,33),-np.inf)
    ready=[0]+[i for i in range(1,33) if i%4 in (3,0)]
    begin=[0]+[i for i in range(1,33) if i%4 in (1,0)]
    edges[np.ix_(ready,begin)]=0
    for b in range(1,33,4): edges[b:b+2,b+1:b+3]=0
    score=edges[0]+logits[0]
    score[0]-=bias
    back=[]
    for row in logits[1:]:
        paths=score[:,None]+edges
        back.append(paths.argmax(0))
        score=paths.max(0)+row
        score[0]-=bias
    path=[(score+edges[:,0]).argmax()]
    for choices in reversed(back): path.append(choices[path[-1]])
    return path[::-1]
def detect(e):
    labels=decode(run(e.ids),bias)
    spans=[]
    for k,(a,b) in zip(labels,e.offsets):
        if k==0:continue
        typ='账址日邮人电链密'[(k-1)//4]
        if k%4 in (2,3): a=spans.pop()[0]
        spans.append((a,b,typ))
    return set(spans)
rules={'电':r'(?<!\d)(?:\+86 ?)?1[3-9]\d[ -]?\d{4}[ -]?\d{4}(?!\d)','证':r'(?<!\d)\d{17}[0-9Xx](?!\d)','词':'雾蓝风筝'}
cases=[]
for line in open(sys.path[0]+'/'+__import__('os').getenv('DATA','samples.txt')):
    x='';gold=set();i=0
    for m in re.finditer(r'\[(.)\|([^\]]+)\]',line):
        x+=line[i:m.start()]
        gold.add((len(x),len(x)+len(m[2]),m[1]))
        x+=m[2];i=m.end()
    x+=line[i:].rstrip()
    cases.append((x,gold))
def test():
    return [detect(tok.encode(x)) for x,g in cases]
for bias in (0,2,5):
    print("bias",bias)
    t=clock();pred=test();print('first32',clock()-t)
    for i in range(3):
        t=clock();assert test()==pred;print('warm32',round(clock()-t,4),'peak_MiB',rss())
    for hybrid in [False,True]:
        stats=Counter();hits=Counter();total=Counter()
        for j,((x,g),p) in enumerate(zip(cases,pred)):
            if hybrid:
                for typ,r in rules.items():
                    for m in re.finditer(r,x):
                        p={v for v in p if not(m.start()<=v[0] and v[1]<=m.end())}
                        p.add((*m.span(),typ))
            stats.update(gold=len(g),pred=len(p),exact=len(g&p),negative=int(not g and bool(p)))
            chars={i for a,b,_ in p for i in range(a,b)}
            for a,b,k in g:
                total[k]+=1
                if set(range(a,b))<=chars:hits[k]+=1
            print(j+1,sorted(g),sorted(p))
        print('hybrid',hybrid,stats,'full',sum(hits.values()),hits,total)
