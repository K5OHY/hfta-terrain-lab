"""A full two-dimensional method of moments for a vertical over terrain: every piece of ground acts on every other, at a dozen
pieces a wavelength. Far slower than terrain_lab/wave.py, which it is here to check. Needs scipy; the app doesn't use it.

The ground is an impedance surface and is level for good past both ends. `noback=True` leaves out what bounces back outward."""
import numpy as np
from scipy.special import hankel2,hankel2e
C=299.792458
def delta(f,e,s):
    ec=e-60j*(C/f)*s; return np.sqrt(ec-1)/ec
def mesh(d,g,lam,cpw=16,back=3,front=6,fine=0.01):
    # x grid: fine at 0 growing; flat behind (continue slope ~1 lam then level)
    far=d[-1]+front*lam; xs=[0.];h=fine*lam
    while xs[-1]<far:
        h=min(max(fine*lam,0.12*xs[-1]),lam/cpw); xs.append(xs[-1]+h)
    xb=[0.]
    while xb[-1]>-back*lam:
        h=min(max(fine*lam,0.12*-xb[-1]),lam/cpw); xb.append(xb[-1]-h)
    x=np.array(xb[::-1][:-1]+xs)
    y=np.interp(x,d,g)
    return x,y
def solve(d,g,f,dl,angs,z,cpw=16,back=3,front=6,noback=False,salt=None):
    lam=C/f;k=2*np.pi/lam
    x,y=mesh(np.asarray(d,float),np.asarray(g,float)-g[0],lam,cpw,back,front)
    mx,my=(x[1:]+x[:-1])/2,(y[1:]+y[:-1])/2; dx,dy=np.diff(x),np.diff(y); L=np.hypot(dx,dy); nx,ny=-dy/L,dx/L
    D=np.full(len(mx),dl,complex)
    if salt is not None: D[salt(mx)]=salt.d
    th=np.radians(angs); c,s=np.cos(th),np.sin(th)
    G=[-.906179845938664,-.538469310105683,0,.538469310105683,.906179845938664]; W=[.236926885056189,.478628670499366,.568888888888889,.478628670499366,.236926885056189]
    n=len(mx)
    def kern(ox,oy,deriv=False):
        out=np.zeros((len(ox),n),complex)
        for t,w in zip(G,W):
            qx,qy=mx+t*dx/2,my+t*dy/2
            Rx=ox[:,None]-qx;Ry=oy[:,None]-qy;r=np.hypot(Rx,Ry); r=np.maximum(r,1e-9)
            Rn=Rx*nx+Ry*ny; h1=hankel2(1,k*r)
            if not deriv:
                v=-(1j*k/4)*h1*Rn/r - 1j*k*D*(-.25j)*hankel2(0,k*r)
            else:
                v=-(1j*k/4)*(h1/r*nx-Rn*Rx/r*k*hankel2(2,k*r)/r) - 1j*k*D*(1j*k/4)*h1*Rx/r
            out+=w/2*v*L
        return out
    A=kern(mx,my)
    i=np.arange(n); gam=0.5772156649
    self0=-.25j*L*(1-2j/np.pi*(np.log(k*L/4)+gam-1))
    A[i,i]=-1j*k*D*self0
    # tails (flat extensions, level at end heights)
    sg=np.concatenate([[0],np.geomspace(.02*lam,3e7*lam,260)]); gm=np.sqrt(sg[1:]*sg[:-1]);gm[0]=sg[1]/2; gw=np.diff(sg)
    def tail(ox,oy,deriv=False):
        T=np.zeros((len(ox),len(th)),complex)
        for sd in (1,-1):
            X=(x[-1] if sd>0 else x[0]); Y=(y[-1] if sd>0 else y[0]); dd=D[-1] if sd>0 else D[0]
            q=X-1j*gm*sd*1.0 if sd>0 else X+1j*gm
            jac=-1j if sd>0 else -1j   # dx' along increasing x: forward: X->X-j inf ; back: from X+j inf -> X
            Rx=ox[:,None]-q; Ry=(oy-Y)[:,None]; r=np.sqrt(Rx*Rx+Ry*Ry); r=np.where(r.real<0,-r,r)
            sgn=1 if sd>0 else -1
            u0=(2*s/(s+dd))[None]*np.exp(1j*k*Y*s)*np.exp(-1j*k*q[:,None]*(sgn-c))
            fac=np.exp(-1j*k*(r-sgn*(q-ox[:,None])))
            h1=hankel2e(1,k*r)
            if not deriv: K=-(1j*k/4)*h1*Ry/r-1j*k*dd*(-.25j)*hankel2e(0,k*r)
            else: K=-(1j*k/4)*(-Ry*Rx/r*k*hankel2e(2,k*r)/r)-1j*k*dd*(1j*k/4)*h1*Rx/r
            T+=np.exp(1j*k*sgn*ox)[:,None]*((K*fac*gw*jac)@u0)
        return T
    # real-axis part of the forward flat extension (known field), fine uniform-phase cells
    ry2=np.max((my-y[-1])**2); FR=float(np.max(k*(my-y[-1])**2/3-(x[-1]-mx))); X1=x[-1]
    if FR>0:
        e=[X1]
        while e[-1]<X1+FR:
            t=e[-1]-X1; rate=k*np.max((my-y[-1])**2/np.maximum(x[-1]-mx+t,lam/8)**2)/2+k*(1-0)*0
            e.append(e[-1]+min(.4/max(rate,1e-12),lam/6+t/12))
        e=np.array(e);qx=(e[1:]+e[:-1])/2;qw=np.diff(e);Y=y[-1];dd=D[-1]
        us=(2*s/(s+dd))*np.exp(1j*k*Y*s)*np.exp(-1j*k*np.outer(qx,1-c))*np.sinc(np.outer(qw,1-c)*k/2/np.pi)
        x=np.concatenate([x[:1],x[1:-1],[e[-1]]]); 
        def ext(ox,oy,deriv=False):
            Rx=ox[:,None]-qx;Ry=(oy-Y)[:,None];r=np.hypot(Rx,Ry);h1=hankel2e(1,k*r)
            K=(-(1j*k/4)*h1*Ry/r-1j*k*dd*(-.25j)*hankel2e(0,k*r)) if not deriv else (-(1j*k/4)*(-Ry*Rx/r*k*hankel2e(2,k*r)/r)-1j*k*dd*(1j*k/4)*h1*Rx/r)
            return np.exp(1j*k*ox)[:,None]*((K*np.exp(-1j*k*(r+Rx))*qw)@us)
        tail0=tail; tail=lambda ox,oy,deriv=False: tail0(ox,oy,deriv)+ext(ox,oy,deriv)
    inc=np.exp(1j*k*(mx[:,None]*c+my[:,None]*s))
    b=inc+tail(mx,my)
    M=.5*np.eye(n)-A
    if noback: # keep only sources farther out (x' >= x)
        M=np.triu(M)
    u=np.linalg.solve(M,b)
    z=np.asarray(z,float); o0=np.zeros(len(z))
    E=1j*k*c*np.exp(1j*k*z[:,None]*s)+tail(o0,z,True)+kern(o0,z,True)@u
    return E/(1j*k), u, (mx,my)
def flat(z,angs,f,dl):
    th=np.radians(angs);k=2*np.pi*f/C;s=np.sin(th);G=(s-dl)/(s+dl);z=np.asarray(z)[:,None]
    return np.cos(th)*(np.exp(1j*k*z*s)+G*np.exp(-1j*k*z*s))
def src(f,base=0.05,n=10):
    lam=C/f;L=lam/4;u=(np.arange(n)+.5)/n*L; return base+u, np.sin(2*np.pi/lam*(L-u))
