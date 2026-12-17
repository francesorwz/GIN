"""GIN 2. Monitora o PID local da bancada e encerra com ele."""
import csv,ctypes as c,datetime,os,sys,time
from pathlib import Path
from ctypes import wintypes as w
home=Path(__file__).resolve().parent
test=sys.argv[1:] == ['--teste']
pid=os.getpid() if test else int(sys.argv[1])
suffix=f'{pid}-{int(time.time())}.csv'
k=c.WinDLL('kernel32',use_last_error=True)
k.OpenProcess.restype=w.HANDLE
k.OpenProcess.argtypes=[w.DWORD,w.BOOL,w.DWORD]
h=k.OpenProcess(0x100410,False,pid)
if not h:raise c.WinError(c.get_last_error())
b=c.create_unicode_buffer(32768)
n=w.DWORD(len(b))
if not k.QueryFullProcessImageNameW(w.HANDLE(h),0,b,c.byref(n)): raise c.WinError(c.get_last_error())
if not test and Path(b.value).resolve()!=(home/'vodka.exe').resolve():raise RuntimeError('PID fora do GIN 2')
class PdhValue(c.Structure):
 _fields_=[('status',w.DWORD),('data',c.c_double)]
p=c.WinDLL('pdh')
q=w.HANDLE()
counters={}
specs=[
 ('Leitura discos sistema MiB/s',r'\PhysicalDisk(_Total)\Disk Read Bytes/sec',1048576),
 ('Escrita discos sistema MiB/s',r'\PhysicalDisk(_Total)\Disk Write Bytes/sec',1048576),
 ('Fila discos sistema',r'\PhysicalDisk(_Total)\Avg. Disk Queue Length',1),
 ('Paginas lidas sistema/s',r'\Memory\Pages Input/sec',1),
 ('Leituras paginacao sistema/s',r'\Memory\Page Reads/sec',1)]
# As letras identificam volumes, sem presumir números fixos de disco físico.
for volume in 'CDE':
 specs.extend([
  (volume+' leitura MiB/s',fr'\LogicalDisk({volume}:)\Disk Read Bytes/sec',1048576),
  (volume+' fila',fr'\LogicalDisk({volume}:)\Avg. Disk Queue Length',1),
  (volume+' leitura ms',fr'\LogicalDisk({volume}:)\Avg. Disk sec/Read',.001)])
if not p.PdhOpenQueryW(None,0,c.byref(q)):
 for label,counter,factor in specs:
  a=w.HANDLE()
  if p.PdhAddEnglishCounterW(q,c.c_wchar_p(counter),0,c.byref(a)):a=None
  counters[label]=(a,factor)
 p.PdhCollectQueryData(q)
else:
 counters={label:(None,1) for label,_,_ in specs}
def perf():
 if not q or p.PdhCollectQueryData(q):
  yield from ('',)*len(counters)
  return
 for a,factor in counters.values():
  v=PdhValue()
  yield round(v.data/factor,2) if a and not p.PdhGetFormattedCounterValue(a,0x200,None,c.byref(v)) and v.status in (0,1) else ''
# Uma conexão à NVML por sessão. Ausência de contador deixa o valor em branco.
class Util(c.Structure):
 _fields_=[('gpu',c.c_uint),('memory',c.c_uint)]
class Mem(c.Structure):
 _fields_=[('total',c.c_ulonglong),('free',c.c_ulonglong),('used',c.c_ulonglong)]
dev=c.c_void_p()
lib=None
try:
 lib=c.CDLL(str(Path(os.environ['SystemRoot'])/'System32/nvml.dll'))
 if lib.nvmlInit_v2()==0:
  count=c.c_uint()
  if lib.nvmlDeviceGetCount_v2(c.byref(count))==0:
   for i in range(count.value):
    card=c.c_void_p();name=c.create_string_buffer(128)
    if lib.nvmlDeviceGetHandleByIndex_v2(i,c.byref(card))==0 and lib.nvmlDeviceGetName(card,name,len(name))==0:
     dev=card
     break
except (AttributeError,OSError):pass
def gpu():
 vals=['','']
 if dev:
  try:
   u=Util();v=Mem()
   if lib.nvmlDeviceGetUtilizationRates(dev,c.byref(u))==0:vals[0]=u.gpu
   if lib.nvmlDeviceGetMemoryInfo(dev,c.byref(v))==0:vals[1]=v.used>>20
  except (OSError,AttributeError):pass
 return vals
f=sys.stdout if test else (home/f'metricas-{suffix}').open('x',newline='',encoding='utf-8-sig')
writer=csv.writer(f,delimiter=';')
writer.writerow(['Data','CPU pct','RAM processo MiB','Commit processo MiB','RAM livre MiB','Commit sistema MiB','Faltas paginas acumuladas','Leitura processo MiB','Escrita processo MiB','GPU global pct','VRAM global MiB',*counters])
try:
 import psutil
 process=psutil.Process(pid)
except ImportError:
 process=None
threads=None if test or not process else (home/f'threads-{suffix}').open('x',encoding='utf8',buffering=65536)
if threads:threads.write('hora;tid;cpu_ms_acumulados\n')
def marks():
 import winsound
 user=c.windll.user32
 user.GetForegroundWindow.restype=w.HWND
 def beep(freq,duration):
  try:winsound.Beep(freq,duration)
  except (OSError,RuntimeError):pass
 def held(key):return bool(user.GetAsyncKeyState(key)&0x8000)
 prev=set()
 owner=w.DWORD()
 timer=None
 until=0
 with (home/f'marcas-{suffix}').open('x',encoding='utf8') as out:
  def mark(n,extra=''):
   out.write(f'{time.time()},{n}{extra}\n')
   out.flush()
  while k.WaitForSingleObject(w.HANDLE(h),80)==258:
   chord=held(17) and held(18)
   if not (chord or until or timer is not None):
    prev.clear()
    continue
   owner.value=0
   user.GetWindowThreadProcessId(w.HWND(user.GetForegroundWindow()),c.byref(owner))
   if owner.value!=pid:
    if until:
     mark(0)
     until=0
    if timer is not None:
     mark(12)
     timer=None
    prev.clear()
    continue
   now=time.monotonic()
   if until and now>=until:
    until=0
    beep(620,140)
   if not chord:
    prev.clear()
    continue
   keys={i for i in range(10) if held(48+i)}
   if held(ord('T')):keys.add(13)
   if held(ord('I')):keys.add(14)
   for n in sorted(keys-prev):
    now=time.monotonic()
    if n==0:
     if timer is None:
      timer=now
      mark(10)
      beep(1350,100)
     else:
      mark(11,f',{now-timer:.6f}')
      timer=None
      beep(480,100)
     continue
    route=n<=6 or n==14
    if route and until:continue
    if route:until=now+120
    mark(n)
    beep(1100 if route else 850,60)
   prev=keys
if not test:
 import threading
 threading.Thread(target=marks,daemon=True).start()
logical=os.cpu_count() or 8
last=t0=None
i=0
while True:
 x=(c.c_ulonglong*6)();a=(c.c_ulonglong*8)();a[0]=64;k.GlobalMemoryStatusEx(c.byref(a))
 m=(c.c_ulonglong*10)();m[0]=80;t=(c.c_ulonglong*4)()
 if not k.GetProcessIoCounters(w.HANDLE(h),c.byref(x)) or not c.windll.psapi.GetProcessMemoryInfo(w.HANDLE(h),c.byref(m),80) or not k.GetProcessTimes(w.HANDLE(h),*[c.byref(t,j*8) for j in range(4)]) or t[1]:break
 cpu=(t[2]+t[3])/1e7;now=time.monotonic()
 stamp=datetime.datetime.now().isoformat()
 writer.writerow([stamp,round((cpu-last)*100/logical/(now-t0),2) if t0 else '',m[2]>>20,m[9]>>20,a[2]>>20,(a[3]-a[4])>>20,m[0]>>32,x[3]>>20,x[4]>>20,*gpu(),*perf()])
 if i%3==0:f.flush()
 if threads:
  try:
   threads.write(''.join(f'{stamp};{th.id};{(th.user_time+th.system_time)*1000:.1f}\n' for th in process.threads()))
   if i%3==0:threads.flush()
  except psutil.Error:pass
 i+=1
 if test and i>=2:break
 t0=now;last=cpu
 if test:time.sleep(2)
 else:
  # Retorna assim que o jogo termina.
  if k.WaitForSingleObject(w.HANDLE(h),3000)!=258:break
if lib:
 try:lib.nvmlShutdown()
 except (AttributeError,OSError):pass
if q:p.PdhCloseQuery(q)
k.CloseHandle(w.HANDLE(h))
if threads:threads.close()
if not test:f.close()
