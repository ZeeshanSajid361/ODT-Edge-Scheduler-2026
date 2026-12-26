import subprocess as sp,os,time,tempfile,json,sys,pathlib
def spawn(file,state):
 return sp.Popen([sys.executable,str(pathlib.Path(__file__).resolve().parent.parent / file)],env=dict(os.environ,STATE_FILE=str(state),SYNC_FILE=str(rep),PROFILE='steady'),stdout=sp.DEVNULL)
def last(f):
 try:return json.loads(f.read_bytes().splitlines()[-1])['seq']
 except:return 0
for i in range(5):
 with tempfile.TemporaryDirectory() as d:
  src=pathlib.Path(d)/'journal';rep=src.with_name('replica')
  a=spawn('app_fixed.py',src);b=spawn('adaptive_sync_fixed.py',src)
  time.sleep(3+.09*i)
  b.kill();b.wait()
  n=last(rep);assert n
  t=time.perf_counter();a.kill();a.wait()
  c=spawn('app_fixed.py',rep)
  while time.perf_counter()-t<5 and last(rep)<=n:time.sleep(.001)
  dt=time.perf_counter()-t
  c.kill();c.wait()
  print(i,n,last(src),last(rep),round(dt*1000,2),last(rep)>n and dt<=5,flush=True)
