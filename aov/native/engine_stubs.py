"""What libil2cpp.so expects from outside: Unity engine calls that are plain maths or constants, and libRapidXml.so.

Unity's conventions: left-handed, quaternion x y z w, Euler angles applied z, x, y. install(g) registers everything on a
battle.Engine.
"""
import math
import re
import struct
import xml.etree.ElementTree as ET

import numpy as np
from unicorn.arm64_const import UC_ARM64_REG_D0, UC_ARM64_REG_S0


def v(g,p,n): return [float(x) for x in struct.unpack('<%df'%n,g.rd(p,4*n))]
def out(g,p,a): g.wr(p,struct.pack('<%df'%len(a),*a))
def mul(a,b):
    ax,ay,az,aw=a; bx,by,bz,bw=b
    return [aw*bx+ax*bw+ay*bz-az*by, aw*by+ay*bw+az*bx-ax*bz, aw*bz+az*bw+ax*by-ay*bx, aw*bw-ax*bx-ay*by-az*bz]
def from_matrix(m):
    (a,b,c),(d,e,f),(g,h,i)=m; t=a+e+i
    if t>0: s=math.sqrt(t+1); w=s/2; s=.5/s; return [(h-f)*s,(c-g)*s,(d-b)*s,w]
    if a>=e and a>=i: s=math.sqrt(1+a-e-i); k=.5/s; return [s/2,(b+d)*k,(c+g)*k,(h-f)*k]
    if e>i: s=math.sqrt(1+e-a-i); k=.5/s; return [(b+d)*k,s/2,(f+h)*k,(c-g)*k]
    s=math.sqrt(1+i-a-e); k=.5/s; return [(c+g)*k,(f+h)*k,s/2,(d-b)*k]
def look(fw,up):
    z=np.array(fw,float); n=np.linalg.norm(z)
    if n<1e-6: return [0,0,0,1]
    z/=n; x=np.cross(up,z); n=np.linalg.norm(x)
    if n<1e-6: return fromto([0,0,1],z)
    x/=n; y=np.cross(z,x); return from_matrix(np.array([x,y,z]).T.tolist())
def fromto(a,b):
    a=np.array(a,float); b=np.array(b,float); n=np.linalg.norm(a)*np.linalg.norm(b)
    if n<1e-12: return [0,0,0,1]
    d=float(a@b)/n
    if d<-0.999999:
        ax=np.cross([1,0,0],a); ax=ax if np.linalg.norm(ax)>1e-6 else np.cross([0,1,0],a); ax/=np.linalg.norm(ax); return [*ax,0]
    q=np.array([*(np.cross(a,b)/n),1+d]); return (q/np.linalg.norm(q)).tolist()
def axis(rad,ax):
    n=math.sqrt(sum(t*t for t in ax))
    if n<1e-6: return [0,0,0,1]
    s=math.sin(rad/2)/n; return [ax[0]*s,ax[1]*s,ax[2]*s,math.cos(rad/2)]
def euler(e): return mul(mul(axis(e[1],[0,1,0]),axis(e[0],[1,0,0])),axis(e[2],[0,0,1]))
def mat(q):
    x,y,z,w=q; return np.array([[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)],[2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)],[2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]])
def to_euler(q):
    m=mat(q); s=max(-1,min(1,-m[1][2])); x=math.asin(s)
    if abs(s)<0.999999: return [x,math.atan2(m[0][2],m[2][2]),math.atan2(m[1][0],m[1][1])]
    return [x,math.atan2(-m[2][0],m[0][0]),0.0]
def lerp(a,b,t,sph):
    d=sum(p*q for p,q in zip(a,b)); s=-1 if d<0 else 1; d=abs(d)
    if sph and d<0.95: o=math.acos(d); k=math.sin(o); u,w=math.sin(o*(1-t))/k,math.sin(o*t)/k
    else: u,w=1-t,t
    r=[p*u+s*q*w for p,q in zip(a,b)]; n=math.sqrt(sum(p*p for p in r)); return [p/n for p in r]
def s0(g,i=0):
    return struct.unpack('<f',(g.uc.reg_read(UC_ARM64_REG_S0+i)&0xffffffff).to_bytes(4,'little'))[0]
def install_maths(g):
    V3,Q,F,M='UnityEngine.Vector3&','UnityEngine.Quaternion&','System.Single','UnityEngine.Matrix4x4&'
    def add(n,args,f):
        def run(e): f(*[e.x(i) for i in range(6)]); return None
        full='UnityEngine.'+n+'('+','.join(args)+')'; g.icall(full,run)
    add('Quaternion::LookRotation_Injected',[V3,V3,Q],lambda a,b,o,*_:out(g,o,look(v(g,a,3),v(g,b,3))))
    add('Quaternion::FromToRotation_Injected',[V3,V3,Q],lambda a,b,o,*_:out(g,o,fromto(v(g,a,3),v(g,b,3))))
    add('Quaternion::Inverse_Injected',[Q,Q],lambda a,o,*_:out(g,o,(lambda q:[-q[0],-q[1],-q[2],q[3]])(v(g,a,4))))
    add('Quaternion::Internal_FromEulerRad_Injected',[V3,Q],lambda a,o,*_:out(g,o,euler(v(g,a,3))))
    add('Quaternion::Internal_ToEulerRad_Injected',[Q,V3],lambda a,o,*_:out(g,o,to_euler(v(g,a,4))))
    add('Quaternion::AngleAxis_Injected',[F,V3,Q],lambda a,o,*_:out(g,o,axis(math.radians(s0(g)),v(g,a,3))))
    for n,sp,cl in(('Slerp',1,1),('SlerpUnclamped',1,0),('Lerp',0,1),('LerpUnclamped',0,0)):
        add('Quaternion::%s_Injected'%n,[Q,Q,F,Q],lambda a,b,o,*_,sp=sp,cl=cl:out(g,o,lerp(v(g,a,4),v(g,b,4),max(0,min(1,s0(g))) if cl else s0(g),sp)))
    def trs(p,q,s,o,*_):
        r=np.eye(4); r[:3,:3]=mat(v(g,q,4))*np.array(v(g,s,3)); r[:3,3]=v(g,p,3); out(g,o,r.T.flatten().tolist())
    add('Matrix4x4::TRS_Injected',[V3,Q,V3,M],trs)
    def inv(a,o,*_):
        m=np.array(v(g,a,16)).reshape(4,4).T
        try: r=np.linalg.inv(m)
        except np.linalg.LinAlgError: r=np.zeros((4,4))
        out(g,o,r.T.flatten().tolist())
    add('Matrix4x4::Inverse_Injected',[M,M],inv)


def num(s,f):
    m=re.match(r'\s*[-+]?(0[xX][0-9a-fA-F]+|\d+)',s) if f is int else re.match(r'\s*[-+]?(\d+\.?\d*([eE][-+]?\d+)?|\.\d+([eE][-+]?\d+)?)',s)
    return (int(m[0],0 if 'x' in m[0].lower() else 10) if f is int else float(m[0])) if m else 0
def truth(s): return int(s.strip().lower() in ('true','1','yes'))
class Document:
    """A parsed file; nodes and attributes are list indices."""
    def __init__(d,base,data):
        d.base=base; d.nodes=[]; d.attrs=[]; d.err=None
        try: root=ET.fromstring(data)
        except ET.ParseError as e: d.err=str(e); root=None
        d.top=d.add(None,[root] if root is not None else [],'')
    def add(d,el,kids,tag):
        i=len(d.nodes); n=dict(tag=tag,val=(el.text or '') if el is not None else '',kids=[],next=None,at=[],parent=None); d.nodes.append(n)
        if el is not None:
            for k,v in el.attrib.items(): n['at'].append(len(d.attrs)); d.attrs.append([k,v,i,len(n['at'])-1])
        for c in kids: n['kids'].append(d.add(c,list(c),c.tag))
        for a,b in zip(n['kids'],n['kids'][1:]): d.nodes[a]['next']=b
        return i
class RapidXml:
    """libRapidXml.so answered in Python: a read-only tree behind numeric handles."""
    NODE,ATTR=8,0x4000000
    def __init__(r,g,addr):
        r.g=g; r.docs={}; r.n=0; r.text={}
        for name,f in dict(GetLastErrorMessage=lambda d,*_:r.c(d.err) if d.err else 0,
          NodeValue=lambda d,n,_:r.c(n['val']), FirstAttributePtr=lambda d,n,_:r.a(d,n['at'][:1]), FirstAttributePtrWithName=lambda d,n,k:r.a(d,[i for i in n['at'] if d.attrs[i][0]==k]),
          HasAttribute=lambda d,n,k:int(r.get(d,n,k) is not None), AttributeBool=lambda d,n,k:truth(r.get(d,n,k) or ''),
          AttributeInt=lambda d,n,k:num(r.get(d,n,k) or '',int), AttributeUInt=lambda d,n,k:num(r.get(d,n,k) or '',int), AttributeInt64=lambda d,n,k:num(r.get(d,n,k) or '',int), AttributeUInt64=lambda d,n,k:num(r.get(d,n,k) or '',int),
          AttributeFloat=lambda d,n,k:r.f(num(r.get(d,n,k) or '',float)), AttributeDouble=lambda d,n,k:r.d(num(r.get(d,n,k) or '',float)),
          AttributeStringPtr=lambda d,n,k:0 if r.get(d,n,k) is None else r.c(r.get(d,n,k)),
          FirstNodePtr=lambda d,n,_:r.h(d,n['kids'][:1]), FirstNodePtrWithName=lambda d,n,k:r.h(d,[i for i in n['kids'] if d.nodes[i]['tag']==k]),
          NextSiblingPtr=lambda d,n,_:r.h(d,[n['next']]), NextSiblingPtrWithName=lambda d,n,k:r.h(d,[r.after(d,n,k)]),
          GetNodeTagPtr=lambda d,n,_:r.c(n['tag']), GetChildNodeCount=lambda d,n,_:len(n['kids']), GetAttributeCount=lambda d,n,_:len(n['at']),
          NextAttributePtr=lambda d,a,_:r.a(d,d.nodes[a[2]]['at'][a[3]+1:a[3]+2]), NextAttributePtrWithName=lambda d,a,k:r.a(d,[i for i in d.nodes[a[2]]['at'][a[3]+1:] if d.attrs[i][0]==k]),
          GetAttributeNamePtr=lambda d,a,_:r.c(a[0]), GetAttributeValuePtr=lambda d,a,_:r.c(a[1]), GetAttributeValueBool=lambda d,a,_:truth(a[1]),
          GetAttributeValueInt=lambda d,a,_:num(a[1],int), GetAttributeValueUInt=lambda d,a,_:num(a[1],int), GetAttributeValueInt64=lambda d,a,_:num(a[1],int), GetAttributeValueUInt64=lambda d,a,_:num(a[1],int),
          GetAttributeValueFloat=lambda d,a,_:r.f(num(a[1],float)), GetAttributeValueDouble=lambda d,a,_:r.d(num(a[1],float))).items():
            g.replace(addr[name],lambda f=f,name=name:r.call(f,name))
        g.replace(addr['LoadStr'],lambda:r.load(g.text(g.x(0)).encode())); g.replace(addr['LoadBytes'],lambda:r.load(r.bytes(g.x(0)))); g.replace(addr['DisposeThis'],lambda:(r.docs.pop(g.x(0),None),0)[1])
    def bytes(r,arr):
        n=struct.unpack('<I',r.g.rd(arr+0x10,4))[0]; d=r.g.rd(arr+0x18,n); k=d.find(0); return d[:k] if k>=0 else d
    def load(r,data):
        r.n+=1; base=0x100000000000+(r.n<<28); r.docs[base]=Document(base,data)
        if r.docs[base].err: print('  XML error',r.docs[base].err,data[:80])
        return base
    def call(r,f,name):
        g=r.g; d=r.docs.get(g.x(0))
        if d is None: print('  rapidxml: no document',name); return 0
        p=g.x(1)
        if name=='GetLastErrorMessage': return f(d)
        k=(p&0xfffffff) if p>=1<<32 else 0
        o=d.attrs[(k-r.ATTR)//8] if k>=r.ATTR else d.nodes[(k-8)//8 if k else d.top]
        return f(d,o,g.text(g.x(2)) if name.endswith('WithName') or 'Attribute' in name and not name.startswith(('Get','First','Next')) else None)
    def h(r,d,ids): return d.base+8+8*ids[0] if ids and ids[0] is not None else 0
    def a(r,d,ids): return d.base+r.ATTR+8*ids[0] if ids else 0
    def after(r,d,n,k):
        i=n['next']
        while i is not None and d.nodes[i]['tag']!=k: i=d.nodes[i]['next']
        return i
    def get(r,d,n,k): return next((d.attrs[i][1] for i in n['at'] if d.attrs[i][0]==k),None)
    def c(r,s):
        if s not in r.text: r.text[s]=r.g.cstr(s.encode())
        return r.text[s]
    def f(r,v): r.g.uc.reg_write(UC_ARM64_REG_D0,int.from_bytes(struct.pack('<f',v),'little'))
    def d(r,v): r.g.uc.reg_write(UC_ARM64_REG_D0,int.from_bytes(struct.pack('<d',v),'little'))
# the C# methods that stand for the library's entry points
RAPIDXML = """GetLastErrorMessage DisposeThis NodeValue FirstAttributePtr FirstAttributePtrWithName NextAttributePtr
NextAttributePtrWithName HasAttribute AttributeBool AttributeInt AttributeUInt AttributeInt64
AttributeUInt64 AttributeFloat AttributeDouble AttributeStringPtr FirstNodePtr FirstNodePtrWithName
NextSiblingPtr NextSiblingPtrWithName GetNodeTagPtr GetChildNodeCount GetAttributeCount GetAttributeNamePtr
GetAttributeValuePtr GetAttributeValueBool GetAttributeValueInt GetAttributeValueUInt GetAttributeValueInt64
GetAttributeValueUInt64 GetAttributeValueFloat GetAttributeValueDouble""".split()


def xml_methods(g):
    """{name: address}; the two LoadFromString are told apart by their place in the source: text first, then bytes."""
    at = {name: g.address("RapidXmlParser::" + name) for name in RAPIDXML}
    at["LoadStr"], at["LoadBytes"] = sorted(g.addresses("RapidXmlParser::LoadFromString"))
    return at


def float_result(value):
    """An engine call that returns a float."""
    def answer(g):
        x = value() if callable(value) else value
        g.uc.reg_write(UC_ARM64_REG_D0, int.from_bytes(struct.pack('<f', x), 'little'))
    return answer


def install_constants(g):
    U = 'UnityEngine.'
    for n in ('SystemInfo::GetProcessorCount', 'SystemInfo::get_processorCount'):
        g.icall(U + n, lambda e: 1)
    g.icall(U + 'SystemInfo::GetPhysicalMemoryMB', lambda e: 8192)
    for n in ('get_time', 'get_realtimeSinceStartup', 'get_unscaledTime', 'get_fixedTime', 'get_timeSinceLevelLoad'):
        g.icall(U + 'Time::' + n, float_result(lambda: g.gametime))
    for n in ('get_deltaTime', 'get_unscaledDeltaTime', 'get_fixedDeltaTime'):
        g.icall(U + 'Time::' + n, float_result(0.066))
    g.icall(U + 'Time::get_timeScale', float_result(1.0))
    g.icall(U + 'Time::get_frameCount', lambda e: int(g.gametime * 15))
    g.icall(U + 'Application::get_isPlaying', lambda e: 1)
    g.icall(U + 'Application::get_platform', lambda e: 11)
    for n in ('get_persistentDataPath', 'get_dataPath', 'get_streamingAssetsPath', 'get_temporaryCachePath'):
        g.icall(U + 'Application::' + n, lambda e: g.napi('string_new', g.cstr(b'/data')))
    g.icall(U + 'Debug::get_isDebugBuild', lambda e: 0)
    g.icall(U + 'Debug::ExtractStackTraceNoAlloc(System.Byte*,System.Int32,System.String)', lambda e: 0)


def install(g):
    install_constants(g)
    install_maths(g)
    g.xml = RapidXml(g, xml_methods(g))
