"""Draw docs/not-today.svg: one rescue, as recorded by the bench.    python3 picture.py"""
import os

import demo
import lib

AT = 603000         # the moment of the failure: the chip is fetching the second reading from the device
image = lib.chips.image("combined", canary=demo.CANARY, beat=4, reset=0x6B80)
lib.run(lib.build(), image, demo.DRIVER + demo.POLL * 2, [(AT, 1)], trace=1, type=3, seed=7, resetreg=0x6B, resetval=0x80, dip=2000, limit=40000000, endpause=2000000)
ch=[(int(a),int(b,16)) for a,b in (l.split() for l in open('/tmp/nt.child'))]
K=ch[0][0]
p=[(int(l.split()[0]),int(l.split()[1],16)) for l in open('/tmp/nt.trace') if len(l.split())==2]
ev=[(t-K,b) for t,b in p if K-60000<t<K]+[(t-K,b) for t,b in ch]
first=lambda f:next(t for t,b in ev if f(t,b))
off=first(lambda t,b:t>0 and not b&16); on=first(lambda t,b:t>off and b&16)
dev=[t for (t,b),(u,c) in zip(ev[1:],ev) if (b^c)&12 and t>0]
alive=next(t for t in dev if t>on+5000)
hostsame=[t for (t,b),(u,c) in zip(ev[1:],ev) if (b^c)&2]
resume=next(t for t in hostsame if t>alive)
W,L,R=1200,170,1170
INK,SUB,GRID="#191919","#666666","#e4e4e4"
wires=[("SDA",1,"#257de0"),("SCL",2,"#257de0"),("SDA",4,"#f47230"),("SCL",8,"#f47230"),("power",16,"#008a17")]
o=[]
def txt(x,y,s,size=15,fill=INK,anchor="start",weight=400): o.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" text-anchor="{anchor}" font-weight="{weight}">{s}</text>')
def panel(y,t0,t1,title,ticks,unit,bands,h=26,gap=17):
    X=lambda t:L+(t-t0)/(t1-t0)*(R-L)
    txt(24,y,title,17,INK,weight=600); y+=18
    top=y+(44 if bands else 22); rows=[]; yy=top+8
    for i,_ in enumerate(wires): rows.append(yy); yy+=h+gap+(12 if i in(1,3) else 0)
    bot=yy-gap+6
    for i,(a,b,s) in enumerate(bands):
        o.append(f'<rect x="{X(a):.1f}" y="{y}" width="{X(b)-X(a):.1f}" height="{bot-y}" fill="{"#f3f3f1" if i%2==0 else "#ffffff"}"/>'); 
        for k,line in enumerate(s.split("|")): txt((X(a)+X(b))/2,y+17+k*17,line,13.5,INK,"middle")
    for t,s in ticks:
        o.append(f'<line x1="{X(t):.1f}" x2="{X(t):.1f}" y1="{top}" y2="{bot}" stroke="{GRID}"/>'); txt(X(t),bot+17,s,13,SUB,"middle")
    txt(R,bot+35,unit,13,SUB,"end")
    for (n,m,col),r in zip(wires,rows):
        lv=lambda b:r if b&m else r+h
        cur=[b for t,b in ev if t<=t0]; cur=cur[-1] if cur else ev[0][1]
        d=[f"M{X(t0):.1f} {lv(cur)}"]
        for t,b in ev:
            if t0<t<t1 and (b^cur)&m: d.append(f"H{X(t):.2f}V{lv(b)}")
            if t0<t<t1: cur=b
        d.append(f"H{X(t1):.1f}")
        o.append(f'<path d="{"".join(d)}" fill="none" stroke="{col}" stroke-width="{1.2 if t1-t0>1e5 else 2}"/>')
        txt(L-14,r+h/2+5,n,14,SUB,"end")
    txt(24,rows[0]+h+gap/2+5,"computer",15); txt(24,rows[2]+h+gap/2+5,"device",15)
    return X,top,bot,rows
def mark(P,t,s,anchor="start",dy=0):
    X,top,bot,_=P; o.append(f'<line x1="{X(t):.1f}" x2="{X(t):.1f}" y1="{top-6}" y2="{bot}" stroke="{INK}" stroke-width="1.5" stroke-dasharray="4 3"/>'); txt(X(t)+(6 if anchor=="start" else -6),top-10+dy,s,13.5,INK,anchor)
txt(24,38,"A sensor loses its power in the middle of a reading, and the program does not notice",22,INK,weight=600)
txt(24,62,"Recorded in the simulation of the chip. Blue: what the computer sees. Orange: what the device sees. Green: the device's power switch.",14.5,SUB)
P1=panel(100,-24000,resume+36000,"The whole rescue",[(i*60000,f"{i}") for i in range(0,int(resume/60000)+1)],"milliseconds after the failure",
 [(-24000,off,"no answer:|the chip asks again"),(off,on,"power off,|both lines pulled low"),(on,alive,"power on,|the device starts"),(alive,resume,"settings, data,|check"),(resume,resume+36000,"computer|goes on")],h=24,gap=15)
P2=panel(P1[2]+90,-6500,6500,"The failure, close up",[(i*3000,f"{i*50}") for i in range(-2,3)],"microseconds after the failure",[])
mark(P2,0,"the device loses its power")
P3=panel(P2[2]+90,resume-6500,resume+6500,"Back again, close up",[(resume+i*3000,f"{(resume/60+i*50)/1000:.2f}") for i in range(-2,3)],"milliseconds after the failure",[])
mark(P3,resume,"the chip lets go: first bit of the answer")
H=P3[2]+50
s=f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H:.0f}" font-family="Inter, Helvetica, Arial, sans-serif"><rect width="{W}" height="{H:.0f}" fill="#ffffff"/>'+"\n".join(o)+"</svg>"
open(os.path.join(lib.ROOT, "docs", "not-today.svg"), "w").write(s)
