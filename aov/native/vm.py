"""Run the game's own compiled code (libil2cpp.so) on this PC: no phone, no game process, only the lab's files.

    vm = Game(); vm.call_name("NucleusDrive.Logic", "LFrameRandom") ...      python -m aov.native.vm      (self-test)

How it works (addresses count from load address 0, as in il2cpp-names.tsv; build.py finds those of the installed library):
* unpack(): the shipped file is packed. Its own start code (DT_INIT) runs here once at a non-zero address and
  leaves the plain image, saved as libil2cpp.image.bin. The code part equals the phone's memory dump byte for byte.
* Machine maps that image in the Unicorn arm64 emulator; imports go to libc_shim.c (hot ones) or to Libc's Python.
* Game() runs the constructors, reads the il2cpp_* API table (names -> addresses) and il2cpp_init,
  which loads the game's own global-metadata.dat. Then any C# method can be called: object in x0, arguments, MethodInfo 0.
* Threads take turns and only switch when one waits. The garbage collector is off (GC_DONT_GC).
* Object headers are 8 bytes, not stock il2cpp's 16: take field offsets from the il2cpp API.
docs/NATIVE_VM.md lists what works, what is next and the traps met on the way.
Unity engine calls (icalls into libunity) are not provided: only pure logic runs.
"""
import collections
import functools
import hashlib
import json
import math
import os
from pathlib import Path
import re
import struct
import subprocess
import threading
import time

import numpy as np
from unicorn import *
from unicorn.arm64_const import *

from aov import paths
from aov.core import machine

NATIVE = paths.LAB / "input/native"
UNPACKED_FROM, IMAGE, METADATA = NATIVE / "libil2cpp.so", NATIVE / "libil2cpp.image.bin", NATIVE / "global-metadata.dat"
STACK, HEAP, TRAP, TLS, SHIM = 0x7000000000, 0x5000000000, 0x6000000000, 0x7100000000, 0x3000001000
DT_INIT, DT_INIT_ARRAY, DT_INIT_ARRAYSZ = 12, 25, 27
M = 2 ** 64 - 1


@functools.lru_cache(maxsize=1)
def code_range():
    """(first, last) address of the library's own code: its first executable segment."""
    with open(UNPACKED_FROM, "rb") as file:
        head = file.read(0x1000)
    table, = struct.unpack_from("<Q", head, 32)
    count, = struct.unpack_from("<H", head, 56)
    rows = [struct.unpack_from("<IIQQQQQQ", head, table + 56 * k) for k in range(count)]
    start, size = next((r[3], r[5]) for r in rows if r[0] == 1 and r[1] & 1)
    return start, start + size


@functools.lru_cache(maxsize=1)
def shim():
    """(machine code, {name: address}) of libc_shim.c. It lies ready beside it; when the source was changed it is compiled with the NDK into the lab's out/."""
    source = Path(__file__).with_name("libc_shim.c")
    ready = json.loads(source.with_suffix(".json").read_text())
    if ready["of"] == hashlib.sha1(source.read_text(encoding="utf-8").encode()).hexdigest():
        return source.with_suffix(".bin").read_bytes(), ready["at"]
    out = paths.LAB / "out/libc_shim"
    if not out.with_suffix(".json").exists():
        ndk = machine.ndk()
        elf = str(out.with_suffix(".elf"))
        subprocess.run([ndk / "clang", "--target=aarch64-linux-android24", "-O2", "-ffreestanding", "-fno-builtin", "-w",
                        "-fno-stack-protector", "-mno-outline-atomics", "-nostdlib", "-static", f"-Wl,-Ttext={SHIM:#x}",
                        "-Wl,--image-base=0x3000000000", "-Wl,-e,s_zero", "-o", elf,
                        str(Path(__file__).with_name("libc_shim.c"))], check=True)
        subprocess.run([ndk / "llvm-objcopy", "-O", "binary", "-j", ".text", elf, str(out.with_suffix(".bin"))], check=True)
        lines = subprocess.run([ndk / "llvm-nm", elf], check=True, capture_output=True, text=True).stdout.splitlines()
        out.with_suffix(".json").write_text(json.dumps({l.split()[2][2:]: int(l.split()[0], 16) for l in lines if " s_" in l}))
    return out.with_suffix(".bin").read_bytes(), json.loads(out.with_suffix(".json").read_text())


class Machine:
    """The library mapped at address base with its imports resolved to shim or trap addresses."""
    def __init__(self, library=UNPACKED_FROM, base=0, image=None):
        self.d=d=library.read_bytes(); self.uc=uc=Uc(UC_ARCH_ARM64,UC_MODE_ARM)
        uc.reg_write(UC_ARM64_REG_CPACR_EL1, 3<<20)
        ph,=struct.unpack_from('<Q',d,32); n,=struct.unpack_from('<H',d,56); seg=[struct.unpack_from('<IIQQQQQQ',d,ph+56*i) for i in range(n)]
        top=max(s[3]+s[6] for s in seg if s[0]==1); size=(top+0xffff)&~0xffff
        img=bytearray(size)
        for s in seg:
            if s[0]==1: img[s[3]:s[3]+s[5]]=d[s[2]:s[2]+s[5]]
            if s[0]==2: dyn=s
        if image: img[:]=image.read_bytes().ljust(size,b'\0')[:size]
        self.dyn={}; off=dyn[2]
        while True:
            t,v=struct.unpack_from('<QQ',d,off); off+=16
            if not t: break
            self.dyn.setdefault(t,v)
        a=np.frombuffer(img,np.uint64)
        self.size=size; self.names={}; self.exports={}
        sym,stro=self.dyn[6],self.dyn[5]
        def symbol(i):
            nm,info,oth,shn,val,sz=struct.unpack_from('<IBBHQQ',img,sym+24*i)
            e=img.index(0,stro+nm); return bytes(img[stro+nm:e]).decode(),shn,val
        self.traps=[]
        code,fast=shim(); fast=dict(fast)
        fast.update({k:fast['zero'] for k in 'pthread_mutex_init pthread_mutex_destroy pthread_mutex_lock pthread_mutex_unlock pthread_mutexattr_init pthread_mutexattr_settype pthread_mutexattr_destroy pthread_mutex_trylock pthread_rwlock_wrlock pthread_rwlock_rdlock pthread_rwlock_unlock __cxa_atexit sched_yield mprotect madvise'.split()})
        fast['__memcpy_chk']=fast['memcpy']; fast['__memmove_chk']=fast['memmove']; self.fast=fast
        for table,length in ((self.dyn[7],self.dyn[8]),(self.dyn[23],self.dyn[2])):
            r=np.frombuffer(bytes(img[table:table+length]),dtype=[('o','<u8'),('t','<u4'),('s','<u4'),('a','<i8')])
            rel=r[r['t']==1027]; ok=rel['o']%8==0
            view=np.frombuffer(img,np.uint64); view[(rel['o'][ok]//8).astype(np.int64)]=(rel['a'][ok]+base).astype(np.uint64)
            for o,ad in zip(rel['o'][~ok],rel['a'][~ok]): struct.pack_into('<q',img,int(o),int(ad)+base)
            for o,t,s,ad in r[r['t']!=1027].tolist():
                name,shn,val=symbol(s)
                if shn: v=val+ad+base; self.exports[name]=val
                else:
                    if name in fast: self.names[name]=fast[name]
                    if name not in self.names: self.names[name]=TRAP+16*len(self.traps); self.traps.append(name)
                    v=self.names[name]+ad
                struct.pack_into('<Q',img,o,v&(2**64-1))
        self.img,self.base=img,base; uc.mem_map(base,size); uc.mem_write(base,bytes(img))
        if not base: uc.mem_unmap(0,0x1000)                  # null pointers must fault
        uc.mem_map(STACK-0x800000,0x800000); uc.mem_map(HEAP,0x40000000); uc.mem_map(TRAP,0x10000); uc.mem_map(TLS,0x10000); uc.mem_map(0x3000001000,0x1000); uc.mem_write(0x3000001000,code)
        uc.mem_write(TRAP,b'\xc0\x03\x5f\xd6'*0x4000); uc.reg_write(UC_ARM64_REG_TPIDR_EL0,TLS+0x1000)
        self.brk=HEAP; self.missing={}; self.py={}; self.calls={}
        uc.hook_add(UC_HOOK_CODE,self.trap,begin=TRAP,end=TRAP+0xffff)
    def alloc(self,n):
        p=self.brk; self.brk+=(n+31)&~15; return p
    def x(self,i): return self.uc.reg_read(UC_ARM64_REG_X0+i)
    def trap(self,uc,addr,size,_):
        k=(addr-TRAP)//16
        if addr%16 or k>=len(self.traps): return
        name=self.traps[k]; f=self.py.get(name); self.calls[name]=self.calls.get(name,0)+1
        if f is None: self.missing[name]=self.missing.get(name,0)+1; r=0
        else:
            try: r=f(self)
            except UcError as x: print('libc',name,[hex(self.x(i)) for i in range(5)],x); raise
        if r is not None: uc.reg_write(UC_ARM64_REG_X0,r&(2**64-1))
    def call(self,addr,*args,count=0):
        uc=self.uc; uc.reg_write(UC_ARM64_REG_SP,STACK-0x1000)
        for i,a in enumerate(args): uc.reg_write(UC_ARM64_REG_X0+i,a&(2**64-1))
        end=TRAP+0xfff0; uc.reg_write(UC_ARM64_REG_X30,end)
        uc.emu_start(addr,end,count=count); return uc.reg_read(UC_ARM64_REG_X0)


class Libc(Machine):
    """c_<name>(registers...) implements one libc import; returning None leaves the registers alone."""
    def __init__(self,verbose=False,**where):
        super().__init__(**where); self.v=verbose; self.free=collections.defaultdict(list); self.sizes={}; self.tls={}; self.keys=0
        self.th=[dict(r=None,wait=None,tls=self.tls,id=1000)]; self.now=0; self.idle=0; self.files={}; self.fd=100; self.maps=0x5800000000; self.uc.mem_map(self.maps,0x40000000); self.errno=TLS+0x2000; self.clock=1000.0; self.opened=[]
        self.ro={}
        for k in dir(self):
            if k.startswith('c_'): self.py[k[2:]]=(lambda f: lambda e: f(*[e.x(i) for i in range(f.__code__.co_argcount-1)]))(getattr(self,k))
        for k in ('pthread_mutex_init pthread_mutex_destroy pthread_mutex_lock pthread_mutex_unlock pthread_mutexattr_init pthread_mutexattr_settype pthread_mutexattr_destroy pthread_cond_init pthread_cond_destroy pthread_cond_broadcast pthread_cond_signal pthread_cond_wait pthread_rwlock_wrlock pthread_rwlock_rdlock pthread_rwlock_unlock pthread_atfork pthread_attr_init pthread_attr_destroy pthread_detach pthread_setname_np pthread_join pthread_sigmask pthread_mutex_trylock mprotect madvise munmap sched_yield usleep nanosleep sigaction sigemptyset sigfillset sigdelset sigaddset setjmp __cxa_atexit __cxa_finalize atexit sem_init sem_post sem_wait signal setenv unsetenv fflush android_set_abort_message mkdir socket access').split():
            if k not in self.py: self.py[k]=lambda e:0
        self.py['access']=lambda e:M
        for nm,f in dict(sin=math.sin,cos=math.cos,tan=math.tan,asin=math.asin,acos=math.acos,atan=math.atan,exp=math.exp,log=math.log,log10=math.log10,log2=math.log2).items():
            self.py[nm]=self.fl(f); 
            self.py[nm+'f']=self.fl(f,True)
        for nm,f in dict(pow=math.pow,atan2=math.atan2,fmod=math.fmod,hypot=math.hypot).items():
            self.py[nm]=self.fl(f,n=2); self.py[nm+'f']=self.fl(f,True,2)
    def fl(self,f,single=False,n=1):
        base=UC_ARM64_REG_S0 if single else UC_ARM64_REG_D0; c='<fI'[:2] if single else '<d'
        def run(e):
            a=[struct.unpack(c,e.uc.reg_read(base+i).to_bytes(4 if single else 8,'little'))[0] for i in range(n)]
            try: r=f(*a)
            except (ValueError,OverflowError): r=float('nan')
            e.uc.reg_write(UC_ARM64_REG_D0,int.from_bytes(struct.pack(c,r),'little')); return None
        return run
    def rd(self,a,n): return bytes(self.uc.mem_read(a,n))
    def s(self,a):
        out=b''
        while True:
            n=0x1000-(a&0xfff); b=self.rd(a,n); k=b.find(0)
            if k>=0: return out+b[:k]
            out+=b; a+=n
    def wr(self,a,b): self.uc.mem_write(a,bytes(b))
    def cstr(self,b): p=self.alloc(len(b)+1); self.wr(p,b+b'\0'); return p
    # memory
    def c_malloc(self,n):
        n=(max(n,1)+31)&~15; l=self.free[n]
        p=l.pop() if l else self.brk
        if p==self.brk: self.brk+=n
        self.sizes[p]=n; return p
    def c_calloc(self,a,b): p=self.c_malloc(a*b); self.wr(p,bytes(a*b)); return p
    def c__Znwm(self,n): return self.c_malloc(n)
    def c_free(self,p):
        n=self.sizes.pop(p,None)
        if n: self.free[n].append(p)
        return 0
    def c_realloc(self,p,n):
        q=self.c_malloc(n)
        if p: self.wr(q,self.rd(p,min(self.sizes.get(p,n),n))); self.c_free(p)
        return q
    def aligned(self,al,n): self.brk=(self.brk+al-1)&-al; p=self.brk; self.brk+=(n+31)&~15; self.sizes[p]=(n+31)&~15; return p
    def c_memalign(self,al,n): return self.aligned(al,n)
    def c_posix_memalign(self,pp,al,n): self.wr(pp,struct.pack('<Q',self.aligned(al,n))); return 0
    def c_memcpy(self,d,s,n):
        if n: self.wr(d,self.rd(s,n))
        return d
    c_memmove=c_memcpy
    def c___memcpy_chk(self,d,s,n): return self.c_memcpy(d,s,n)
    def c___memmove_chk(self,d,s,n): return self.c_memcpy(d,s,n)
    def c_memset(self,d,c,n):
        if n: self.wr(d,bytes([c&255])*n)
        return d
    def c_memcmp(self,a,b,n):
        x,y=(self.rd(a,n),self.rd(b,n)) if n else (b'',b''); return (x>y)-(x<y)
    def c_memchr(self,a,c,n): k=self.rd(a,n).find(c&255) if n else -1; return a+k if k>=0 else 0
    def c_strlen(self,a): return len(self.s(a))
    def c___strlen_chk(self,a): return len(self.s(a))
    def c_strcmp(self,a,b): x,y=self.s(a),self.s(b); return (x>y)-(x<y)
    def c_strncmp(self,a,b,n): x,y=self.s(a)[:n],self.s(b)[:n]; return (x>y)-(x<y)
    def c_strcpy(self,d,s): self.wr(d,self.s(s)+b'\0'); return d
    def c_strncpy(self,d,s,n): b=self.s(s)[:n]; self.wr(d,b+bytes(n-len(b))); return d
    def c_strlcpy(self,d,s,n): b=self.s(s); self.wr(d,b[:n-1]+b'\0'); return len(b)
    def c_strchr(self,a,c): k=(self.s(a)+b'\0').find(c&255); return a+k if k>=0 else 0
    def c_strrchr(self,a,c): k=(self.s(a)+b'\0').rfind(c&255); return a+k if k>=0 else 0
    def c_strstr(self,a,b): k=self.s(a).find(self.s(b)); return a+k if k>=0 else 0
    def c_strdup(self,a): b=self.s(a); p=self.c_malloc(len(b)+1); self.wr(p,b+b'\0'); return p
    def c_atoi(self,a):
        try: return int(self.s(a))
        except ValueError: return 0
    def c_getenv(self,a):
        if self.s(a)==b'GC_DONT_GC': return self.cstr(b'1')
        self.note('getenv',hex(a),self.s(a)[:60]); return 0
    def c_write(self,fd,b,n): self.note('write',hex(b),n,self.rd(b,min(n,300))); return n
    def note(self,*a):
        self.opened.append(a)
        if self.v and a[0] not in('getenv','printf') and len(self.opened)<160: print(('  [libc] '+' '.join(map(str,a)))[:200])
    # files
    def c_open(self,p):
        path=self.s(p); self.note('open',path)
        if path.endswith(b'global-metadata.dat'): self.fd+=1; self.files[self.fd]=[METADATA.read_bytes(),0]; return self.fd
        self.wr(self.errno,struct.pack('<I',2)); return M
    def st(self,buf,size): b=bytearray(128); struct.pack_into('<I',b,16,0o100644); struct.pack_into('<Q',b,48,size); struct.pack_into('<I',b,56,4096); self.wr(buf,b); return 0
    def c_fstat(self,fd,buf): return self.st(buf,len(self.files[fd][0])) if fd in self.files else M
    def c_stat(self,p,buf):
        path=self.s(p); self.note('stat',path)
        if path.endswith(b'global-metadata.dat'): return self.st(buf,METADATA.stat().st_size)
        self.wr(self.errno,struct.pack('<I',2)); return M
    c_lstat=c_stat
    def c_lseek(self,fd,o,w): f=self.files[fd]; f[1]=o if w==0 else f[1]+o if w==1 else len(f[0])+o; return f[1]
    def c_read(self,fd,b,n): f=self.files[fd]; d=f[0][f[1]:f[1]+n]; f[1]+=len(d); self.wr(b,d) if d else 0; return len(d)
    def c_pread(self,fd,b,n,o): d=self.files[fd][0][o:o+n]; self.wr(b,d); return len(d)
    def c_close(self,fd): return 0
    def c_dup(self,fd): self.fd+=1; self.files[self.fd]=list(self.files[fd]); return self.fd
    def c_mmap(self,a,n,pr,fl,fd,o):
        if fl&0x10:
            if pr&3: self.wr(a,bytes(n))
            return a
        p=self.maps; self.maps+=(n+0xffff)&~0xffff
        fd&=0xffffffff
        if fd in self.files: self.wr(p,self.files[fd][0][o:o+n]); self.note('mmap file',n)
        return p
    def c_fopen(self,p): self.note('fopen',self.s(p)); return 0
    # misc
    def c___errno(self): return self.errno
    def c_pthread_self(self): return self.uc.reg_read(UC_ARM64_REG_TPIDR_EL0)
    def c_pthread_equal(self,a,b): return int(a==b)
    def c_pthread_key_create(self,k): self.keys+=1; self.wr(k,struct.pack('<I',self.keys)); return 0
    def c_pthread_getspecific(self,k): return self.tls.get(k&0xffffffff,0)
    def c_pthread_setspecific(self,k,v): self.tls[k&0xffffffff]=v; return 0
    def c_pthread_getattr_np(self,t,a): return 0
    def c_pthread_attr_getstack(self,a,b,n): self.wr(b,struct.pack('<Q',STACK-0x800000)); self.wr(n,struct.pack('<Q',0x800000)); return 0
    # threads: one runs at a time; a thread that has to wait hands over to the next one
    REGS=[UC_ARM64_REG_X0+i for i in range(29)]+[UC_ARM64_REG_X29,UC_ARM64_REG_X30,UC_ARM64_REG_SP,UC_ARM64_REG_PC,UC_ARM64_REG_NZCV,UC_ARM64_REG_TPIDR_EL0]+[UC_ARM64_REG_Q0+i for i in range(32)]
    def save(self,ret=None):
        r=[self.uc.reg_read(k) for k in self.REGS]; r[32]=r[30]          # resume after the libc call
        if ret is not None: r[0]=ret&M
        return r
    def load(self,r):
        for k,v in zip(self.REGS,r): self.uc.reg_write(k,v)
    def c_pthread_create(self,t,a,f,arg):
        k=len(self.th); self.note('pthread_create',hex(f)); tp=TLS+0x1000+0x4000*k; top=STACK-0x800000-0x100000*(k-1)
        self.uc.mem_map(top-0x100000,0x100000); self.uc.mem_map(tp-0x1000,0x4000) if k>3 else None
        r=[0]*len(self.REGS); r[0]=arg; r[30]=TRAP+0xffe0; r[31]=top-0x100; r[32]=f; r[34]=tp
        self.th.append(dict(r=r,wait=None,tls={},id=1000+k)); self.wr(t,struct.pack('<Q',tp)); return 0
    def switch(self,ret,wait):
        """Block the running thread on 'wait' and continue another one; False when nobody else can run."""
        me=self.th[self.now]; order=[(self.now+i)%len(self.th) for i in range(1,len(self.th))]
        for k in order:
            if self.th[k]['wait'] is None:
                me['r']=self.save(ret); me['wait']=wait; self.now=k; self.tls=self.th[k]['tls']; self.load(self.th[k]['r']); return True
        return False
    def wake(self,addr,n=1<<30):
        c=0
        for h in self.th:
            if h['wait']==addr and c<n: h['wait']=None; c+=1
        return c
    def done(self): self.note('thread end',self.now); self.th[self.now]['wait']='dead'; me=self.now
    def c_syscall(self,nr,a,op,val,to):
        if nr==178: return self.th[self.now]['id']
        if nr!=98: self.note('syscall',nr); return M
        op&=127
        if op in (0,9):
            if struct.unpack('<I',self.rd(a,4))[0]!=val&0xffffffff: self.wr(self.errno,struct.pack('<I',11)); return M
            if self.switch(0,a): return None
            self.idle+=1
            if self.idle>1000: self.note('all threads wait'); print('DEADLOCK',self.back()); self.uc.emu_stop()
            self.wr(self.errno,struct.pack('<I',110)); return M if to else 0
        if op in (1,10): return self.wake(a,val)
        self.note('futex op',op); return 0
    def c_pthread_cond_wait(self,c,m): return None if self.switch(0,c) else 0
    def c_pthread_cond_timedwait(self,c,m,t): return None if self.switch(110,None) else 110
    def c_pthread_cond_signal(self,c): self.wake(c,1); return 0
    def c_pthread_cond_broadcast(self,c): self.wake(c); return 0
    def c_sem_wait(self,s): return None if self.switch(0,s) else 0
    def c_sem_post(self,s): self.wake(s,1); return 0
    def c_getpid(self): return 1000
    def c_getpagesize(self): return 4096
    def c_sysconf(self,k): return {39:4096,40:4096,96:1,97:1,98:0x10000,99:0x10000}.get(k,1)
    def c_getauxval(self,k): return 0
    def c_dladdr(self,a,i): return 0
    def c_dlopen(self,a): self.note('dlopen',a and self.s(a)); return 0
    def c_dlsym(self,h,a): self.note('dlsym',self.s(a)); return 0
    def c___system_property_get(self,a,b): self.wr(b,b'\0'); return 0
    def tick(self): self.clock+=1e-5; return self.clock
    def c_clock_gettime(self,k,p): t=self.tick(); self.wr(p,struct.pack('<QQ',int(t),int(t%1*1e9))); return 0
    def c_clock_getres(self,k,p): self.wr(p,struct.pack('<QQ',0,1)); return 0
    def c_gettimeofday(self,p,z): t=self.tick(); self.wr(p,struct.pack('<QQ',int(t),int(t%1*1e6))); return 0
    def c_time(self,p): t=int(self.tick()); self.wr(p,struct.pack('<Q',t)) if p else 0; return t
    def c_clock(self): return int(self.tick()*1e6)
    def c_abort(self): self.note('ABORT'); print('abort from',self.back()); self.uc.emu_stop(); return 0
    def c___android_log_print(self,p,t,f,a,b,c,d):
        q=self.alloc(2048); self.fmt(q,2048,f,[a,b,c,d]+[0]*9); print('log',self.s(t)[:40],self.s(q)[:400]); return 0
    def c_newlocale(self): return 1
    def c_uselocale(self): return 1
    def c_setlocale(self): return self.cstr(b'C')
    def c_snprintf(self,b,n,f,a,c,d): return self.fmt(b,n,f,[a,c,d]+[0]*8)
    def va(self,ap):
        st,gr,vr,go,vo=struct.unpack('<QQQii',self.rd(ap,32))
        while True:
            if go<0: a=gr+go; go+=8
            else: a=st; st+=8
            yield struct.unpack('<Q',self.rd(a,8))[0]
    def c_vsnprintf(self,b,n,f,ap): return self.fmt(b,n,f,self.va(ap))
    def c___vsnprintf_chk(self,b,n,fl,sz,f,ap): return self.fmt(b,n,f,self.va(ap))
    def c_vasprintf(self,pp,f,ap): p=self.c_malloc(4096); self.wr(pp,struct.pack('<Q',p)); return self.fmt(p,4096,f,self.va(ap))
    def c_sprintf(self,b,f,a,c,d,g): return self.fmt(b,1<<20,f,[a,c,d,g])
    def c_readlink(self,p,b,n): self.note('readlink',self.s(p)); return M
    def fmt(self,b,n,f,args):
        import re
        f=self.s(f); it=iter(args)
        def one(m):
            k=m[0][-1:]
            if k==b'%': return b'%'
            v=next(it)
            if k==b's': return self.s(v)
            if k in b'diuxXc': return (b'%'+re.sub(rb'[lhzj]',b'',m[0][1:])) % (v if k!=b'd' or v<2**63 else v-2**64)
            if k==b'p': return hex(v).encode()
            return b'?'
        out=re.sub(rb'%[-+ #0]*\d*(?:\.\d+)?[lhzj]*[a-zA-Z%]',one,f); self.note('printf',f,out)
        if n: self.wr(b,out[:n-1]+b'\0')
        return len(out)
    def jump(self,addr): self.uc.reg_write(UC_ARM64_REG_PC,addr)
    def c_pthread_once(self,o,f):
        if self.rd(o,4)==bytes(4): self.wr(o,b'\2\0\0\0'); self.jump(f); return None
        return 0
    def c_dl_iterate_phdr(self,cb,data):
        d=self.d; ph,=struct.unpack_from('<Q',d,32); n,=struct.unpack_from('<H',d,56); p=self.alloc(64+56*n); self.wr(p+64,d[ph:ph+56*n])
        self.wr(p,struct.pack('<QQQHxxxxxxQQQQ',0,self.cstr(b'libil2cpp.so'),p+64,n,1,0,0,0)[:64]); self.uc.reg_write(UC_ARM64_REG_X0,p); self.uc.reg_write(UC_ARM64_REG_X0+1,64); self.uc.reg_write(UC_ARM64_REG_X0+2,data); self.jump(cb); return None
    def c_bsearch(self,key,base,n,w,cmp):
        lo,hi=0,n
        while lo<hi:
            k=(lo+hi)//2; r=self.nested(cmp,key,base+k*w)&0xffffffff
            if r==0: return base+k*w
            if r>>31: hi=k
            else: lo=k+1
        return 0
    def nested(self,f,*args):
        """Call emulated code from inside a libc call."""
        uc=self.uc; keep=[uc.reg_read(k) for k in self.REGS]
        for i,a in enumerate(args): uc.reg_write(UC_ARM64_REG_X0+i,a&M)
        uc.reg_write(UC_ARM64_REG_SP,(keep[31]-0x200)&~15); uc.reg_write(UC_ARM64_REG_X30,TRAP+0xffd0)
        uc.emu_start(f,TRAP+0xffd0); r=uc.reg_read(UC_ARM64_REG_X0); self.load(keep); return r
    def back(self):
        fp=self.uc.reg_read(UC_ARM64_REG_X30); sp=self.uc.reg_read(UC_ARM64_REG_SP); out=[fp]
        for v,in struct.iter_unpack('<Q',self.rd(sp,0x600)):
            if code_range()[0]<=v<code_range()[1] and v%4==0 and (struct.unpack('<I',self.rd(v-4,4))[0]>>26)==0x25: out.append(v)
        return [hex(a) for a in out[:24]]
    def go(self,addr,*args,limit=0,seconds=60):
        import threading; hit=[]
        w=threading.Timer(seconds,lambda:(hit.append(1),self.uc.emu_stop())); w.start()
        try:
            r=self.call(addr,*args,count=limit); w.cancel()
            if hit: print('TIME LIMIT pc',hex(self.uc.reg_read(UC_ARM64_REG_PC)),'back',self.back(),'x',[hex(self.x(i)) for i in range(8)]); return None
        except UcError as x:
            w.cancel(); pc=self.uc.reg_read(UC_ARM64_REG_PC); print('STOP',x,'pc',hex(pc),'fault',getattr(self,'fault',None),'back',self.back()); return None
        return r


def unpack():
    """Let the library's start code unpack itself and save the result, relocated for address 0."""
    base = 0x1000000000
    vm = Libc(library=UNPACKED_FROM, base=base)
    vm.back = lambda: []
    before = vm.rd(base, vm.size)
    if vm.go(base + vm.dyn[DT_INIT], seconds=200) is None:
        raise RuntimeError("the start code did not finish")
    words = np.frombuffer(vm.rd(base, vm.size), np.uint64).copy()
    rela = np.frombuffer(before[vm.dyn[7]:vm.dyn[7] + vm.dyn[8]], dtype=[("o", "<u8"), ("t", "<u4"), ("s", "<u4"), ("a", "<i8")])
    rela = rela[(rela["t"] == 1027) & (rela["o"] % 8 == 0)]
    at = (rela["o"] // 8).astype(np.int64)
    words[at] -= np.where(words[at] == (rela["a"] + base).astype(np.uint64), np.uint64(base), np.uint64(0))
    IMAGE.write_bytes(words.tobytes())


class Game(Libc):
    def __init__(self, verbose=False):
        if not IMAGE.exists():
            unpack()
        super().__init__(verbose, image=IMAGE)
        self.uc.hook_add(UC_HOOK_MEM_UNMAPPED, lambda uc, t, ad, s, v, _: setattr(self, "fault", hex(ad)) or False)
        for k in range(self.dyn[DT_INIT_ARRAYSZ] // 8):
            entry = self.u64(self.dyn[DT_INIT_ARRAY] + 8 * k)
            if entry:
                self.go(entry)
        from aov.native.build import places
        self.api, api_table, api_insert = {}, places()["api_table"], places()["api_insert"]

        def insert(uc, *_):
            name, address = struct.unpack("<QQ", self.rd(self.x(1), 16))
            self.api[self.s(name).decode("latin1")] = address
            uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_X30))
        hook = self.uc.hook_add(UC_HOOK_CODE, insert, begin=api_insert, end=api_insert)
        self.go(api_table)
        self.uc.hook_del(hook)
        self.il2cpp("set_data_dir", b"/data/il2cpp")
        if self.il2cpp("init", b"IL2CPP Root Domain") != 1:
            raise RuntimeError("il2cpp_init failed")

    def u64(self, address):
        return struct.unpack("<Q", self.rd(address, 8))[0]

    def il2cpp(self, name, *args):
        """Call il2cpp_<name>; bytes become C strings."""
        return self.go(self.api["il2cpp_" + name], *(self.cstr(a) if isinstance(a, bytes) else a for a in args))

    @functools.cached_property
    def images(self):
        count = self.alloc(8)
        first = self.il2cpp("domain_get_assemblies", self.il2cpp("domain_get"), count)
        return [self.il2cpp("assembly_get_image", self.u64(first + 8 * i)) for i in range(self.u64(count))]

    @functools.lru_cache(maxsize=None)
    def cls(self, full_name):
        """Class pointer of "Namespace.Name"."""
        space, _, name = full_name.rpartition(".")
        return next((k for image in self.images if (k := self.il2cpp("class_from_name", image, space.encode(), name.encode()))), None)

    def new(self, full_name):
        """An object of the class, constructor not run."""
        return self.il2cpp("object_new", self.cls(full_name))


def main():
    started = time.time()
    vm = Game()
    print(f"game runtime started in {time.time() - started:.1f} s, {len(vm.api)} API functions, {len(vm.images)} assemblies")
    rng, seed, same = vm.new("NucleusDrive.Logic.LFrameRandom"), 12345, 0
    from aov.native.battle import names
    reset, = names()[2]["LFrameRandom::ResetSeed"]
    draw = names()[2]["LFrameRandom::Random"][0]
    vm.go(reset, rng, seed, 0)
    for _ in range(1000):
        seed = (seed * 0x472e396d + 0x3039) & 0xffffffff
        same += vm.go(draw, rng, 10000, 0) & 0xffffffff == (seed >> 16) % 10000
    print(f"LFrameRandom.Random equals our formula {same} / 1000 times")


if __name__ == "__main__":
    main()
