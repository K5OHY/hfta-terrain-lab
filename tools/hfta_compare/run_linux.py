import sys, ctypes, numpy as np
lib = ctypes.CDLL(sys.argv[1]); f=lib.ytwcore1_
R=ctypes.c_float; I=ctypes.c_int16
def load(fn):
    d=np.zeros(151,np.float32); h=np.zeros(151,np.float32); fac=1.0; i=1
    for ln in open(fn, errors='replace'):
        s=ln.replace(',',' ').strip()
        if s.lower().startswith('meters'): fac=3.281; continue
        p=s.split()
        try: a,b=float(p[0]),float(p[1])
        except Exception: continue
        if i>148: break
        d[i]=np.float32(a)*np.float32(fac); h[i]=np.float32(b)*np.float32(fac); i+=1
    return d,h
out=open(sys.argv[3],'w')
P=lambda a: a.ctypes.data_as(ctypes.c_void_p)
for ln in open(sys.argv[2]):
    t=ln.split()
    cid,pro=t[0],'/tmp/cmp/'+t[1]; freq=float(t[2]); ak=int(t[3]); dd=int(t[4]); eps=float(t[5]); sig=float(t[6])
    hs=np.array([float(x) for x in t[7:11]],np.float32); ph=np.array([int(x) for x in t[11:15]],np.int16)
    d,h=load(pro); o=np.zeros(140,np.float32)
    f(P(d),P(h),P(hs),ctypes.byref(R(freq)),ctypes.byref(R(eps)),ctypes.byref(R(sig)),ctypes.byref(I(ak)),ctypes.byref(I(dd)),ctypes.byref(I(0)),ctypes.byref(R(5.0)),P(o),P(ph))
    out.write(cid+',linux,'+','.join('%.4f'%v for v in o)+'\n')
