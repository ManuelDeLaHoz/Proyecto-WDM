"""Planificación FTTH-PON offline. Rutas físicas aproximadas, no inventario de operador."""
from pathlib import Path
import csv,json,math
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import cKDTree
from sklearn.cluster import MiniBatchKMeans
import networkx as nx
BASE=Path(__file__).resolve().parent
RATE=9.95328
LOSSES={16:13.7,32:17.,64:20.5}
CLASSES={'N1':(14.,29.),'N2':(16.,31.),'E1':(18.,33.),'E2':(20.,35.)}

def read_csv(path):
 with open(path,encoding='utf-8',newline='') as f:return list(csv.DictReader(f))

class Data:
 def __init__(self):
  a=np.load(BASE/'data/red.npz');self.xy=a['xy'];self.uv=a['uv'];self.length=a['length'];self.polygon=a['polygon'];self.osm_ids=a['osm_ids'];n=len(self.xy)
  u,v=self.uv.T;w=self.length
  self.graph=coo_matrix((np.r_[w,w],(np.r_[u,v],np.r_[v,u])),shape=(n,n)).tocsr(); self.tree=cKDTree(self.xy)
  self.edgeid={tuple(map(int,e)):i for i,e in enumerate(self.uv)}
  self.buildings=read_csv(BASE/'data/edificios.csv'); self.original_count=len(self.buildings); self.buildings+=read_csv(BASE/'data/ampliacion.csv'); self.supplement=np.arange(len(self.buildings))>=self.original_count; self.estimated=np.array([b['kind']=='estimación vial' for b in self.buildings],bool);self.poles=read_csv(BASE/'data/postes.csv');self.meta=json.loads((BASE/'data/meta.json').read_text(encoding='utf-8'))
  self.bxy=np.array([[float(b['x']),float(b['y'])] for b in self.buildings]);self.bnode=np.array([int(b['node']) for b in self.buildings]);self.bdrop=np.array([float(b['drop_m']) for b in self.buildings]);self.bunits=np.array([int(b['units']) for b in self.buildings]);self.explicit=np.array([int(b['explicit']) for b in self.buildings],bool)
  self.pxy=np.array([[float(p['x']),float(p['y'])] for p in self.poles]);self.pnode=np.array([int(p['node']) for p in self.poles]);self.poffset=np.array([float(p['offset_m']) for p in self.poles])
 def demand(self,unknown,pct=100,*,quantity=None,seed=42,center=None,supplement=False):
  eligible=np.where(((self.explicit | bool(unknown)) & ~self.supplement) | (self.supplement & bool(supplement)))[0]; units=np.repeat(eligible,self.bunits[eligible]); rng=np.random.default_rng(seed)
  n=max(1,math.ceil(len(units)*pct/100)) if quantity is None else int(quantity)
  if not 1<=n<=len(units):raise ValueError('Cantidad de demanda fuera de rango.')
  if n==len(units):return np.sort(units)
  if center is None:
   rng.shuffle(units);return np.sort(units[:n])
  # Weighted sampling without replacement; each unit retains its original coordinates.
  dist=np.linalg.norm(self.bxy[units]-np.asarray(center),axis=1)
  weights=np.exp(-dist/1500)+.02; selected=rng.choice(len(units),size=n,replace=False,p=weights/weights.sum());return np.sort(units[selected])
 def closest(self,x,y):return int(self.tree.query([x,y])[1])

def optical(length,ratio,cls,alpha=.35,connectors=2,splices=4,margin=3.):
 low,high=CLASSES[cls];fiber=np.asarray(length)*alpha/1000;physical=fiber+LOSSES[ratio]+connectors*.5+splices*.1;design=physical+margin
 return physical,design,high-design,(physical>=low)&(design<=high)&(np.asarray(length)<=20000)

def optimize_olt(d,units,log):
 # Candidate sites represent road locations, not verified central offices.
 points=d.bxy[units]; k=min(12,len(np.unique(d.bnode[units])))
 model=MiniBatchKMeans(n_clusters=k,random_state=42,n_init=3,batch_size=512).fit(points)
 candidates=np.unique(d.tree.query(np.vstack([model.cluster_centers_,points.mean(axis=0)]))[1]); best=None; records=[]
 for node in candidates:
  dist=dijkstra(d.graph,indices=int(node))[d.bnode[units]]+d.bdrop[units]; reachable=np.isfinite(dist)&(d.bdrop[units]<=120); count=int(reachable.sum()); mean=float(dist[reachable].mean()) if count else float('inf'); records.append((int(node),count,mean))
  score=(-count,mean)
  if best is None or score<best[0]:best=(score,int(node))
 log(f'OLT: {len(records)} candidatos evaluados por alcance vial y distancia media ponderada.');return best[1],records

def trace(pred,target,source,edgeid):
 result=[]; node=int(target);source=int(source)
 while node!=source:
  p=int(pred[node]);
  if p<0:return []
  result.append(edgeid[tuple(sorted((node,p)))]);node=p
 return result

def make_candidates(d,units,ports,ratio,olt,log):
 # One splitter per candidate support; exclude far off-road poles and duplicate nodes only for new support.
 existing=[dict(id='OSM '+p['id'],node=int(p['node']),x=float(p['x']),y=float(p['y']),off=float(p['offset_m']),new=False) for p in d.poles if float(p['offset_m'])<=80 and int(p['node'])!=olt]
 n=min(max(1,math.ceil(len(units)/ratio)),ports,512,len(np.unique(d.bnode[units])))
 model=MiniBatchKMeans(n_clusters=n,random_state=42,n_init=3,batch_size=1024,max_iter=100).fit(d.bxy[units]); centers=model.cluster_centers_; labels=model.predict(d.bxy[units]);
 occupied={c['node'] for c in existing}|{olt}; new=[]
 for i,center in enumerate(centers):
  for node in np.atleast_1d(d.tree.query(center,k=min(16,len(d.xy)))[1]):
   node=int(node)
   if node not in occupied:
    occupied.add(node);x,y=d.xy[node];new.append(dict(id=f'Nuevo {i+1}',node=node,x=float(x),y=float(y),off=0.,new=True));break
 log(f'K-Means inicial: {n} grupos. Candidatos: {len(existing)} postes OSM y {len(new)} nuevos soportes.');return existing+new,len(existing),centers,labels

def solve_pair(d,units,olt,ratio,ports,cls,log=lambda s:None,alpha=.35,margin=3.):
 units=np.asarray(units);nb=len(units);bn=d.bnode[units];drop=d.bdrop[units]; ux=d.bxy[units];
 fd,fp=dijkstra(d.graph,indices=olt,return_predecessors=True)
 candidates,ne,centers,labels=make_candidates(d,units,ports,ratio,olt,log)
 nc=len(candidates); nodes=np.array([c['node'] for c in candidates],int); offsets=np.array([c['off'] for c in candidates]);
 # Store route distances per unique demand road node, plus candidate-to-candidate distances for Prim.
 unique,inv=np.unique(bn,return_inverse=True); D=np.empty((nc,len(unique)),np.float32); C=np.empty((nc,nc),np.float32)
 for i in range(0,nc,16):
  block=dijkstra(d.graph,indices=nodes[i:i+16]);D[i:i+len(block)]=block[:,unique];C[i:i+len(block)]=block[:,nodes]
 feeder=fd[nodes]+offsets; dist=D[:,inv]+offsets[:,None]+drop[None,:]; total=dist+feeder[:,None];
 _,_,_,ok=optical(total,ratio,cls,alpha=alpha,margin=margin); route=np.isfinite(total)&(drop[None,:]<=120);ok &=route
 # Use same demand, OLT and limits in both comparisons.
 def solve(limit,name):
  log('Asignando '+name+'…'); active=np.zeros(limit,bool); assignment=np.full(nb,-1,int); available=np.ones(nb,bool); remaining=ports
  group_ids=np.argsort(-np.bincount(labels,minlength=len(centers)),kind='stable')
  # Prioritise a cluster's own users; each selected support gets <= ratio, filling spare capacity with nearby feasible users.
  for g in group_ids:
   if remaining<=0 or not available.any() or not limit:break
   ix=np.flatnonzero(available&(labels==g));
   if not len(ix):continue
   valid=ok[:limit,ix]&(~active[:,None]); counts=valid.sum(axis=1); counts=np.minimum(counts,ratio)
   if not counts.max():continue
   # distance to this group's centre; actual network distance to group members is the tie breaker.
   cost=np.divide(np.where(valid,dist[:limit,ix],0).sum(axis=1),np.maximum(valid.sum(axis=1),1)); cost+=np.array([150 if c['new'] else 0 for c in candidates[:limit]])
   selected=int(np.lexsort((cost,-counts))[0]);
   eligible=ix[valid[selected]]; chosen=eligible[np.argsort(dist[selected,eligible],kind='stable')[:ratio]]
   # Do not consume demand from other groups until local assignment has been made.
   assignment[chosen]=selected;available[chosen]=False;active[selected]=True;remaining-=1
  # Fill spare capacity in active splitters with nearest feasible unserved demand.
  for s in np.flatnonzero(active):
   free=ratio-int((assignment==s).sum());ix=np.flatnonzero(available&ok[s]);chosen=ix[np.argsort(dist[s,ix],kind='stable')[:free]];assignment[chosen]=s;available[chosen]=False
  # Use spare ports to address unserved demand. Chunk scanning by unserved set, deterministic.
  while remaining>0 and available.any() and limit:
   ix=np.flatnonzero(available); valid=ok[:limit,ix]&(~active[:,None]);counts=np.minimum(valid.sum(axis=1),ratio)
   if not counts.max():break
   # Prefer a support with many serviceable units near it; count first, distance second.
   nearest=np.where(valid,dist[:limit,ix],np.inf); m=min(ratio,len(ix)); close=np.partition(nearest,m-1,axis=1)[:,:m];cost=np.where(np.isfinite(close),close,0).sum(axis=1)/np.maximum(counts,1);cost+=np.array([150 if c['new'] else 0 for c in candidates[:limit]])
   s=int(np.lexsort((cost,-counts))[0]);elig=ix[valid[s]];chosen=elig[np.argsort(dist[s,elig],kind='stable')[:ratio]];assignment[chosen]=s;available[chosen]=False;active[s]=True;remaining-=1
  served=assignment>=0; reach=route[:limit].any(axis=0);opt=ok[:limit].any(axis=0); physical_possible=(np.isfinite(total[:limit])&(drop[None,:]<=120)&(total[:limit]<=20000)).any(axis=0)
  # Distinguish no route, excessive loss / lower class limit, distance, and capacity/heuristic.
  reason=np.full(nb,'Capacidad / asignación',object);reason[~reach]='Sin ruta / acceso >120 m';reason[reach&~physical_possible]='Distancia >20 km';reason[physical_possible&~opt]='Power budget';
  # Separate insufficient optical power from too little path attenuation.
  pp,dd,_,_=optical(total[:limit],ratio,cls,alpha=alpha,margin=margin); possible=route[:limit]&(total[:limit]<=20000); low,high=CLASSES[cls]
  high_fail=(possible&(dd>high)).any(axis=0);low_fail=(possible&(pp<low)).any(axis=0);fail=physical_possible&~opt
  reason[fail&high_fail&~low_fail]='Power budget: falta potencia';reason[fail&low_fail&~high_fail]='Power budget: pérdida mínima';reason[served]='Atendida'
  # Power failure only if every reachable candidate fails power (at <=20km); this is within the candidate set, not global impossibility.
  physical=np.full(nb,np.nan); design=np.full(nb,np.nan); marg=np.full(nb,np.nan); length=np.full(nb,np.nan); rate=np.full(nb,np.nan)
  used=np.flatnonzero(active); edge_feeder=np.zeros(len(d.uv),np.int32);edge_distribution=np.zeros_like(edge_feeder);edge_direct=np.zeros_like(edge_feeder); clusters=[];drop_sum=float(drop[served].sum());pole_access=0.
  for s in used:
   ix=np.flatnonzero(assignment==s); n=len(ix); c=candidates[s]; node=c['node']; l=total[s,ix].astype(float);p,z,ma,_=optical(l,ratio,cls,alpha=alpha,margin=margin);length[ix]=l;physical[ix]=p;design[ix]=z;marg[ix]=ma;rate[ix]=RATE/n
   for e in trace(fp,node,olt,d.edgeid):edge_feeder[e]+=1
   _,pred=dijkstra(d.graph,indices=node,return_predecessors=True)
   for target,count in zip(*np.unique(bn[ix],return_counts=True)):
    for e in trace(pred,target,node,d.edgeid):edge_distribution[e]+=int(count)
   pole_access+=c['off']*(n+1)
   clusters.append(dict(index=int(s),id=c['id'],new=c['new'],node=node,users=n,capacity=ratio,free=ratio-n,occupancy=n/ratio*100,gbps=RATE/n,feeder_km=float(feeder[s]/1000),max_km=float(l.max()/1000),min_margin=float(ma.min())))
  for target,count in zip(*np.unique(bn[served],return_counts=True)):
   for e in trace(fp,target,olt,d.edgeid):edge_direct[e]+=int(count)
  fibers=edge_feeder+edge_distribution; corridors=float(d.length[fibers>0].sum()/1000); direct=float((d.length@edge_direct+drop_sum)/1000); pon=float((d.length@fibers+drop_sum+pole_access)/1000)
  # Prim comparison for feeder corridor only. It is not assumed to be an optical serial chain.
  prim_km=None
  if len(used):
   metric=nx.Graph();metric.add_node(-1)
   for s in used:
    metric.add_edge(-1,int(s),weight=float(feeder[s]))
   for i,s in enumerate(used):
    for t in used[i+1:]:
     w=float(C[s,t]+offsets[s]+offsets[t]);
     if math.isfinite(w):metric.add_edge(int(s),int(t),weight=w)
   mst=nx.minimum_spanning_tree(metric,algorithm='prim');pe=set();pp={}
   for a,b in mst.edges():
    if a==-1:a,b=b,a
    if b==-1:pe.update(trace(fp,nodes[a],olt,d.edgeid));continue
    if a not in pp:pp[a]=dijkstra(d.graph,indices=nodes[a],return_predecessors=True)[1]
    pe.update(trace(pp[a],nodes[b],nodes[a],d.edgeid))
   prim_km=float(d.length[list(pe)].sum()/1000) if pe else 0.
  # Best candidate diagnostic for unserved units (closest optical path among all route candidates).
  best_len=np.full(nb,np.nan)
  if limit:
   mins=np.min(np.where(route[:limit],total[:limit],np.inf),axis=0);best_len[np.isfinite(mins)]=mins[np.isfinite(mins)]
  reasons={str(r):int((reason==r).sum()) for r in np.unique(reason)}
  return dict(name=name,assignment=assignment,reason=reason,served=served,physical=physical,design=design,margin=marg,length=length,rate=rate,best_len=best_len,clusters=clusters,used=used,edge_feeder=edge_feeder,edge_distribution=edge_distribution,edge_direct=edge_direct,summary=dict(total=nb,served=int(served.sum()),unserved=int((~served).sum()),coverage=float(served.mean()*100),ports=len(used),ports_limit=ports,new=int(sum(candidates[s]['new'] for s in used)),existing=int(sum(not candidates[s]['new'] for s in used)),free=int(len(used)*ratio-served.sum()),corridor_km=corridors,shared_km=float(d.length[fibers>1].sum()/1000),feeder_corridor_km=float(d.length[edge_feeder>0].sum()/1000),prim_reference_km=prim_km,pon_fiber_km=pon,direct_fiber_km=direct,saving_pct=(direct-pon)/direct*100 if direct else 0.,direct_corridor_km=float(d.length[edge_direct>0].sum()/1000),max_km=float(np.nanmax(length)/1000) if served.any() else None,worst_margin=float(np.nanmin(marg)) if served.any() else None,reasons=reasons))
 a=solve(ne,'Solo postes OSM');b=solve(nc,'OSM + soportes nuevos');return dict(units=units,olt=olt,ratio=ratio,ports=ports,cls=cls,alpha=alpha,engineering_margin=margin,candidates=candidates,existing_count=ne,a=a,b=b)

def export(d,result,folder):
 folder=Path(folder);folder.mkdir(parents=True,exist_ok=True);units=result['units']
 def save(name,rows):
  if not rows:return
  with (folder/name).open('w',encoding='utf-8-sig',newline='') as f:
   w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
 for tag in ('a','b'):
  s=result[tag];rows=[]
  for i,b in enumerate(units):
   c=int(s['assignment'][i]);building=d.buildings[b]
   rows.append(dict(unidad=i+1,osm_id=building['id'],tipo=building['kind'],fuente_unidades=building['unit_source'],lat=building['lat'],lon=building['lon'],estado=s['reason'][i],splitter=result['candidates'][c]['id'] if c>=0 else '',distancia_km=round(float(s['length'][i])/1000,3) if c>=0 else '',perdida_fisica_db=round(float(s['physical'][i]),3) if c>=0 else '',perdida_diseno_db=round(float(s['design'][i]),3) if c>=0 else '',margen_db=round(float(s['margin'][i]),3) if c>=0 else '',propagacion_us=round(float(s['length'][i])/200,3) if c>=0 else '',gbps_estimados=round(float(s['rate'][i]),4) if c>=0 else '',mejor_distancia_candidata_km=round(float(s['best_len'][i])/1000,3) if np.isfinite(s['best_len'][i]) else ''))
  save(f'viviendas_{tag}.csv',rows);save(f'splitters_{tag}.csv',s['clusters'])
 data={k:v for k,v in result.items() if k in ('olt','ratio','ports','cls','alpha','engineering_margin','demand_config')};data.update(olt_osm=int(d.osm_ids[result['olt']]),escenario_a=result['a']['summary'],escenario_b=result['b']['summary'],fuente=d.meta['source']);(folder/'resumen.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8');return data
