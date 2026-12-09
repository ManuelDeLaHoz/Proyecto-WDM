from __future__ import annotations
import os
os.environ.setdefault('OMP_NUM_THREADS','2');os.environ.setdefault('OPENBLAS_NUM_THREADS','2')
import sys, threading, queue, traceback, csv, time, math, secrets, json
import tkinter as tk
from tkinter import ttk,messagebox
import numpy as np
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.collections import LineCollection
from matplotlib.lines import Line2D
from matplotlib.backends.backend_pdf import PdfPages
from scipy.spatial import cKDTree
from ayuda import TOPICS
from motor import Data, optimize_olt, solve_pair, export, LOSSES, CLASSES, BASE, optical

NAVY='#18334a'; MUTED='#526477'; WHITE='#ffffff'; BG='#eef1f4'; LINE='#d5dce3'; BLUE='#26688c'; GREEN='#19704b'; RED='#ae3939'; GOLD='#ac7226'; PURPLE='#7753a4'; AVAILABLE='#8c9da7'; CONTEXT='#b6c0c6'; SELECTED='#4a86a4'

def fmt(x,dec=1):return '—' if x is None or not np.isfinite(x) else f'{x:,.{dec}f}'.replace(',','X').replace('.',',').replace('X','.')
def count(x):return f'{x:,}'.replace(',','.')

class App(tk.Tk):
 def __init__(self):
  super().__init__();self.title('Planificación FTTH-PON | Valparaíso');self.geometry('1450x880');self.minsize(1100,710)
  try:self.state('zoomed')
  except tk.TclError:pass
  self.configure(bg=BG); self.d=Data();self.q=queue.Queue();self.busy=False;self.result=None;self.manual=None;self.pick=False;self.demand_center=None;self.pick_demand=False;self.drag=None;self.view=None;self.full_extent=None;self.config_key=None;self.scatter=None;self.split_scatter=None;self.last_folder=None;self.history=[];self.load_context();self._style();self._build();self.last_demand_edit=(self.qty.get(),self.seed.get());self.preview_demand();self.update_demand_controls();self.draw(reset=True);self.after(80,self.poll)
 def load_context(self):
  with (BASE/'data/contexto.csv').open(encoding='utf-8') as f:self.context=list(csv.DictReader(f))
  self.context_xy=np.array([[float(r['x']),float(r['y'])] for r in self.context]).reshape(-1,2)
  self.places=json.loads((BASE/'data/lugares.json').read_text(encoding='utf-8'))
  # Diagnostic only: road-segment midpoints distant from any local building/address record.
  refs=np.vstack([self.d.bxy[~self.d.supplement],self.context_xy]); mid=self.d.xy[self.d.uv].mean(axis=1);self.gap_edges=cKDTree(refs).query(mid)[0]>100
  self.history_path=BASE/'outputs'/'historial.json'
  try:self.history=json.loads(self.history_path.read_text(encoding='utf-8'))
  except (OSError,ValueError):self.history=[]
 def update_demand_controls(self):
  try:full=int(self.qty.get())==self.demand_max()
  except ValueError:full=False
  self.random_btn.configure(state='disabled' if full or self.busy else 'normal')
  self.seed_entry.configure(state='disabled' if full or self.busy else 'normal')
  self.available.set(f"Máx. {count(self.demand_max())}"+(' · semilla sin efecto' if full else ''))
  if self.pattern.get()=='Concentrada':
   self.focus_btn.pack(fill='x',pady=(3,0),before=self.olt_section)
   self.focus_btn.configure(state='disabled' if full or self.busy else 'normal')
  else:
   self.focus_btn.pack_forget();self.pick_demand=False
  try:self.minvar.set(f"Mínimo teórico: {math.ceil(int(self.qty.get())/int(self.ratio.get()))} puertos · Capacidad: {count(int(self.ports.get())*int(self.ratio.get()))}")
  except ValueError:pass
 def history_add(self,r):
  dc=r['demand_config']; a,b=r['a']['summary'],r['b']['summary'];item=dict(fecha=time.strftime('%Y-%m-%d %H:%M:%S'),demanda=len(r['units']),semilla=dc['seed'],distribucion=dc['pattern'],foco=dc['center_xy'],incluye_sin_tipo=dc['include_unknown'],ampliacion=dc.get('include_supplement',False),olt=int(self.d.osm_ids[r['olt']]),modo_olt='Manual' if r['manual'] else 'Automática',splitter=r['ratio'],puertos=r['ports'],clase=r['cls'],alpha=r['alpha'],margen=r['engineering_margin'],atendidas_a=a['served'],atendidas_b=b['served'],cobertura_a=a['coverage'],cobertura_b=b['coverage'],fibra_a=a['pon_fiber_km'],fibra_b=b['pon_fiber_km'],resumen_a=a,resumen_b=b)
  self.history.append(item)
  try:
   self.history_path.parent.mkdir(parents=True,exist_ok=True);self.history_path.write_text(json.dumps(self.history,ensure_ascii=False,indent=2),encoding='utf-8')
  except OSError:self.status.set('Simulación lista; no fue posible guardar el historial.')
  self.history_refresh()
 def history_refresh(self):
  self.history_tree.delete(*self.history_tree.get_children())
  for i,r in enumerate(self.history):self.history_tree.insert('','end',iid=str(i),values=(i+1,r['demanda'],r['semilla'],f"1:{r['splitter']}",r['puertos'],fmt(r['cobertura_a']),fmt(r['cobertura_b']),fmt(r['fibra_a']),fmt(r['fibra_b'])))
 def history_selected(self,e=None):
  if not self.history_tree.selection():return
  r=self.history[int(self.history_tree.selection()[0])];self.set_detail(f"EXPERIMENTO · {r['fecha']}\n\nDemanda: {count(r['demanda'])} · {r['distribucion']}\nSemilla: {r['semilla']}\nOLT {r['modo_olt']}: {r['olt']}\nSplitter 1:{r['splitter']} · {r['puertos']} puertos\nClase {r['clase']} · margen {r['margen']} dB\n\nA: {count(r['atendidas_a'])} atendidas · {fmt(r['fibra_a'])} km-fibra\nB: {count(r['atendidas_b'])} atendidas · {fmt(r['fibra_b'])} km-fibra\n\nRegistro histórico. El mapa conserva la última simulación activa.")
 def history_export(self):
  if not self.history:return
  path=BASE/'outputs'/'historial.csv';path.parent.mkdir(parents=True,exist_ok=True)
  fields=[k for k in self.history[0] if not k.startswith('resumen_')]
  with path.open('w',encoding='utf-8-sig',newline='') as f:
   w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader();w.writerows(self.history)
  messagebox.showinfo('Historial',str(path))
 def map_layers(self):
  win=tk.Toplevel(self);win.title('Capas del mapa');win.configure(bg=WHITE);win.resizable(False,False)
  self.label(win,'Visibilidad del mapa',13,True).pack(anchor='w',padx=14,pady=(12,4))
  self.label(win,'No modifica la simulación.',9,fg=MUTED).pack(anchor='w',padx=14,pady=(0,8))
  for title,var in [('Edificios no seleccionados (incluye uso incierto)',self.show_available),('Otros edificios y direcciones OSM',self.show_context),('Postes registrados',self.showp),('Splitters',self.show_split),('OLT',self.show_olt),('Feeder',self.show_feeder),('Distribución',self.show_dist),('Nombres geográficos',self.show_names),('Vías sin registro cercano (>100 m)',self.show_gaps)]:
   ttk.Checkbutton(win,text=title,variable=var,command=self.draw).pack(anchor='w',padx=14,pady=3)
  ttk.Button(win,text='Cerrar',command=win.destroy).pack(fill='x',padx=14,pady=12)
 def _style(self):
  s=ttk.Style(self);s.theme_use('clam');s.configure('.',font=('Segoe UI',10),background=WHITE,foreground=NAVY);s.configure('TFrame',background=WHITE);s.configure('TLabel',background=WHITE,foreground=NAVY);s.configure('TButton',padding=(7,4),background='#e5ebf0',bordercolor=LINE);s.configure('Help.TButton',padding=(3,1),font=('Segoe UI',9,'bold'));s.configure('Primary.TButton',background=NAVY,foreground=WHITE,padding=(10,10),font=('Segoe UI',10,'bold'));s.map('Primary.TButton',background=[('active',BLUE),('disabled','#8794a0')]);s.configure('Treeview',rowheight=23,fieldbackground=WHITE,background=WHITE,font=('Segoe UI',9));s.configure('Treeview.Heading',background='#e8edf1',font=('Segoe UI',9,'bold'));s.configure('TNotebook',background=BG,borderwidth=0);s.configure('TNotebook.Tab',padding=(10,6));s.map('TNotebook.Tab',background=[('selected',WHITE),('!selected','#e1e7ec')]);s.configure('Treeview',borderwidth=0);s.configure('TCombobox',padding=1);s.configure('TCheckbutton',background=WHITE);s.configure('TRadiobutton',background=WHITE)
 def label(self,p,text,size=10,bold=False,fg=NAVY,**kw):return tk.Label(p,text=text,font=('Segoe UI',size,'bold' if bold else 'normal'),bg=WHITE,fg=fg,**kw)
 def section(self,p,title):
  self.label(p,title,11,True).pack(anchor='w',pady=(10,3));tk.Frame(p,bg=LINE,height=1).pack(fill='x',pady=(0,4))
 def help_button(self,p,topic):
  return ttk.Button(p,text='?',width=2,style='Help.TButton',command=lambda:self.help_window(topic))
 def field(self,p,title,var,values,topic=None):
  row=tk.Frame(p,bg=WHITE);row.pack(fill='x',pady=2);self.label(row,title,9,False,MUTED).pack(side='left');
  if topic:self.help_button(row,topic).pack(side='right',padx=(3,0))
  c=ttk.Combobox(row,textvariable=var,values=values,state='readonly',width=12 if var is self.pattern else 7);c.pack(side='right');c.bind('<<ComboboxSelected>>',lambda e:self.invalidate());self.controls.append(c);return c
 def help_window(self,topic=None):
  if getattr(self,'help_win',None) is not None and self.help_win.winfo_exists():
   win=self.help_win;win.lift()
  else:
   win=tk.Toplevel(self);self.help_win=win;win.title('Guía de uso | FTTH-PON');win.geometry(f'790x490+{max(10,self.winfo_rootx()+100)}+{max(10,self.winfo_rooty()+80)}');win.minsize(610,350);win.configure(bg=WHITE)
   self.label(win,'Guía de uso y conceptos',16,True).pack(anchor='w',padx=16,pady=(12,3));self.label(win,'Seleccione un tema. Puede mantener esta ventana abierta durante la simulación.',9,fg=MUTED).pack(anchor='w',padx=16,pady=(0,8))
   body=tk.Frame(win,bg=WHITE);body.pack(fill='both',expand=True,padx=12,pady=(0,10));sidebar=tk.Frame(body,bg=WHITE);sidebar.pack(side='left',fill='y');lst=tk.Listbox(sidebar,width=29,exportselection=False,font=('Segoe UI',10),relief='flat',highlightthickness=1,highlightbackground=LINE,selectbackground=NAVY,selectforeground=WHITE);ls=ttk.Scrollbar(sidebar,command=lst.yview);lst.configure(yscrollcommand=ls.set);ls.pack(side='right',fill='y');lst.pack(side='left',fill='y',expand=True)
   for key in TOPICS:lst.insert('end',key)
   holder=tk.Frame(body,bg=WHITE);holder.pack(side='left',fill='both',expand=True,padx=(12,0));text=tk.Text(holder,wrap='word',bg=WHITE,fg=NAVY,font=('Segoe UI',11),relief='flat',padx=10,pady=8);sc=ttk.Scrollbar(holder,command=text.yview);text.configure(yscrollcommand=sc.set);sc.pack(side='right',fill='y');text.pack(fill='both',expand=True);text.tag_configure('title',font=('Segoe UI',15,'bold'),spacing3=12);text.tag_configure('body',spacing3=7)
   def select(_=None):
    if not lst.curselection():return
    key=list(TOPICS)[lst.curselection()[0]];text.configure(state='normal');text.delete('1.0','end');text.insert('end',key+'\n','title');text.insert('end',TOPICS[key],'body');text.configure(state='disabled');text.yview_moveto(0)
   lst.bind('<<ListboxSelect>>',select);self.help_list=lst;self.help_select=select
   ttk.Button(win,text='Cerrar',command=win.destroy).pack(anchor='e',padx=12,pady=(0,10))
  i=list(TOPICS).index(topic) if topic in TOPICS else 0;self.help_list.selection_clear(0,'end');self.help_list.selection_set(i);self.help_list.see(i);self.help_select()
 def demand_max(self):return self.d.meta['units_all' if self.unknown.get() else 'units_residential']+(self.d.meta['supplement']['total'] if self.supp.get() else 0)
 def demand_changed(self):
  limit=self.demand_max();old=self.last_max;self.last_max=limit
  try:n=int(self.qty.get())
  except ValueError:n=limit
  self.qty.set(str(limit if n==old else min(max(n,1),limit)));self.invalidate()
 def demand_values(self):
  n=int(self.qty.get());seed=int(self.seed.get());limit=self.demand_max()
  if not 1<=n<=limit or not 0<=seed<=4294967295:raise ValueError(f'Use entre 1 y {count(limit)} unidades y una semilla entera entre 0 y 4294967295.')
  return n,seed
 def demand_edit(self):
  key=(self.qty.get(),self.seed.get())
  if key!=getattr(self,'last_demand_edit',None):self.invalidate()
 def randomize(self):
  try:
   if int(self.qty.get())==self.demand_max():return
  except ValueError:return
  self.seed.set(str(secrets.randbelow(1000000)));self.invalidate()
 def all_demand(self):self.qty.set(str(self.demand_max()));self.invalidate()
 def select_demand_center(self):
  self.pick=False;self.pick_demand=True;self.tabs.select(self.mapframe);self.status.set('Marque en el mapa el centro de concentración de la demanda.')
 def preview_demand(self):
  if self.busy:return
  try:n,seed=self.demand_values()
  except ValueError:return
  center=self.demand_center if self.pattern.get()=='Concentrada' else None
  self.preview_units=self.d.demand(self.unknown.get(),quantity=n,seed=seed,center=center,supplement=self.supp.get())
 def _build(self):
  h=tk.Frame(self,bg=NAVY);h.pack(fill='x');tk.Label(h,text='Planificación FTTH-PON',bg=NAVY,fg=WHITE,font=('Segoe UI',21,'bold')).pack(side='left',padx=20,pady=13);ttk.Button(h,text='?  Guía de uso',command=self.help_window).pack(side='right',padx=(0,12));tk.Label(h,text='VALPARAÍSO  /  PLAYA ANCHA · PLAN · BARÓN · PLACERES',bg=NAVY,fg='#d4e1eb',font=('Segoe UI',10)).pack(side='right',padx=20)
  foot=tk.Frame(self,bg='#dce4eb');foot.pack(side='bottom',fill='x');self.status=tk.StringVar(value='Mapa local listo. Seleccione ubicación de OLT y simule.');tk.Label(foot,textvariable=self.status,bg='#dce4eb',fg=NAVY,anchor='w',padx=12,pady=5).pack(fill='x');
  body=tk.Frame(self,bg=BG);body.pack(fill='both',expand=True,padx=10,pady=10)
  left=tk.Frame(body,bg=WHITE,width=308);left.pack(side='left',fill='y',padx=(0,8));left.pack_propagate(False)
  actions=tk.Frame(left,bg=WHITE);actions.pack(side='bottom',fill='x',padx=12,pady=10)
  self.run_btn=ttk.Button(actions,text='SIMULAR Y COMPARAR',style='Primary.TButton',command=self.run);self.run_btn.pack(fill='x',pady=(0,5));self.export_btn=ttk.Button(actions,text='Exportar CSV / PDF',command=self.save,state='disabled');self.export_btn.pack(fill='x');
  scrollbox=tk.Frame(left,bg=WHITE);scrollbox.pack(fill='both',expand=True,padx=(9,4),pady=(5,0));cfgcanvas=tk.Canvas(scrollbox,bg=WHITE,highlightthickness=0);cfgscroll=ttk.Scrollbar(scrollbox,command=cfgcanvas.yview);cfgcanvas.configure(yscrollcommand=cfgscroll.set);cfgscroll.pack(side='right',fill='y');cfgcanvas.pack(side='left',fill='both',expand=True);config=tk.Frame(cfgcanvas,bg=WHITE);cw=cfgcanvas.create_window((0,0),window=config,anchor='nw');config.bind('<Configure>',lambda e:cfgcanvas.configure(scrollregion=cfgcanvas.bbox('all')));cfgcanvas.bind('<Configure>',lambda e:cfgcanvas.itemconfigure(cw,width=e.width));self.controls=[]
  self.section(config,'01  Demanda del sector')
  m=self.d.meta;self.label(config,f"{count(m['units_residential'])} unidades residenciales disponibles",9,True,wraplength=250,justify='left').pack(anchor='w');self.label(config,'OSM · demanda potencial, no censo',8,fg=MUTED).pack(anchor='w')
  self.unknown=tk.BooleanVar(value=False);c=ttk.Checkbutton(config,text='Incluir edificios sin tipo',variable=self.unknown,command=self.demand_changed);c.pack(anchor='w',pady=3);self.controls.append(c)
  self.supp=tk.BooleanVar(value=False);row=tk.Frame(config,bg=WHITE);row.pack(fill='x');c=ttk.Checkbutton(row,text='Completar vacíos (estimación)',variable=self.supp,command=self.demand_changed);c.pack(side='left');self.controls.append(c);self.help_button(row,'Ampliación experimental').pack(side='right');
  self.last_max=self.demand_max();self.qty=tk.StringVar(value='500');self.seed=tk.StringVar(value='42');self.pattern=tk.StringVar(value='Aleatoria');self.preview_units=None
  row=tk.Frame(config,bg=WHITE);row.pack(fill='x',pady=2);self.label(row,'Usuarios',9,fg=MUTED).pack(side='left');self.help_button(row,'Demanda y edificios').pack(side='right');c=ttk.Button(row,text='Todas',command=self.all_demand);c.pack(side='right',padx=3);self.controls.append(c);c=ttk.Entry(row,textvariable=self.qty,width=7);c.pack(side='right');self.controls.append(c);c.bind('<Return>',lambda e:self.invalidate());c.bind('<FocusOut>',lambda e:self.demand_edit())
  self.available=tk.StringVar(value=f'Máx. {count(self.last_max)}');tk.Label(config,textvariable=self.available,bg=WHITE,fg=MUTED,font=('Segoe UI',8)).pack(anchor='w')
  self.field(config,'Distribución',self.pattern,['Aleatoria','Concentrada'],'Distribución y semilla');row=tk.Frame(config,bg=WHITE);row.pack(fill='x',pady=2);self.label(row,'Semilla',9,fg=MUTED).pack(side='left');self.help_button(row,'Distribución y semilla').pack(side='right');self.random_btn=ttk.Button(row,text='Aleatorizar',width=9,command=self.randomize);self.random_btn.pack(side='right',padx=3);self.controls.append(self.random_btn);self.seed_entry=ttk.Entry(row,textvariable=self.seed,width=7);self.seed_entry.pack(side='right');self.controls.append(self.seed_entry);self.seed_entry.bind('<Return>',lambda e:self.invalidate());self.seed_entry.bind('<FocusOut>',lambda e:self.demand_edit())
  self.focus_btn=ttk.Button(config,text='Marcar foco de demanda',command=self.select_demand_center);self.controls.append(self.focus_btn)
  self.olt_section=tk.Frame(config,bg=WHITE);self.olt_section.pack(fill='x');self.section(self.olt_section,'02  Ubicación de OLT')
  row=tk.Frame(self.olt_section,bg=WHITE);row.pack(fill='x');self.help_button(row,'Ubicación de OLT').pack(side='right');self.oltmode=tk.StringVar(value='auto');r=ttk.Radiobutton(row,text='Automática',variable=self.oltmode,value='auto',command=self.set_auto);r.pack(side='left');self.controls.append(r);r=ttk.Radiobutton(row,text='Manual',variable=self.oltmode,value='manual',command=self.set_manual);r.pack(side='left',padx=4);self.controls.append(r)
  c=ttk.Button(self.olt_section,text='Marcar / cambiar OLT',command=self.choose_manual);c.pack(fill='x',pady=2);self.controls.append(c)
  self.oltlabel=tk.StringVar(value='Hasta 13 candidatos.');tk.Label(self.olt_section,textvariable=self.oltlabel,bg=WHITE,fg=MUTED,font=('Segoe UI',8),wraplength=245,justify='left').pack(anchor='w')
  self.section(config,'03  Dimensionamiento')
  self.ratio=tk.StringVar(value='32');self.field(config,'Splitter (1:N)',self.ratio,['16','32','64'],'Splitter y cluster');self.ports=tk.StringVar(value='64');self.field(config,'Puertos PON',self.ports,['16','32','48','64','96','128','256','512','1024'],'Puertos PON');self.cls=tk.StringVar(value='N1');self.field(config,'Clase XGS-PON',self.cls,['N1','N2','E1','E2'],'Clase óptica y Power Budget');self.alpha=.35;self.margin=3.;self.adv=ttk.Button(config,text='Parámetros ópticos…',command=self.advanced);self.adv.pack(fill='x',pady=(5,1));self.controls.append(self.adv)
  self.minvar=tk.StringVar(value='Mínimo teórico: 16 puertos.');tk.Label(config,textvariable=self.minvar,bg=WHITE,fg=MUTED,font=('Segoe UI',8),wraplength=245,justify='left').pack(anchor='w',pady=3)
  right=tk.Frame(body,bg=WHITE,width=355);right.pack(side='right',fill='y');right.pack_propagate(False);center=tk.Frame(body,bg=WHITE);center.pack(side='left',fill='both',expand=True,padx=(0,8))
  self.tabs=ttk.Notebook(center);self.tabs.pack(fill='both',expand=True)
  mapframe=tk.Frame(self.tabs,bg=WHITE);self.tabs.add(mapframe,text='Mapa');self.mapframe=mapframe
  bar=tk.Frame(mapframe,bg=WHITE);bar.pack(fill='x',padx=8,pady=5);self.scenario=tk.StringVar(value='b');ttk.Radiobutton(bar,text='A · Postes OSM',variable=self.scenario,value='a',command=self.refresh).pack(side='left');ttk.Radiobutton(bar,text='B · OSM + nuevos',variable=self.scenario,value='b',command=self.refresh).pack(side='left',padx=7);self.showp=tk.BooleanVar(value=False);self.show_available=tk.BooleanVar(value=True);self.show_context=tk.BooleanVar(value=True);self.show_split=tk.BooleanVar(value=True);self.show_olt=tk.BooleanVar(value=True);self.show_feeder=tk.BooleanVar(value=True);self.show_dist=tk.BooleanVar(value=True);self.show_names=tk.BooleanVar(value=True);self.show_gaps=tk.BooleanVar(value=False);self.help_button(bar,'Escenarios A y B').pack(side='left');ttk.Button(bar,text='Capas',command=self.map_layers).pack(side='right');
  filters=tk.Frame(mapframe,bg=WHITE);filters.pack(fill='x',padx=8);self.label(filters,'Demanda:',9,fg=MUTED).pack(side='left');self.home_filter=tk.StringVar(value='Todas');fc=ttk.Combobox(filters,textvariable=self.home_filter,values=['Todas','Sin servicio','Atendidas','No seleccionados'],state='readonly',width=17);fc.pack(side='left');fc.bind('<<ComboboxSelected>>',lambda e:self.draw());self.help_button(filters,'Mapa y colores').pack(side='left');ttk.Button(filters,text='Encuadrar',command=lambda:self.draw(reset=True)).pack(side='right');
  self.figure=Figure(figsize=(8,7),dpi=100,facecolor=WHITE);self.ax=self.figure.add_subplot(111);self.figure.subplots_adjust(left=.012,right=.988,top=.98,bottom=.025);self.canvas=FigureCanvasTkAgg(self.figure,master=mapframe);self.canvas.get_tk_widget().pack(side='top',fill='both',expand=True)
  for ev,fn in [('scroll_event',self.zoom),('button_press_event',self.click),('motion_notify_event',self.motion),('button_release_event',self.release)]:self.canvas.mpl_connect(ev,fn)
  legend=tk.Frame(mapframe,bg=WHITE);legend.pack(before=self.canvas.get_tk_widget(),fill='x',padx=8,pady=4)
  for t,col in [('★ OLT',RED),('◆ OSM',BLUE),('◆ Nuevo',PURPLE),('● Atendida',GREEN),('● Sin servicio / parcial',RED),('● No seleccionado',AVAILABLE),('· Otro OSM',CONTEXT),('━ Feeder',NAVY),('─ Distribución',BLUE),('· Poste',MUTED),('+ Foco',GOLD),('● Selección previa',SELECTED),('○ Demanda estimada extra',GOLD)]:
   i=len(legend.winfo_children());self.label(legend,t,8,fg=col).grid(row=i//4,column=i%4,sticky='w',padx=4)
  self.label(mapframe,'Rueda: zoom  |  arrastrar con botón derecho: mover  |  clic: inspeccionar',8,fg=MUTED).pack(before=self.canvas.get_tk_widget(),anchor='w',padx=10,pady=(0,4))
  self.cluster_tree=self.table('Splitters',['id','tipo','ocupación','libres','Gb/s por ONU','máx km','margen dB'],[125,88,85,57,65,75,80]);self.cluster_tree.bind('<<TreeviewSelect>>',self.cluster_selected)
  self.home_tree=self.table('Unidades de demanda',['osm','estado','splitter','km','pérdida dB','margen dB'],[100,172,110,65,83,83]);self.home_tree.bind('<<TreeviewSelect>>',self.home_selected)
  self.history_tree=self.table('Historial',['N°','Usuarios','Semilla','Splitter','Puertos','Cob. A %','Cob. B %','Fibra A','Fibra B'],[36,70,80,65,55,70,70,80,80]);self.history_tree.bind('<<TreeviewSelect>>',self.history_selected);self.history_refresh();ttk.Button(self.history_tree.master,text='Exportar historial CSV',command=self.history_export).pack(side='top',fill='x',before=self.history_tree);
  self.logtab=tk.Frame(self.tabs,bg=WHITE);self.tabs.add(self.logtab,text='Proceso');self.logtext=tk.Text(self.logtab,wrap='word',bg='#f5f7f9',fg=NAVY,font=('Consolas',10),relief='flat');self.logtext.pack(fill='both',expand=True,padx=8,pady=8)
  rh=tk.Frame(right,bg=WHITE);rh.pack(fill='x',padx=12,pady=(9,4));self.label(rh,'RESULTADOS',12,True).pack(side='left');self.help_button(rh,'Interpretar resultados').pack(side='right');self.summary=tk.StringVar(value='Sin simulación.');tk.Label(right,textvariable=self.summary,bg=WHITE,fg=NAVY,font=('Segoe UI',10,'bold'),justify='left',anchor='w',wraplength=320).pack(fill='x',padx=12,pady=(0,7))
  self.comp=ttk.Treeview(right,columns=('m','a','b'),show='headings',height=11);self.comp.heading('m',text='Métrica');self.comp.heading('a',text='A · OSM');self.comp.heading('b',text='B · Mixto');self.comp.column('m',width=152,anchor='w');self.comp.column('a',width=83,anchor='e');self.comp.column('b',width=83,anchor='e');self.comp.pack(fill='x',padx=8)
  self.compare_note=tk.StringVar(value='Compare ambos escenarios.');tk.Label(right,textvariable=self.compare_note,bg='#edf2f5',fg=NAVY,font=('Segoe UI',9,'bold'),justify='left',anchor='w',wraplength=315,padx=8,pady=6).pack(fill='x',padx=8,pady=(7,0));
  self.label(right,'DETALLE E INTERPRETACIÓN',10,True).pack(anchor='w',padx=12,pady=(12,4));holder=tk.Frame(right,bg=WHITE);holder.pack(fill='both',expand=True,padx=8,pady=(0,8));self.detail=tk.Text(holder,wrap='word',font=('Segoe UI',9),bg=WHITE,fg=NAVY,relief='flat',padx=5,pady=3);scroll=ttk.Scrollbar(holder,command=self.detail.yview);self.detail.configure(yscrollcommand=scroll.set);scroll.pack(side='right',fill='y');self.detail.pack(side='left',fill='both',expand=True);self.set_detail('Seleccione la configuración y ejecute. Los dos escenarios conservan la misma demanda, OLT, tipo de splitter y límite de puertos.\n\nA: postes mapeados en OSM.\nB: permite soportes nuevos en nodos viales estratégicos.\n\nGris: edificios y referencias OSM fuera de la selección. Un vacío no demuestra ausencia de viviendas: puede faltar cartografía.\n\n© OpenStreetMap contributors. Datos locales, sin Internet.')
 def table(self,title,cols,widths):
  frame=tk.Frame(self.tabs,bg=WHITE);self.tabs.add(frame,text=title);tree=ttk.Treeview(frame,columns=cols,show='headings');sc=ttk.Scrollbar(frame,command=tree.yview);tree.configure(yscrollcommand=sc.set);sc.pack(side='right',fill='y');tree.pack(fill='both',expand=True);[ (tree.heading(c,text=c),tree.column(c,width=w,anchor='center')) for c,w in zip(cols,widths) ];return tree
 def set_detail(self,text):self.detail.configure(state='normal');self.detail.delete('1.0','end');self.detail.insert('end',text);self.detail.configure(state='disabled')
 def invalidate(self):
  if self.busy:return
  self.last_demand_edit=(self.qty.get(),self.seed.get());self.update_demand_controls()
  try:n,seed=self.demand_values();self.preview_demand()
  except ValueError:self.minvar.set('Revise cantidad y semilla.');self.preview_units=None
  self.result=None;self.export_btn.configure(state='disabled');self.summary.set('Configuración modificada. Simule de nuevo.');self.comp.delete(*self.comp.get_children());self.cluster_tree.delete(*self.cluster_tree.get_children());self.home_tree.delete(*self.home_tree.get_children());self.compare_note.set('Resultados pendientes de recalcular.');self.set_detail('Resultados pendientes de recalcular.');self.draw()
 def set_auto(self):self.pick_demand=False;self.pick=False;self.oltlabel.set('Se evaluarán hasta 13 ubicaciones.');self.invalidate()
 def choose_manual(self):self.oltmode.set('manual');self.set_manual()
 def set_manual(self):self.pick_demand=False;self.pick=True;self.oltlabel.set('Haga clic sobre una calle en el mapa.');self.tabs.select(self.mapframe);self.invalidate();self.status.set('Seleccione la OLT haciendo clic en el mapa.')
 def advanced(self):
  win=tk.Toplevel(self);win.title('Perfil óptico · supuestos');win.transient(self);win.grab_set();win.configure(bg=WHITE);win.resizable(False,False);a=tk.StringVar(value=str(self.alpha));m=tk.StringVar(value=str(self.margin));self.label(win,'Parámetros del modelo',13,True).pack(anchor='w',padx=16,pady=12)
  self.label(win,'Atenuación fibra (dB/km) · referencia 0,35',9).pack(anchor='w',padx=16);ttk.Entry(win,textvariable=a).pack(fill='x',padx=16,pady=3);self.label(win,'Margen de ingeniería (dB) · referencia 3',9).pack(anchor='w',padx=16);ttk.Entry(win,textvariable=m).pack(fill='x',padx=16,pady=3);self.label(win,'2 conectores × 0,5 dB; 4 empalmes × 0,1 dB.\nSplitter 1:16 = 13,7 dB; 1:32 = 17 dB; 1:64 = 20,5 dB.\nPérdidas de componentes asumidas; validar con datasheets.\nClase óptica según UIT-T G.9807.1.',9,fg=MUTED,justify='left').pack(anchor='w',padx=16,pady=10)
  def apply():
   try:
    x,y=float(a.get().replace(',','.')),float(m.get().replace(',','.'))
    if not(.1<=x<=2 and 0<=y<=10):raise ValueError()
   except ValueError:messagebox.showerror('Valores','Use atenuación 0,1–2 dB/km y margen 0–10 dB.',parent=win);return
   self.alpha=x;self.margin=y;win.destroy();self.invalidate()
  ttk.Button(win,text='Aplicar',command=apply).pack(fill='x',padx=16,pady=(0,12))
 def run(self):
  if self.busy:return
  manual=self.oltmode.get()=='manual'
  if manual and self.manual is None:messagebox.showinfo('OLT','Marque la OLT en el mapa primero.');return
  try:n,seed=self.demand_values()
  except ValueError as exc:messagebox.showerror('Demanda',str(exc) or 'Ingrese números enteros válidos.');return
  pattern=self.pattern.get();center=self.demand_center if pattern=='Concentrada' else None
  if pattern=='Concentrada' and center is None and n<self.demand_max():messagebox.showinfo('Demanda','Marque primero el foco de demanda en el mapa.');return
  demand_config=dict(quantity=n,seed=seed,pattern=pattern,include_unknown=bool(self.unknown.get()),include_supplement=bool(self.supp.get()),center_xy=list(center) if center is not None else None)
  u=self.d.demand(self.unknown.get(),quantity=n,seed=seed,center=center,supplement=self.supp.get());ratio=int(self.ratio.get());ports=int(self.ports.get());cls=self.cls.get();alpha=self.alpha;margin=self.margin;node=self.manual
  self.last_demand_edit=(self.qty.get(),self.seed.get());self.result=None;self.busy=True;self.pick=False;self.pick_demand=False;self.run_btn.configure(state='disabled');self.export_btn.configure(state='disabled');self.summary.set('Calculando escenarios…');self.status.set('Evaluando demanda y rutas offline…');self.logtext.delete('1.0','end')
  for c in self.controls:c.configure(state='disabled')
  def work():
   try:
    log=lambda s:self.q.put(('log',s));o,records=(node,[]) if manual else optimize_olt(self.d,u,log);r=solve_pair(self.d,u,o,ratio,ports,cls,log,alpha=alpha,margin=margin);r['demand_config']=demand_config;r['olt_candidates']=records;r['manual']=manual;r['unknown']=bool(not self.d.explicit[u].all());self.q.put(('done',r))
   except Exception:self.q.put(('error',traceback.format_exc()))
  threading.Thread(target=work,daemon=True).start()
 def poll(self):
  try:
   while True:
    typ,val=self.q.get_nowait()
    if typ=='log':self.logtext.insert('end',val+'\n');self.logtext.see('end');self.status.set(val)
    else:
     self.busy=False;self.run_btn.configure(state='normal');
     for c in self.controls:c.configure(state='readonly' if isinstance(c,ttk.Combobox) else 'normal')
     self.update_demand_controls()
     if typ=='error':self.logtext.insert('end',val);self.status.set('Error de cálculo.');messagebox.showerror('Error',val[-1400:]);continue
     self.result=val;self.history_add(val);self.export_btn.configure(state='normal');self.oltlabel.set(f"OLT candidata · nodo {self.d.osm_ids[val['olt']]}");self.status.set('Simulación terminada. Cambie entre A y B; seleccione puntos para inspeccionar.');self.refresh();self.tabs.select(self.mapframe)
  except queue.Empty:pass
  self.after(80,self.poll)
 def draw(self,reset=False):
  old=(self.ax.get_xlim(),self.ax.get_ylim()) if self.full_extent and not reset else None; ax=self.ax;ax.clear();ax.set_aspect('equal',adjustable='box');ax.set_axis_off();d=self.d
  ax.set_facecolor('#f8fafb');ax.fill(d.polygon[:,0],d.polygon[:,1],facecolor='#f6f8f9',edgecolor='none',zorder=0)
  ax.add_collection(LineCollection(d.xy[d.uv],colors='#d0d9df',linewidths=.48,zorder=1));ax.plot(d.polygon[:,0],d.polygon[:,1],color='#9aadb9',linestyle='--',linewidth=.8,zorder=1)
  if self.show_gaps.get():ax.add_collection(LineCollection(d.xy[d.uv[self.gap_edges]],colors='#c28b46',linewidths=1.1,alpha=.8,zorder=2));ax.text(.02,.91,'Ocre: vía a >100 m de un registro local',transform=ax.transAxes,fontsize=8,color=GOLD,bbox=dict(facecolor=WHITE,edgecolor='none',alpha=.9))
  r=self.result; u=r['units'] if r else self.preview_units;selected=np.unique(u) if u is not None else np.array([],dtype=int)
  self.plot_available=np.array([],dtype=int);self.plot_context=False;self.plot_buildings=np.array([],dtype=int)
  mode=self.home_filter.get(); background=mode in ('Todas','No seleccionados')
  if background and self.show_context.get():
   pts=self.context_xy;ax.scatter(pts[:,0],pts[:,1],s=5,c=CONTEXT,alpha=.68,zorder=2,linewidths=0);self.plot_context=True
  if background and self.show_available.get():
   mask=~d.supplement.copy();mask[selected]=False;idx=np.flatnonzero(mask);self.plot_available=idx;pts=d.bxy[idx];ax.scatter(pts[:,0],pts[:,1],s=np.where(d.explicit[idx],8,3.2),c=np.where(d.explicit[idx],AVAILABLE,CONTEXT),alpha=.63,zorder=2,linewidths=0)
   if self.supp.get():
    idx=np.flatnonzero(d.supplement & ~np.isin(np.arange(len(d.bxy)),selected));self.plot_available=np.r_[self.plot_available,idx];pts=d.bxy[idx];ax.scatter(pts[:,0],pts[:,1],s=9,marker='x',c=GOLD,alpha=.55,zorder=3,linewidths=.6)
  if self.showp.get():ax.scatter(d.pxy[:,0],d.pxy[:,1],s=10,c='#667987',alpha=.85,zorder=4)
  self.visible_used=[]
  if r:
   t=r[self.scenario.get()];f=t['edge_feeder'];di=t['edge_distribution']
   if self.show_dist.get():ax.add_collection(LineCollection(d.xy[d.uv[di>0]],colors='#5485a4',linewidths=.85,alpha=.85,zorder=3))
   if self.show_feeder.get():ax.add_collection(LineCollection(d.xy[d.uv[f>0]],colors=NAVY,linewidths=1.65,zorder=4))
   uniq,iv=np.unique(u,return_inverse=True);allserved=np.ones(len(uniq),bool);np.logical_and.at(allserved,iv,t['served']);visible=np.ones(len(uniq),bool) if mode=='Todas' else (~allserved if mode=='Sin servicio' else allserved if mode=='Atendidas' else np.zeros(len(uniq),bool));uniq=uniq[visible];allserved=allserved[visible];self.plot_buildings=uniq;pts=d.bxy[uniq];self.scatter=ax.scatter(pts[:,0],pts[:,1],s=5 if len(uniq)>4000 else 13,c=np.where(allserved,GREEN,RED),alpha=.94,zorder=5,linewidths=0)
   # Hollow rings identify supplementary demand separately from service colour.
   extra=d.supplement[uniq];pts=d.bxy[uniq[extra]];ax.scatter(pts[:,0],pts[:,1],s=24,facecolors='none',edgecolors=GOLD,linewidths=.7,zorder=6)
   if self.show_split.get():
    self.visible_used=t['used']
    for new,col in [(False,BLUE),(True,PURPLE)]:
     cs=[r['candidates'][i] for i in t['used'] if r['candidates'][i]['new']==new]
     if cs:ax.scatter([c['x'] for c in cs],[c['y'] for c in cs],marker='D',s=35,c=col,edgecolors='white',linewidths=.7,zorder=7)
   o=r['olt']
  else:
   if mode=='Todas':
    self.plot_buildings=selected;pts=d.bxy[selected];ax.scatter(pts[:,0],pts[:,1],s=7 if len(selected)>4000 else 13,c=SELECTED,alpha=.9,zorder=5,linewidths=0)
   if mode=='Todas':
    pts=d.bxy[selected[d.supplement[selected]]];ax.scatter(pts[:,0],pts[:,1],s=24,facecolors='none',edgecolors=GOLD,linewidths=.7,zorder=6)
   o=self.manual if self.oltmode.get()=='manual' else None
  if self.pattern.get()=='Concentrada' and self.demand_center is not None:
   ax.scatter(*self.demand_center,marker='+',s=100,color=GOLD,zorder=8);ax.annotate('Foco demanda',self.demand_center,xytext=(6,6),textcoords='offset points',color=GOLD,fontsize=8)
  if o is not None and self.show_olt.get():
   x,y=d.xy[o];ax.scatter([x],[y],marker='*',s=180,c=RED,edgecolors=WHITE,linewidths=1,zorder=9);ax.annotate('OLT',(x,y),xytext=(7,7),textcoords='offset points',color=RED,fontsize=9,fontweight='bold')
  if self.show_names.get():
   names={'Playa Ancha','Barrio Puerto','Almendral','Cerro Barón','Placeres Bajo','Cerro Alegre','Cerro Polanco','Cerro Florida','Rodelillo','Primer Sector'}
   for name,x,y in self.places:
    if name in names:ax.annotate(name,(x,y),fontsize=7.5,color='#536674',ha='center',va='center',zorder=6,clip_on=True,bbox=dict(facecolor=WHITE,edgecolor='none',alpha=.76,pad=1))
  ax.text(.02,.98,'VALPARAÍSO  /  ÁREA DE ESTUDIO'+(' · AMPLIACIÓN ESTIMADA' if self.supp.get() else ''),transform=ax.transAxes,ha='left',va='top',fontsize=9,color=NAVY,fontweight='bold',bbox=dict(facecolor=WHITE,edgecolor='none',alpha=.9));ax.text(.98,.02,'© OpenStreetMap contributors · Datos locales',transform=ax.transAxes,ha='right',va='bottom',fontsize=7,color=MUTED,bbox=dict(facecolor=WHITE,edgecolor='none',alpha=.88))
  if old:ax.set_xlim(old[0]);ax.set_ylim(old[1])
  else:
   extent=np.vstack([d.xy,d.polygon,d.bxy,self.context_xy]);low=extent.min(axis=0);high=extent.max(axis=0);m=(high-low)*.035;ax.set_xlim(low[0]-m[0],high[0]+m[0]);ax.set_ylim(low[1]-m[1],high[1]+m[1]);self.full_extent=(ax.get_xlim(),ax.get_ylim())
  self.canvas.draw_idle()
 def zoom(self,event):
  if event.inaxes!=self.ax or event.xdata is None:return
  x,y=event.xdata,event.ydata;s=.8 if event.button=='up' else 1.25;xl=self.ax.get_xlim();yl=self.ax.get_ylim();self.ax.set_xlim(x+(xl[0]-x)*s,x+(xl[1]-x)*s);self.ax.set_ylim(y+(yl[0]-y)*s,y+(yl[1]-y)*s);self.canvas.draw_idle()
 def click(self,e):
  if e.inaxes!=self.ax or e.xdata is None:return
  if e.button==3:self.drag=(e.x,e.y,self.ax.get_xlim(),self.ax.get_ylim());return
  if e.button!=1 or self.busy:return
  if self.pick_demand:
   self.demand_center=(float(e.xdata),float(e.ydata));self.pattern.set('Concentrada');self.pick_demand=False;self.invalidate();self.status.set('Foco de demanda marcado. Puede simular.');return
  if self.pick:
   self.manual=self.d.closest(e.xdata,e.ydata);self.pick=False;self.oltlabel.set(f'OLT manual · nodo {self.d.osm_ids[self.manual]}');self.invalidate();self.status.set('OLT marcada. Puede simular.');return
  if self.result:
   r=self.result;used=self.visible_used
   if len(used):
    coords=np.array([[r['candidates'][i]['x'],r['candidates'][i]['y']] for i in used]);p=np.linalg.norm(self.ax.transData.transform(coords)-[e.x,e.y],axis=1);i=int(np.argmin(p))
    if p[i]<10:self.show_cluster(int(used[i]));return
  for idx,coords,kind in [(self.plot_buildings,self.d.bxy,'selected'),(self.plot_available,self.d.bxy,'available'),(np.arange(len(self.context)) if self.plot_context else [],self.context_xy,'context')]:
   if not len(idx):continue
   p=np.linalg.norm(self.ax.transData.transform(coords[idx])-[e.x,e.y],axis=1);i=int(np.argmin(p))
   if p[i]>=8:continue
   bi=int(idx[i])
   if kind=='selected' and self.result:self.show_home(bi)
   elif kind=='context':
    x=self.context[bi];self.set_detail(f"REFERENCIA OSM · {x['id']}\n\nTipo: {x['kind']} · origen {x['source']}\nPunto geográfico de contexto; no se asignó una ONU ni se estima su uso residencial. Puede indicar un lugar potencial para un estudio posterior.")
   else:
    x=self.d.buildings[bi];self.set_detail(f"{'PUNTO COMPLEMENTARIO' if self.d.supplement[bi] else 'EDIFICIO OSM'} · {x['id']}\n\nTipo: {x['kind']}\nFuente: {x['unit_source']}\nUnidades potenciales: {x['units']}\n{'Seleccionado; aún sin simular.' if kind=='selected' else 'No seleccionado para esta simulación.'}\n{'Residencial identificado.' if self.d.explicit[bi] else 'Uso no confirmado; demanda estimada opcional.'}")
   return
 def motion(self,e):
  if self.drag is None:return
  px,py,xl,yl=self.drag;dx=(e.x-px)*(xl[1]-xl[0])/max(self.ax.bbox.width,1);dy=(e.y-py)*(yl[1]-yl[0])/max(self.ax.bbox.height,1);self.ax.set_xlim(xl[0]-dx,xl[1]-dx);self.ax.set_ylim(yl[0]-dy,yl[1]-dy);self.canvas.draw_idle()
 def release(self,e):self.drag=None
 def refresh(self):
  self.draw();r=self.result
  if not r:return
  a,b=r['a']['summary'],r['b']['summary'];s=r[self.scenario.get()];v=s['summary'];self.summary.set(f"{count(v['served'])} / {count(v['total'])} unidades atendidas · {fmt(v['coverage'])}%")
  self.comp.delete(*self.comp.get_children());rows=[('Atendidas',a['served'],b['served']),('Sin servicio',a['unserved'],b['unserved']),('Power budget',sum(n for k,n in a['reasons'].items() if k.startswith('Power budget')),sum(n for k,n in b['reasons'].items() if k.startswith('Power budget'))),('Puertos usados',a['ports'],b['ports']),('Postes OSM usados',a['existing'],b['existing']),('Nuevos soportes',a['new'],b['new']),('Salidas libres',a['free'],b['free']),('Fibra PON (km-fibra)',fmt(a['pon_fiber_km']),fmt(b['pon_fiber_km'])),('Corredor (km)',fmt(a['corridor_km']),fmt(b['corridor_km'])),('Corredor compartido',fmt(a['shared_km']),fmt(b['shared_km'])),('Margen mín. (dB)',fmt(a['worst_margin'],2),fmt(b['worst_margin'],2))]
  self.comp.tag_configure('alternate',background='#f3f6f8')
  for i,row in enumerate(rows):self.comp.insert('','end',values=row,tags=('alternate',) if i%2 else ())
  if a['served']==b['served']:
   diff=(a['pon_fiber_km']-b['pon_fiber_km'])/max(a['pon_fiber_km'],1e-9)*100
   self.compare_note.set(f"Igual número atendido · B {'reduce' if diff>=0 else 'aumenta'} fibra {fmt(abs(diff))}% · {b['new']} soportes nuevos")
  else:self.compare_note.set(f"B frente a A: {b['served']-a['served']:+d} unidades atendidas · {b['new']} soportes nuevos. Distinta cobertura.")
  self.cluster_tree.delete(*self.cluster_tree.get_children());self.home_tree.delete(*self.home_tree.get_children());
  for c in s['clusters']:self.cluster_tree.insert('','end',iid=str(c['index']),values=(c['id'],'Nuevo' if c['new'] else 'OSM',f"{c['users']}/{c['capacity']}",c['free'],fmt(c['gbps'],3),fmt(c['max_km'],2),fmt(c['min_margin'],2)))
  # Display every unit, with failures first; CSV also includes all rows.
  for i in np.argsort(s['served'],kind='stable'):
   j=int(s['assignment'][i]);bi=int(r['units'][i]);self.home_tree.insert('','end',iid=str(i),values=(self.d.buildings[bi]['id'],s['reason'][i],r['candidates'][j]['id'] if j>=0 else '—',fmt(s['length'][i]/1000,2),fmt(s['design'][i],2),fmt(s['margin'][i],2)))
  fail='\n'.join(f'  {k}: {count(n)}' for k,n in v['reasons'].items() if k!='Atendida') or '  Ninguna unidad no atendida.'
  opticaltxt='Sin enlaces asignados.'
  if v['served']:
   i=int(np.nanargmin(s['margin']));opticaltxt=self.power_text(i)
  self.set_detail(f"Escenario {self.scenario.get().upper()} · {s['name']}\n\nNo atendidas por causa:\n{fail}\n\nFibra directa: {fmt(v['direct_fiber_km'])} km-fibra\nFibra PON: {fmt(v['pon_fiber_km'])} km-fibra\nAhorro frente a directa: {fmt(v['saving_pct'])}% (misma demanda atendida).\nCorredor troncal Dijkstra: {fmt(v['feeder_corridor_km'])} km\nReferencia Prim: {fmt(v['prim_reference_km'])} km de corredor (no ruta óptica).\n\nONU crítica · {opticaltxt}\n\nUn splitter por soporte y puerto. El modelo no confirma propiedad ni capacidad de postes. Los nuevos soportes son candidatos, no obras autorizadas. No se fuerza una falla óptica.\n\nClic en una vivienda o splitter para inspeccionar.")
 def power_text(self,i):
  r=self.result;s=r[self.scenario.get()];L=s['length'][i]/1000;lo,hi=CLASSES[r['cls']];return f"{fmt(L,3)} km\nPérdida física = α·L + splitter + conectores + empalmes\n= {r['alpha']:.2f}×{L:.3f} + {LOSSES[r['ratio']]:.1f} + 2×0,5 + 4×0,1\n= {fmt(s['physical'][i],2)} dB\nPérdida diseño = física + {fmt(r['engineering_margin'],1)} dB = {fmt(s['design'][i],2)} dB\nClase {r['cls']}: {lo:.0f}–{hi:.0f} dB (mínimo físico y máximo con margen).\nMargen restante: {fmt(s['margin'][i],2)} dB\nPropagación: {fmt(s['length'][i]/200,2)} µs\nCapacidad igualitaria estimada: {fmt(s['rate'][i],3)} Gb/s"
 def show_cluster(self,j):
  r=self.result;s=r[self.scenario.get()];c=next((c for c in s['clusters'] if c['index']==j),None)
  if c:self.set_detail(f"SPLITTER · {c['id']}\n\nSoporte: {'nuevo propuesto' if c['new'] else 'poste registrado OSM'}\nOcupación: {c['users']}/{c['capacity']} salidas ({fmt(c['occupancy'])}%)\nSalidas libres: {c['free']}\nCapacidad estimada por usuario: {fmt(c['gbps'],3)} Gb/s\nFeeder: {fmt(c['feeder_km'],2)} km\nDistancia máxima OLT–ONU: {fmt(c['max_km'],2)} km\nMargen óptico mínimo: {fmt(c['min_margin'],2)} dB\n\nSeleccionado a partir de grupos K-Means y evaluación de rutas, capacidad y presupuesto óptico.")
 def show_home(self,bi):
  r=self.result;s=r[self.scenario.get()];ii=np.flatnonzero(r['units']==bi);b=self.d.buildings[bi];text=f"{'PUNTO COMPLEMENTARIO' if self.d.supplement[bi] else 'EDIFICIO OSM'} {b['id']}\nTipo: {b['kind']} · {len(ii)} unidades seleccionadas\nAtendidas: {int(s['served'][ii].sum())}/{len(ii)}\nFuente: {b['unit_source']}\n\n"
  for i in ii[:8]:
   j=int(s['assignment'][i]);text+=f"Unidad {int(i)+1}: {s['reason'][i]}\n"
   if j>=0:text+=r['candidates'][j]['id']+'\n'+self.power_text(i)+'\n\n'
   elif np.isfinite(s['best_len'][i]):
    l=s['best_len'][i];p,z,m,_=optical(l,r['ratio'],r['cls'],alpha=r['alpha'],margin=r['engineering_margin']);text+=f"Ruta candidata más corta: {fmt(l/1000,2)} km; pérdida física {fmt(p,2)} dB; margen {fmt(m,2)} dB.\n\n"
  self.set_detail(text)
 def cluster_selected(self,e):
  if self.result and self.cluster_tree.selection():self.show_cluster(int(self.cluster_tree.selection()[0]))
 def home_selected(self,e):
  if self.result and self.home_tree.selection():self.show_home(int(self.result['units'][int(self.home_tree.selection()[0])]))
 def save(self):
  if not self.result:return
  folder=BASE/'outputs'/time.strftime('%Y%m%d_%H%M%S');r=self.result;export(self.d,r,folder);old=self.scenario.get();oldfilter=self.home_filter.get();self.home_filter.set('Todas');layer_vars=[self.show_split,self.show_olt,self.show_feeder,self.show_dist,self.show_available,self.show_context,self.show_names,self.show_gaps];old_layers=[v.get() for v in layer_vars];[v.set(True) for v in layer_vars[:-1]];self.show_gaps.set(False)
  with PdfPages(folder/'comparacion.pdf') as pdf:
   f=Figure(figsize=(11.7,8.3));ax=f.add_subplot();ax.axis('off');ax.text(0,1,'Planificación FTTH-PON | Valparaíso',fontsize=20,weight='bold',transform=ax.transAxes);ax.text(0,.94,f"XGS-PON {r['cls']} · 1:{r['ratio']} · {r['ports']} puertos · {len(r['units'])} unidades de demanda",fontsize=11,transform=ax.transAxes)
   dc=r.get('demand_config',{});ax.text(0,.89,f"Distribución: {dc.get('pattern','Aleatoria')} · Semilla: {dc.get('seed',42)} · Sin tipo: {'sí' if dc.get('include_unknown') else 'no'} · Ampliación: {'sí' if dc.get('include_supplement') else 'no'}",fontsize=10,transform=ax.transAxes);a,b=r['a']['summary'],r['b']['summary'];metrics=[('Atendidas','served'),('Sin servicio','unserved'),('Cobertura (%)','coverage'),('Splitters / puertos','ports'),('Postes OSM','existing'),('Nuevos soportes','new'),('Corredor (km)','corridor_km'),('Fibra PON (km-fibra)','pon_fiber_km'),('Fibra directa (km-fibra)','direct_fiber_km'),('Margen óptico mín. (dB)','worst_margin')];rows=[[label,fmt(a[key],2),fmt(b[key],2)] for label,key in metrics];t=ax.table(cellText=rows,colLabels=['Métrica','A · OSM','B · Mixto'],cellLoc='center',bbox=[0,.30,1,.57]);t.auto_set_font_size(False);t.set_fontsize(11);ax.text(0,.22,'Datos OSM locales. Edificios sin unidades conocidas: un punto de demanda por edificio.\nComparación heurística, no diseño certificado. Postes y trazados son candidatos.\nLa fibra directa se compara con la misma demanda atendida por cada escenario.\nLa ampliación, si se activa, incluye direcciones y puntos viales hipotéticos; no son viviendas verificadas.\nUIT-T G.9807.1 · © OpenStreetMap contributors.',fontsize=10,va='top',transform=ax.transAxes);pdf.savefig(f)
   for tag in ['a','b']:
    self.scenario.set(tag);self.draw(reset=True);self.figure.suptitle(r[tag]['name'],fontsize=12,y=.995);handles=[Line2D([0],[0],marker='*',color=RED,linestyle='None',label='OLT'),Line2D([0],[0],marker='D',color=BLUE,linestyle='None',label='Splitter OSM'),Line2D([0],[0],marker='D',color=PURPLE,linestyle='None',label='Splitter nuevo'),Line2D([0],[0],marker='o',color=GREEN,linestyle='None',label='Atendida'),Line2D([0],[0],marker='o',color=RED,linestyle='None',label='No atendida / parcial'),Line2D([0],[0],marker='o',color=AVAILABLE,linestyle='None',label='No seleccionado / contexto OSM'),Line2D([0],[0],marker='o',markerfacecolor='none',color=GOLD,linestyle='None',label='Ampliación estimada'),Line2D([0],[0],color=NAVY,label='Feeder'),Line2D([0],[0],color=BLUE,label='Distribución')];lg=self.ax.legend(handles=handles,loc='lower center',bbox_to_anchor=(.5,-.025),ncol=4,fontsize=8,frameon=False);pdf.savefig(self.figure,bbox_inches='tight');lg.remove();self.figure.suptitle('')
  self.scenario.set(old);self.home_filter.set(oldfilter);[v.set(x) for v,x in zip(layer_vars,old_layers)];self.refresh();self.last_folder=folder;self.status.set('Resultados guardados en '+str(folder));messagebox.showinfo('Exportado',str(folder));
  if sys.platform=='win32':os.startfile(folder)

if __name__=='__main__':App().mainloop()
