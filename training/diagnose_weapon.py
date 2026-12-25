"""Finds out why the weapon model does not improve (run in Colab after train_weapon.py built its data).
python diagnose_weapon.py a: score per data source, and whether gun and knife are swapped in one of them.
python diagnose_weapon.py b: short side by side runs with other picture changes and learning rates."""
import glob,os,json,random,collections,sys,torch
from ultralytics import YOLO
R='/content/data_weapon/yolo'; R1='/content/runs/weapon_r1.pt'; L='/content/last_bad.pt'; N=['gun','knife','object']
def yaml(n,tr,va):
    open(f'/content/d_{n}_t.txt','w').write('\n'.join(tr)); open(f'/content/d_{n}_v.txt','w').write('\n'.join(va)); p=f'/content/d_{n}.yaml'
    json.dump({'path':R,'train':f'/content/d_{n}_t.txt','val':f'/content/d_{n}_v.txt','names':dict(enumerate(N))},open(p,'w')); return p
src=lambda p: os.path.basename(p).split('_')[0]
va=sorted(glob.glob(R+'/val/images/*')); tr=sorted(glob.glob(R+'/train/images/*')); random.Random(0).shuffle(tr)
def sc(m): b=m.box; return 'mAP50 %.3f '%b.map50+' '.join('%s %.2f'%(N[int(c)],b.ap50[i]) for i,c in enumerate(b.ap_class_index))
def out(*a): print('##',*a,flush=True)
out('train',len(tr),dict(collections.Counter(map(src,tr))),'val',dict(collections.Counter(map(src,va))))
if sys.argv[1]=='a':
    for w in (R1,L):
        m=YOLO(w); out(w,'all',sc(m.val(data=yaml('all',tr[:9],va),imgsz=640,plots=False,verbose=False,workers=2)))
        for s in sorted(set(map(src,va))):
            v=[p for p in va if src(p)==s]
            try: out(' ',s,len(v),sc(m.val(data=yaml(s,tr[:9],v),imgsz=640,plots=False,verbose=False,workers=2)))
            except Exception as e: out(s,e)
    # are gun and knife swapped in a source? what a COCO model calls a knife (class 43) against the label
    m=YOLO('yolo26s.pt')
    for s in sorted(set(map(src,tr))):
        ps=[p for p in tr if src(p)==s][:500]; c=collections.Counter()
        for p,r in zip(ps,m.predict(ps,imgsz=640,conf=.3,classes=[43],stream=True,verbose=False)):
            g=[list(map(float,x.split())) for x in open(p.replace('/images/','/labels/')[:-4]+'.txt')]
            for b in r.boxes.xywhn.tolist():
                h=[x for x in g if abs(x[1]-b[0])<.5*max(x[3],b[2]) and abs(x[2]-b[1])<.5*max(x[4],b[3])]
                c[N[int(h[0][0])] if h else 'none']+=1
        out('COCO knife in',s,'is labelled',dict(c))
else:
    old=dict(hsv_h=.5,hsv_s=.8,hsv_v=.5,degrees=30,scale=.7,translate=.15,perspective=.0003,mixup=.1); std={}
    for n,aug,lr,fl in (('now 5e-4',old,5e-4,{}),('standard pictures 5e-4',std,5e-4,{}),('now 1e-4',old,1e-4,{}),('standard pictures 1e-4',std,1e-4,{})):
        try:
            m=YOLO(R1); m.train(data=yaml('ab',tr[:6000],va),epochs=1,imgsz=640,batch=32,optimizer='AdamW',lr0=lr,lrf=1.0,warmup_epochs=.1,warmup_bias_lr=0,close_mosaic=0,plots=False,seed=0,workers=2,project='/content/ab',name='x',exist_ok=True,**aug,**fl)
            out(n,sc(YOLO('/content/ab/x/weights/last.pt').val(data=yaml('all',tr[:9],va),imgsz=640,plots=False,verbose=False,workers=2)))
        except Exception as e: out(n,'ERR',repr(e)[:200])
out('END',sys.argv[1])
