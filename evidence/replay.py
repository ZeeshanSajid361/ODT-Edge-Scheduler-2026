import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import run_all_experiments as r,statistics as st,bisect,json,csv
times=list(map(float,open('arrivals.txt')))
orig=r.cum_gen
r.cum_gen=lambda p,t:bisect.bisect_right(times,t) if p=='sensor' else orig(p,t)
cost=r.ModelCost(.0016082692060327558,1.1145226516459407e-9)
control=r.controller_arms('steady')
cols=['median_loss_pct','sync_busy_pct','J','cpu_violation_frac']
data={}
def run(a):
 return [r.run_episode(a,p,r.make_lives(i,k=1 if p=='sensor' else 5),cost) for i in range(1,11)]
def vals(v,k):return [e[k] for e in v]
def med(v,k):return st.median(vals(v,k))
f=csv.writer(open('intervals.csv','w',newline=''))
f.writerow(['profile','arm','metric','median','low','high','delta_proposed_vs_arm','delta_calibrated_vs_arm'])
for p in ['steady','burst','ramp','sensor']:
 r.RHO_MAX=.1
 control=r.controller_arms(p if p!='sensor' else 'steady')
 arms={str(x):run(r.arm(str(x),'static',static=x)) for x in [1,2.5,5,30,.05,.1,.25,.5]}
 best=min(arms,key=lambda x:med(arms[x],'J'))
 for name,a in zip(['B3','B4','v1','raw','v2','P','C'],control):
  if p!='sensor' or name in ['P','C']:arms[name]=run(a)
 print(p,best,len(times))
 for name,v in arms.items():
  if name in [best,'1','P','C']:print(name,*[round(med(v,k),4) for k in cols])
  for k in cols[:3]:
   y=vals(v,k)
   f.writerow([p,name,k,st.median(y),*r.boot_ci_median(y),*[r.cliffs_delta(vals(arms[n],k),y) for n in ['P','C']]])
 if p!='sensor':
  for b in [.1,.05,.01,.005]:
   r.RHO_MAX=b
   v=arms['budget'+str(b)]=run(control[5])
   print(b,*[round(med(v,k),4) for k in cols])
 data[p]=arms
json.dump(data,open('episodes.json','w'))
