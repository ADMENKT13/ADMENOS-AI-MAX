import base64, json, os, platform, queue, re, shutil, subprocess, sys, threading, time, urllib.error, urllib.request, webbrowser
from datetime import datetime
from pathlib import Path
from urllib.parse import quote_plus
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

APP_NAME = 'ADMENOS AI MAX 2.0'
RECOMMENDED_MODEL = 'qwen3-vl:2b'
DEFAULTS = {'language':'ru-RU','speak_replies':True,'theme':'ADMENOS','ollama_url':'http://localhost:11434','ollama_model':'','animations':True,'wake_word':True}
THEMES = {
 'ADMENOS': {'bg':'#151719','panel':'#1d303a','panel2':'#111315','card':'#202326','accent':'#f2e500','accent2':'#8bd5f0','text':'#f4f4f2','muted':'#9da9ad','good':'#75d6a3','warn':'#ffc857'}
}

def app_data_dir():
    root = Path(os.environ.get('APPDATA', str(Path.home()))) / 'ADMENOS AI MAX'
    root.mkdir(parents=True, exist_ok=True)
    return root
CFG = app_data_dir() / 'config.json'
MEMORY = CFG.parent / 'memory.json'
def load_config():
    try: return {**DEFAULTS, **json.loads(CFG.read_text(encoding='utf-8'))}
    except Exception: return DEFAULTS.copy()
def save_config(data): CFG.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
def load_memory():
    try:
        data=json.loads(MEMORY.read_text(encoding='utf-8'))
        return data if isinstance(data,list) else []
    except Exception: return []
def save_memory(data): MEMORY.write_text(json.dumps(data[-60:], ensure_ascii=False, indent=2), encoding='utf-8')
def run_hidden(args, timeout=90):
    return subprocess.run(args, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=timeout,
                          creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))

PS_SCAN = r"""
$ErrorActionPreference='SilentlyContinue'
$all=Get-CimInstance Win32_PnPEntity
$signed=Get-CimInstance Win32_PnPSignedDriver
$result=foreach($d in $all){
 $drv=$signed|Where-Object{$_.DeviceID -eq $d.PNPDeviceID}|Select-Object -First 1
 $ids=(Get-PnpDeviceProperty -InstanceId $d.PNPDeviceID -KeyName 'DEVPKEY_Device_HardwareIds' -ErrorAction SilentlyContinue).Data
 [pscustomobject]@{Name=[string]$d.Name;DeviceID=[string]$d.PNPDeviceID;Status=[string]$d.Status;ErrorCode=[int]$d.ConfigManagerErrorCode;Manufacturer=[string]$d.Manufacturer;DriverProvider=[string]$drv.DriverProviderName;DriverVersion=[string]$drv.DriverVersion;HardwareId=[string](($ids|Select-Object -First 1))}
}
ConvertTo-Json -InputObject @($result) -Depth 4 -Compress
"""

class DriverPanel(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, bg=app.c['bg']); self.app=app; self.devices=[]
        self.build()
    def build(self):
        a=self.app; c=a.c
        a.page_title(self,'Драйверы и устройства','Показываем, что Windows видит на компьютере. Здесь ничего не устанавливается автоматически.')
        bar=tk.Frame(self,bg=c['bg']); bar.pack(fill='x',pady=(0,10))
        a.button(bar,'Проверить устройства',self.scan,True).pack(side='left',padx=(0,8))
        a.button(bar,'Открыть Центр обновления Windows',self.open_update).pack(side='left',padx=4)
        a.button(bar,'Сделать резервную копию…',self.backup).pack(side='right')
        self.summary=a.label(self,'Нажми «Проверить устройства». Проверка только читает сведения Windows.',10,False,c['muted']); self.summary.pack(anchor='w',pady=(0,8))
        wrap=tk.Frame(self,bg=c['panel'],highlightbackground=c['card'],highlightthickness=1); wrap.pack(fill='both',expand=True)
        cols=('name','state','provider','version','hardware')
        style=ttk.Style(); style.theme_use('clam'); style.configure('Treeview',background=c['panel'],foreground=c['text'],fieldbackground=c['panel'],rowheight=29,borderwidth=0)
        style.configure('Treeview.Heading',background=c['card'],foreground=c['text'],font=('Segoe UI',9,'bold'),relief='flat')
        style.map('Treeview',background=[('selected',c['accent'])],foreground=[('selected','#ffffff')])
        self.table=ttk.Treeview(wrap,columns=cols,show='headings',selectmode='browse')
        heads={'name':'Устройство','state':'Что сообщает Windows','provider':'Производитель','version':'Версия','hardware':'Код устройства'}
        widths={'name':220,'state':115,'provider':130,'version':105,'hardware':250}
        for k in cols: self.table.heading(k,text=heads[k]); self.table.column(k,width=widths[k],minwidth=75,stretch=k in ('name','hardware'))
        sy=ttk.Scrollbar(wrap,orient='vertical',command=self.table.yview); sx=ttk.Scrollbar(wrap,orient='horizontal',command=self.table.xview)
        self.table.configure(yscrollcommand=sy.set,xscrollcommand=sx.set); self.table.grid(row=0,column=0,sticky='nsew'); sy.grid(row=0,column=1,sticky='ns'); sx.grid(row=1,column=0,sticky='ew')
        wrap.rowconfigure(0,weight=1); wrap.columnconfigure(0,weight=1)
        bottom=tk.Frame(self,bg=c['bg']); bottom.pack(fill='x',pady=(10,0))
        a.button(bottom,'Найти сведения в интернете',self.search_vendor).pack(side='left')
        a.label(bottom,'Совет: сначала проверь Центр обновления Windows.',8,False,c['muted']).pack(side='right')
    def scan(self):
        if os.name!='nt': messagebox.showerror('Недоступно','Диагностика драйверов работает в Windows 10/11.',parent=self); return
        self.summary.config(text='Проверяю список устройств Windows…'); threading.Thread(target=self._worker,daemon=True).start()
    def _worker(self):
        try:
            p=run_hidden(['powershell.exe','-NoLogo','-NoProfile','-NonInteractive','-ExecutionPolicy','RemoteSigned','-Command',PS_SCAN],120)
            if p.returncode: raise RuntimeError((p.stderr or p.stdout or 'Ошибка PowerShell')[:1000])
            data=json.loads(p.stdout.strip() or '[]'); self.after(0,lambda:self.show(data))
        except Exception as e: self.after(0,lambda error=str(e):self.summary.config(text='Ошибка сканирования: '+error[:180]))
    def show(self,data):
        self.devices=data if isinstance(data,list) else [data]; self.table.delete(*self.table.get_children()); problems=0
        for i,d in enumerate(self.devices):
            code=int(d.get('ErrorCode') or 0); status=(d.get('Status') or '').lower()
            if code==0 and status=='ok': state='Работает'
            elif code==28: state='Нет драйвера'; problems+=1
            elif code: state=f'Ошибка {code}'; problems+=1
            else: state=d.get('Status') or 'Неизвестно'; problems += state.lower()!='ok'
            self.table.insert('','end',iid=str(i),values=(d.get('Name') or 'Неизвестно',state,d.get('DriverProvider') or d.get('Manufacturer') or '—',d.get('DriverVersion') or '—',d.get('HardwareId') or d.get('DeviceID') or '—'))
        self.summary.config(text=f'Найдено устройств: {len(self.devices)}     •     Требуют внимания: {problems}')
    def selected(self):
        s=self.table.selection()
        if not s: messagebox.showinfo('Выбор устройства','Сначала выбери устройство в таблице.',parent=self); return None
        return self.devices[int(s[0])]
    def search_vendor(self):
        d=self.selected()
        if d:
            q=(d.get('HardwareId') or d.get('Name') or '')+' official driver support'
            webbrowser.open('https://www.google.com/search?q='+quote_plus(q))
    def open_update(self):
        try: os.startfile('ms-settings:windowsupdate')
        except Exception: webbrowser.open('ms-settings:windowsupdate')
    def backup(self):
        folder=filedialog.askdirectory(title='Папка для резервной копии драйверов',parent=self)
        if not folder:return
        dest=Path(folder)/'ADMENOS-Driver-Backup'; dest.mkdir(parents=True,exist_ok=True)
        try:
            p=run_hidden(['pnputil.exe','/export-driver','*',str(dest)],300)
            if p.returncode==0: messagebox.showinfo('Готово',f'Резервная копия создана:\n{dest}',parent=self)
            else: messagebox.showerror('Ошибка',(p.stdout+'\n'+p.stderr)[-1500:],parent=self)
        except Exception as e: messagebox.showerror('Ошибка',str(e),parent=self)
class Assistant:
    def __init__(self,root):
        self.root=root; self.cfg=load_config(); self.events=queue.Queue(); self.history=load_memory(); self.listening=False; self.awaiting_voice_until=0; self.busy=False; self.tts=None; self.page=None; self.cached_models=[]; self.reply_generation=0; self.nav_buttons={}
        try:
            import pyttsx3; self.tts=pyttsx3.init(); self.tts.setProperty('rate',175)
        except Exception: pass
        self.apply_theme(); self.build(); self.root.after(120,self.poll); self.root.protocol('WM_DELETE_WINDOW',self.close)
    def apply_theme(self): self.c=THEMES['ADMENOS']
    def label(self,parent,text,size=10,bold=False,fg=None,bg=None):
        return tk.Label(parent,text=text,bg=bg or parent.cget('bg'),fg=fg or self.c['text'],font=('Segoe UI',size,'bold' if bold else 'normal'))
    def button(self,parent,text,fn,primary=False):
        bg=self.c['accent'] if primary else self.c['card']; fg='#151719' if primary else self.c['text']
        b=tk.Button(parent,text=text,command=fn,bg=bg,fg=fg,activebackground='#fff12e' if primary else self.c['panel'],activeforeground=fg,relief='flat',bd=0,cursor='hand2',font=('Segoe UI',10,'bold' if primary else 'normal'),padx=13,pady=9)
        if not primary:
            b.bind('<Enter>',lambda e:e.widget.configure(bg='#303438'))
            b.bind('<Leave>',lambda e:e.widget.configure(bg=self.c['card']))
        return b
    def card(self,parent,title,body,color=None):
        c=self.c; box=tk.Frame(parent,bg=c['card'],highlightbackground='#303438',highlightthickness=1); tk.Label(box,text=title,bg=c['card'],fg=color or c['accent'],font=('Segoe UI',10,'bold')).pack(anchor='w',padx=16,pady=(14,6)); tk.Label(box,text=body,bg=c['card'],fg=c['text'],font=('Segoe UI',12),wraplength=300,justify='left').pack(anchor='w',padx=16,pady=(0,15)); return box
    def page_title(self,parent,title,subtitle):
        top=tk.Frame(parent,bg=self.c['bg']); top.pack(fill='x',pady=(0,18)); self.label(top,title,23,True).pack(anchor='w'); self.label(top,subtitle,10,False,self.c['muted']).pack(anchor='w',pady=(4,0))
    def build(self):
        c=self.c; self.root.title(APP_NAME); self.root.geometry('1380x860'); self.root.minsize(1080,700); self.root.configure(bg=c['bg'])
        head=tk.Frame(self.root,bg='#111315',height=68); head.pack(fill='x'); head.pack_propagate(False)
        tk.Label(head,text='ADMENOS',bg='#111315',fg=c['accent'],font=('Segoe UI',20,'bold')).pack(side='left',padx=22)
        tk.Label(head,text='AI MAX 2.0   /   ЛОКАЛЬНЫЙ ПОМОЩНИК',bg='#111315',fg=c['muted'],font=('Segoe UI',9,'bold')).pack(side='left',padx=8)
        self.status=tk.Label(head,text='●  ПРОВЕРКА ИИ…',bg='#111315',fg=c['warn'],font=('Segoe UI',9,'bold')); self.status.pack(side='right',padx=22)
        shell=tk.Frame(self.root,bg=c['bg']); shell.pack(fill='both',expand=True,padx=14,pady=14)
        side=tk.Frame(shell,bg=c['panel'],width=220); side.pack(side='left',fill='y',padx=(0,14)); side.pack_propagate(False)
        avatar=tk.Frame(side,bg=c['accent'],width=56,height=56); avatar.pack(anchor='w',padx=18,pady=(20,8)); avatar.pack_propagate(False); tk.Label(avatar,text='A',bg=c['accent'],fg='#151719',font=('Segoe UI',23,'bold')).place(relx=.5,rely=.5,anchor='center')
        tk.Label(side,text='ADMENOS AI',bg=c['panel'],fg=c['text'],font=('Segoe UI',12,'bold')).pack(anchor='w',padx=18)
        tk.Label(side,text='Локальный режим',bg=c['panel'],fg=c['muted'],font=('Segoe UI',9)).pack(anchor='w',padx=18,pady=(2,18))
        tk.Label(side,text='РАБОЧЕЕ МЕСТО',bg=c['panel'],fg=c['muted'],font=('Segoe UI',8,'bold')).pack(anchor='w',padx=18,pady=(4,7))
        nav=[('home','▰  Обзор',self.show_home),('agent','✧  ИИ-агент',self.show_agent),('pc','▦  Компьютер',self.show_pc),('drivers','⚙  Драйверы',self.show_drivers),('scenarios','⌘  Сценарии',self.show_scenarios),('memory','▤  Память',self.show_memory)]
        for slug,name,fn in nav:
            b=self.button(side,name,fn); b.pack(fill='x',padx=10,pady=3); self.nav_buttons[slug]=b
        tk.Frame(side,bg='#31434b',height=1).pack(fill='x',padx=16,pady=12)
        self.listen_btn=self.button(side,'🎙  Начать голосовой ввод',self.toggle_listening,True); self.listen_btn.pack(fill='x',padx=10,pady=4)
        self.button(side,'⚙  Настройки',self.settings).pack(fill='x',padx=10,pady=3,side='bottom')
        self.content=tk.Frame(shell,bg=c['bg']); self.content.pack(side='left',fill='both',expand=True)
        self.show_home(); self.root.after(250,self.check_ollama)
    def clear(self,slug=None):
        if slug:
            self.current_page=slug
            for key,button in self.nav_buttons.items():button.configure(bg=self.c['accent'] if key==slug else self.c['card'],fg='#151719' if key==slug else self.c['text'])
        self.reply_generation+=1
        old=self.page; new=tk.Frame(self.content,bg=self.c['bg']); self.page=new
        if old and old.winfo_exists() and self.cfg.get('animations',True):
            old.place(x=0,y=0,relwidth=1,relheight=1); new.place(x=24,y=0,relwidth=1,relheight=1); self._slide(old,new,0)
        else:
            if old and old.winfo_exists():old.destroy()
            new.place(x=0,y=0,relwidth=1,relheight=1)
        return new
    def _slide(self,old,new,step):
        if not new.winfo_exists():return
        if step>=4:
            if old.winfo_exists():old.destroy()
            new.place_configure(x=0); return
        new.place_configure(x=24-(step+1)*6)
        if old.winfo_exists():old.place_configure(x=-(step+1)*6)
        self.root.after(16,lambda:self._slide(old,new,step+1))
    def show_home(self):
        p=self.clear('home'); c=self.c; self.page_title(p,'Главная','Коротко о помощнике и состоянии компьютера.')
        row=tk.Frame(p,bg=c['bg']); row.pack(fill='x',pady=(0,14))
        model=self.cfg.get('ollama_model') or 'Модель не выбрана'
        for title,body,col in [('ИИ-АГЕНТ',model,c['accent']),('ДРАЙВЕРЫ','Проверка устройств Windows',c['accent2']),('ПАМЯТЬ','Локальные диалоги',c['good'])]: self.card(row,title,body,col).pack(side='left',fill='x',expand=True,padx=(0,10))
        lower=tk.Frame(p,bg=c['bg']); lower.pack(fill='both',expand=True)
        welcome=tk.Frame(lower,bg=c['card'],highlightbackground='#303438',highlightthickness=1); welcome.pack(side='left',fill='both',expand=True,padx=(0,10))
        self.label(welcome,'ТВОЙ ИИ-ПОМОЩНИК',9,True,c['accent']).pack(anchor='w',padx=22,pady=(22,8)); self.label(welcome,'Спроси — и поручай\nпростые задачи.',24,True).pack(anchor='w',padx=22)
        self.label(welcome,'Локальный агент отвечает через выбранную модель и может открывать только разрешённые приложения, выполнять поиск и читать базовые сведения о ПК.',11,False,c['muted']).pack(anchor='w',padx=22,pady=(12,18))
        self.button(welcome,'Открыть ИИ-агента',self.show_agent,True).pack(anchor='w',padx=22,pady=(0,22))
        info=tk.Frame(lower,bg=c['panel'],width=270); info.pack(side='right',fill='y'); info.pack_propagate(False)
        self.label(info,'БЫСТРЫЕ РАЗДЕЛЫ',9,True,c['muted']).pack(anchor='w',padx=16,pady=(18,10))
        for text,fn in [('Сведения о компьютере',self.show_pc),('Проверить драйверы',self.show_drivers),('Настроить приложение',self.settings)]:self.button(info,text,fn).pack(fill='x',padx=12,pady=5)
        note=self.label(info,'ИИ работает локально через Ollama. Для ответов сначала установи Ollama и загрузи модель.',9,False,c['muted']); note.configure(wraplength=230,justify='left'); note.pack(anchor='w',padx=16,pady=18)
    def show_agent(self):
        p=self.clear('agent'); c=self.c; self.page_title(p,'ИИ-агент','Ответы и инструменты работают через локальную модель Ollama.')
        box=tk.Frame(p,bg=c['card'],highlightbackground='#303438',highlightthickness=1); box.pack(fill='both',expand=True)
        toolbar=tk.Frame(box,bg=c['card']); toolbar.pack(fill='x',padx=14,pady=(12,5))
        self.label(toolbar,'Диалог сохраняется только в папке приложения на этом компьютере.',9,False,c['muted']).pack(side='left')
        self.button(toolbar,'Разобрать изображение…',self.choose_image).pack(side='right')
        self.chat=tk.Text(box,bg='#121416',fg=c['text'],insertbackground=c['text'],relief='flat',wrap='word',font=('Segoe UI',10),padx=18,pady=14,state='disabled'); self.chat.pack(fill='both',expand=True,padx=14,pady=8)
        self.chat.tag_configure('name',foreground=c['accent'],font=('Segoe UI',9,'bold')); self.chat.tag_configure('user',foreground=c['accent2'],font=('Segoe UI',9,'bold')); self.chat.tag_configure('tool',foreground=c['muted'],font=('Segoe UI',9,'italic'))
        if self.history:
            for m in self.history[-20:]:self._append_message(m.get('role'),m.get('content',''),animate=False)
        else:self._append_message('assistant','Привет! Я локальный агент ADMENOS. Подключи модель в Настройках, чтобы начать диалог.')
        bottom=tk.Frame(box,bg=c['card']); bottom.pack(fill='x',padx=14,pady=(4,14))
        self.entry=tk.Entry(bottom,bg='#292d30',fg=c['text'],insertbackground=c['text'],relief='flat',font=('Segoe UI',11)); self.entry.pack(side='left',fill='x',expand=True,ipady=12,padx=(0,8)); self.entry.bind('<Return>',lambda e:self.send())
        self.send_btn=self.button(bottom,'Отправить',self.send,True); self.send_btn.pack(side='right'); self.entry.focus_set()
    def show_pc(self):
        p=self.clear('pc'); c=self.c; self.page_title(p,'Компьютер','Справочная информация, полученная средствами Windows.')
        data=self.pc_summary(); grid=tk.Frame(p,bg=c['bg']); grid.pack(fill='x')
        for title,key in [('СИСТЕМА','system'),('ВЕРСИЯ','release'),('ПРОЦЕССОР','processor'),('СВОБОДНО НА ДИСКЕ','disk')]: self.card(grid,title,data[key],c['accent2']).pack(side='left',fill='x',expand=True,padx=(0,9),pady=4)
        note=tk.Frame(p,bg=c['panel']); note.pack(fill='x',pady=18); self.label(note,'Сведения только для просмотра. Приложение не меняет параметры Windows.',10,False,c['muted']).pack(anchor='w',padx=16,pady=16)
    def show_drivers(self):
        p=self.clear('drivers'); self.driver_panel=DriverPanel(p,self); self.driver_panel.pack(fill='both',expand=True)
    def show_scenarios(self):
        p=self.clear('scenarios'); c=self.c; self.page_title(p,'Сценарии','Сохраняй часто повторяемые запросы агенту и запускай их вручную.')
        bar=tk.Frame(p,bg=c['bg']); bar.pack(fill='x',pady=(0,12)); self.button(bar,'＋  Новый сценарий',self.add_scenario,True).pack(side='left')
        entries=self.cfg.get('scenarios',[])
        if not entries:self.label(p,'Пока нет сценариев. Создай запрос, например: «Открой браузер и калькулятор».',11,False,c['muted']).pack(anchor='w',pady=18)
        for i,item in enumerate(entries):
            card=tk.Frame(p,bg=c['card']); card.pack(fill='x',pady=5); self.label(card,item.get('name','Сценарий'),12,True).pack(side='left',padx=14,pady=12); self.button(card,'Запустить',lambda text=item.get('prompt',''):self.run_scenario(text),True).pack(side='right',padx=6,pady=6); self.button(card,'Удалить',lambda n=i:self.remove_scenario(n)).pack(side='right',padx=6,pady=6)
    def add_scenario(self):
        from tkinter import simpledialog
        name=simpledialog.askstring('Новый сценарий','Как его назвать?',parent=self.root)
        if not name:return
        prompt=simpledialog.askstring('Действия сценария','Что агент должен сделать? (действия ограничены безопасными инструментами)',parent=self.root)
        if not prompt:return
        self.cfg.setdefault('scenarios',[]).append({'name':name.strip(),'prompt':prompt.strip()}); save_config(self.cfg); self.show_scenarios()
    def remove_scenario(self,index):
        items=self.cfg.get('scenarios',[])
        if 0<=index<len(items):items.pop(index); save_config(self.cfg); self.show_scenarios()
    def run_scenario(self,prompt):self.show_agent(); self.root.after(100,lambda:self.ask_agent(prompt))
    def show_memory(self):
        p=self.clear('memory'); c=self.c; self.page_title(p,'Память','История диалогов хранится локально в файле memory.json.')
        self.button(p,'Очистить историю…',self.clear_memory).pack(anchor='w',pady=(0,12))
        view=tk.Text(p,bg='#121416',fg=c['text'],relief='flat',wrap='word',font=('Segoe UI',10),padx=16,pady=14,state='normal'); view.pack(fill='both',expand=True)
        for m in self.history[-60:]:view.insert('end',('Ты' if m.get('role')=='user' else 'ADMENOS')+': '+m.get('content','')+'\n\n')
        view.configure(state='disabled')
    def clear_memory(self):
        if messagebox.askyesno('Очистить историю','Удалить сохранённые диалоги на этом компьютере?',parent=self.root):self.history=[]; save_memory([]); self.show_memory()
    def settings(self):
        c=self.c; win=tk.Toplevel(self.root); win.title('Настройки ADMENOS'); win.geometry('620x740'); win.minsize(580,700); win.configure(bg=c['bg']); win.transient(self.root); win.grab_set()
        body=tk.Frame(win,bg=c['bg']); body.pack(fill='both',expand=True,padx=24,pady=20); self.page_title(body,'Настройки','Измени параметры и нажми «Применить» или «Готово».')
        vars={}
        for key,title,val in [('ollama_url','Адрес Ollama',self.cfg.get('ollama_url','http://localhost:11434')),('ollama_model','Название установленной модели',self.cfg.get('ollama_model',''))]:
            self.label(body,title,10,True,c['muted']).pack(anchor='w',pady=(10,4)); v=tk.StringVar(value=val); vars[key]=v
            if key=='ollama_model':model_box=ttk.Combobox(body,textvariable=v,values=self.cached_models); model_box.pack(fill='x',ipady=5)
            else:tk.Entry(body,textvariable=v,bg='#292d30',fg=c['text'],insertbackground=c['text'],relief='flat').pack(fill='x',ipady=8)
        model_intro=self.label(body,'Скачай готовую модель для ADMENOS. Она работает на этом компьютере через Ollama и поддерживает чат, инструменты агента и изображения.',9,False,c['muted']); model_intro.configure(wraplength=540,justify='left'); model_intro.pack(anchor='w',pady=(5,5))
        setup_box=tk.Frame(body,bg=c['panel'],highlightbackground='#303438',highlightthickness=1); setup_box.pack(fill='x',pady=(2,8))
        self.label(setup_box,'Модель ADMENOS • около 1,9 ГБ',10,True,c['accent']).pack(anchor='w',padx=12,pady=(10,3))
        download_note=self.label(setup_box,'Загрузка начнётся только после нажатия. Понадобится интернет и свободное место на диске.',9,False,c['muted']); download_note.configure(wraplength=520,justify='left'); download_note.pack(anchor='w',padx=12,pady=(0,7))
        model_hint=self.label(setup_box,'Сначала убедись, что Ollama установлена и запущена.',9,False,c['muted']); model_hint.pack(anchor='w',padx=12,pady=(0,6))
        download_bar=ttk.Progressbar(setup_box,mode='determinate',maximum=100); download_bar.pack(fill='x',padx=12,pady=(0,8))
        model_actions=tk.Frame(setup_box,bg=c['panel']); model_actions.pack(fill='x',padx=10,pady=(0,9))
        download_btn=self.button(model_actions,'Скачать модель ADMENOS',None,True); download_btn.pack(side='left',padx=(0,6))
        self.button(model_actions,'Скачать Ollama',lambda:webbrowser.open('https://ollama.com/download/windows')).pack(side='left',padx=4)
        self.button(model_actions,'Найти модели',lambda:self.refresh_models(model_hint,vars['ollama_model'],vars['ollama_url'].get(),model_box)).pack(side='right')
        def download_model():
            base=vars['ollama_url'].get().strip().rstrip('/')
            if not base.startswith(('http://','https://')):
                model_hint.config(text='В адресе Ollama укажи http:// или https://.'); return
            download_btn.config(state='disabled'); download_bar['value']=0
            model_hint.config(text='Подключаюсь к Ollama…')
            threading.Thread(target=self._pull_recommended_model,args=(base,model_hint,download_bar,download_btn,vars['ollama_model'],model_box),daemon=True).start()
        download_btn.config(command=download_model)
        language=tk.StringVar(value=self.cfg.get('language','ru-RU')); self.label(body,'Язык распознавания речи',10,True,c['muted']).pack(anchor='w',pady=(8,4)); ttk.Combobox(body,textvariable=language,state='readonly',values=['ru-RU','en-US','he-IL']).pack(anchor='w',fill='x'); vars['language']=language
        speak=tk.BooleanVar(value=self.cfg.get('speak_replies',True)); animations=tk.BooleanVar(value=self.cfg.get('animations',True)); wake=tk.BooleanVar(value=self.cfg.get('wake_word',True))
        tk.Checkbutton(body,text='Озвучивать ответы',variable=speak,bg=c['bg'],fg=c['text'],selectcolor=c['panel'],activebackground=c['bg']).pack(anchor='w',pady=(12,2)); tk.Checkbutton(body,text='Анимации перехода и печати ответа',variable=animations,bg=c['bg'],fg=c['text'],selectcolor=c['panel'],activebackground=c['bg']).pack(anchor='w',pady=2); tk.Checkbutton(body,text='Голосовая команда начинается со слова «Адменос»',variable=wake,bg=c['bg'],fg=c['text'],selectcolor=c['panel'],activebackground=c['bg']).pack(anchor='w',pady=2)
        speech_note=self.label(body,'Распознавание речи использует интернет-службу Google и работает только после нажатия кнопки микрофона.',9,False,c['muted']); speech_note.configure(wraplength=500,justify='left'); speech_note.pack(anchor='w',pady=(5,0))
        def apply(close=False):
            self.cfg.update(ollama_url=vars['ollama_url'].get().strip().rstrip('/'),ollama_model=vars['ollama_model'].get().strip(),language=language.get(),speak_replies=speak.get(),animations=animations.get(),wake_word=wake.get()); save_config(self.cfg); self.apply_theme(); self.refresh_page(); self.check_ollama()
            if close:win.destroy()
            else:model_hint.config(text='Настройки применены.')
        buttons=tk.Frame(win,bg=c['panel']); buttons.pack(fill='x',side='bottom',padx=0,pady=0)
        self.button(buttons,'Отмена',win.destroy).pack(side='right',padx=(4,18),pady=12); self.button(buttons,'Применить',lambda:apply(False)).pack(side='right',padx=4,pady=12); self.button(buttons,'Готово',lambda:apply(True),True).pack(side='right',padx=4,pady=12)
    def refresh_page(self):
        current=getattr(self,'current_page','home'); {'home':self.show_home,'agent':self.show_agent,'pc':self.show_pc,'drivers':self.show_drivers,'scenarios':self.show_scenarios,'memory':self.show_memory}.get(current,self.show_home)()
    def refresh_models(self,label,var,url=None,model_box=None):
        label.config(text='Проверяю Ollama…'); threading.Thread(target=lambda:self._load_models(label,var,url,model_box),daemon=True).start()
    def _pull_recommended_model(self,base,label,progress,button,model_var,model_box):
        try:
            request=urllib.request.Request(base+'/api/pull',data=json.dumps({'model':RECOMMENDED_MODEL,'stream':True}).encode('utf-8'),headers={'Content-Type':'application/json'},method='POST')
            with urllib.request.urlopen(request,timeout=60) as response:
                while True:
                    line=response.readline()
                    if not line:break
                    item=json.loads(line.decode('utf-8'))
                    if item.get('error'):raise RuntimeError(item['error'])
                    status=item.get('status','Загружаю модель…'); total=item.get('total'); completed=item.get('completed')
                    if total:
                        percent=max(0,min(100,int(completed*100/total)))
                        message=f'{status}: {completed/1024**3:.2f} / {total/1024**3:.2f} ГБ ({percent}%)'
                    else:percent=0; message=status
                    self.root.after(0,lambda p=percent,m=message:self._update_model_download(label,progress,button,p,m))
            self.root.after(0,lambda:self._finish_model_download(label,progress,button,model_var,model_box,base))
        except Exception as exc:
            detail=str(exc)
            if isinstance(exc,urllib.error.URLError):detail='Ollama не отвечает. Установи её по кнопке выше, запусти и повтори загрузку.'
            self.root.after(0,lambda msg=detail:self._fail_model_download(label,progress,button,msg))
    def _update_model_download(self,label,progress,button,value,message):
        if not label.winfo_exists():return
        progress['value']=value; label.config(text=message)
    def _finish_model_download(self,label,progress,button,model_var,model_box,base):
        if not label.winfo_exists():return
        progress['value']=100; model_var.set(RECOMMENDED_MODEL)
        try:
            data=json.loads(urllib.request.urlopen(base+'/api/tags',timeout=8).read().decode('utf-8'))
            models=[m.get('name','') for m in data.get('models',[]) if m.get('name')]
            self.cached_models=models
            if model_box.winfo_exists():model_box.configure(values=models)
        except Exception:pass
        label.config(text='Модель загружена. Нажми «Применить» или «Готово», чтобы подключить её.')
        button.config(state='normal')
    def _fail_model_download(self,label,progress,button,error):
        if not label.winfo_exists():return
        label.config(text='Не удалось загрузить модель: '+error[:180]); button.config(state='normal')
    def _load_models(self,label,var,url=None,model_box=None):
        try:
            base=(url or self.cfg['ollama_url']).strip().rstrip('/'); req=urllib.request.Request(base+'/api/tags',headers={'Content-Type':'application/json'}); data=json.loads(urllib.request.urlopen(req,timeout=4).read().decode('utf-8')); models=[m.get('name','') for m in data.get('models',[]) if m.get('name')]
        except Exception:models=None
        self.root.after(0,lambda:self.models_loaded(label,var,model_box,models))
    def models_loaded(self,label,var,model_box,models):
        if not label.winfo_exists():return
        if models is None:label.config(text='Ollama не отвечает. Запусти его и повтори проверку.'); return
        self.cached_models=models; label.config(text=('Модели: '+', '.join(models[:4])) if models else 'Ollama запущен, но моделей пока нет.')
        if model_box and model_box.winfo_exists():model_box.configure(values=models)
        if models and not var.get():var.set(models[0])
        self.show_status(bool(models))
    def check_ollama(self):
        def worker():
            try:
                req=urllib.request.Request(self.cfg['ollama_url'].rstrip('/')+'/api/tags'); data=json.loads(urllib.request.urlopen(req,timeout=3).read().decode('utf-8')); models=[m.get('name','') for m in data.get('models',[]) if m.get('name')]; self.events.put(('connection',models))
            except Exception:self.events.put(('connection',[]))
        threading.Thread(target=worker,daemon=True).start()
    def pc_summary(self):
        free=shutil.disk_usage(Path.home()).free; version=platform.version().split('.')
        return {'system':platform.system(),'release':platform.release()+' (сборка '+version[-1]+')','processor':platform.processor() or platform.machine(),'disk':str(round(free/1024**3,1))+' ГБ свободно на диске пользователя'}
    def show_status(self,connected):
        configured=bool(self.cfg.get('ollama_model')) and self.cfg.get('ollama_model') in self.cached_models
        if connected and configured:self.status.config(text='●  ИИ ГОТОВ',fg=self.c['good'])
        elif connected:self.status.config(text='●  ВЫБЕРИ МОДЕЛЬ В НАСТРОЙКАХ',fg=self.c['warn'])
        else:self.status.config(text='●  МОДЕЛЬ НЕ ПОДКЛЮЧЕНА',fg=self.c['warn'])
    def endpoint(self,path):return self.cfg.get('ollama_url','http://localhost:11434').rstrip('/')+path
    def request_ollama(self,payload):
        req=urllib.request.Request(self.endpoint('/api/chat'),data=json.dumps(payload,ensure_ascii=False).encode('utf-8'),headers={'Content-Type':'application/json'},method='POST')
        with urllib.request.urlopen(req,timeout=180) as response:return json.loads(response.read().decode('utf-8'))
    def agent_tools(self):
        return [
          {'type':'function','function':{'name':'get_time','description':'Показать текущее время и дату на компьютере.','parameters':{'type':'object','properties':{},'required':[]}}},
          {'type':'function','function':{'name':'get_pc_summary','description':'Прочитать краткие сведения о Windows и свободном месте на диске. Ничего не меняет.','parameters':{'type':'object','properties':{},'required':[]}}},
          {'type':'function','function':{'name':'open_app','description':'Открыть одно приложение только из списка: browser, youtube, calculator, notepad, explorer, steam.','parameters':{'type':'object','properties':{'app':{'type':'string','enum':['browser','youtube','calculator','notepad','explorer','steam']}},'required':['app']}}},
          {'type':'function','function':{'name':'web_search','description':'Открыть веб-поиск с заданным запросом в браузере.','parameters':{'type':'object','properties':{'query':{'type':'string'}},'required':['query']}}}
        ]
    def run_agent_tool(self,name,args):
        if name=='get_time':return datetime.now().strftime('Сейчас %H:%M, %d.%m.%Y.')
        if name=='get_pc_summary':
            d=self.pc_summary(); return 'Система: {system} {release}; процессор: {processor}; {disk}.'.format(**d)
        if name=='web_search':
            query=str(args.get('query','')).strip()[:300]
            if not query:return 'Не задан поисковый запрос.'
            webbrowser.open('https://www.google.com/search?q='+quote_plus(query)); return 'Открыл поиск в браузере по запросу: '+query
        if name=='open_app':
            app=args.get('app'); allowed={'browser':lambda:webbrowser.open('https://www.google.com'),'youtube':lambda:webbrowser.open('https://www.youtube.com'),'calculator':lambda:subprocess.Popen(['calc.exe']),'notepad':lambda:subprocess.Popen(['notepad.exe']),'explorer':lambda:subprocess.Popen(['explorer.exe']),'steam':lambda:os.startfile('steam://open/main')}
            if app not in allowed:return 'Это приложение не входит в разрешённый список.'
            if os.name!='nt' and app not in ('browser','youtube'):return 'Запуск этого приложения доступен только в Windows.'
            try:allowed[app](); return 'Команда запуска передана приложению: '+app
            except Exception:return 'Не удалось открыть приложение. Возможно, оно не установлено.'
        return 'Инструмент не разрешён.'
    def ask_agent(self,raw,image_path=None):
        if self.busy:return
        self.add('Ты',raw)
        model=self.cfg.get('ollama_model','').strip()
        if not model:
            answer=self.run_offline_command(raw)
            if image_path:answer='Для разбора изображений нужна vision-модель Ollama. Установи её и выбери в Настройках.'
            self.history.extend([{'role':'user','content':raw},{'role':'assistant','content':answer}]); save_memory(self.history); self.add(APP_NAME,answer,animate=True); return
        self.busy=True; self.status.config(text='●  ДУМАЮ…',fg=self.c['accent']);
        if hasattr(self,'send_btn') and self.send_btn.winfo_exists():self.send_btn.config(state='disabled')
        if hasattr(self,'chat') and self.chat.winfo_exists():self.add(APP_NAME,'Готовлю ответ…',animate=False)
        threading.Thread(target=self._agent_worker,args=(raw,image_path,model),daemon=True).start()
    def _agent_worker(self,raw,image_path,model):
        try:
            msgs=[{'role':'system','content':'Ты ADMENOS — полезный русскоязычный локальный ИИ-агент. Отвечай ясно и кратко. Для действий используй только перечисленные инструменты. Не утверждай, что выполнил действие, пока инструмент не подтвердил результат. Не проси и не выполняй команды оболочки, установку/удаление программ и драйверов, изменение Windows, выключение компьютера, удаление файлов или отправку сообщений. Для опасных задач откажись и объясни безопасный вариант.'}]
            msgs.extend(self.history[-12:]); user={'role':'user','content':raw}
            if image_path:
                user['images']=[base64.b64encode(Path(image_path).read_bytes()).decode('ascii')]
                msgs[0]['content']+=' Пользователь приложил изображение для анализа. Описывай только видимое; если модель не поддерживает vision, честно сообщи об этом.'
            msgs.append(user); payload={'model':model,'messages':msgs,'stream':False,'tools':[] if image_path else self.agent_tools()}
            answer=''; tool_events=[]
            for _ in range(4):
                data=self.request_ollama(payload); message=data.get('message',{}); calls=message.get('tool_calls') or []; answer=message.get('content','').strip()
                if not calls:break
                payload['messages'].append(message)
                for call in calls:
                    fn=call.get('function',{}); name=fn.get('name',''); args=fn.get('arguments') or {}; result=self.run_agent_tool(name,args); payload['messages'].append({'role':'tool','name':name,'content':result}); tool_events.append(result)
            if not answer:answer='Модель не вернула текстовый ответ.'
            self.history.extend([{'role':'user','content':raw},{'role':'assistant','content':answer}]); save_memory(self.history)
            self.events.put(('answer',(answer,tool_events)))
        except urllib.error.URLError:self.events.put(('answer',('Не удалось подключиться к Ollama. Проверь, что программа запущена и адрес в настройках верный.',[])))
        except Exception as exc:self.events.put(('answer',('Не получилось получить ответ от модели: '+str(exc)[:300],[])))
    def _append_message(self,role,text,animate=False):
        if not hasattr(self,'chat') or not self.chat.winfo_exists():return
        who='Ты' if role=='user' else APP_NAME; tag='user' if role=='user' else 'name'; self.chat.configure(state='normal'); self.chat.insert('end',who+'\n',tag)
        if animate and self.cfg.get('animations',True):
            self.reply_generation+=1; token=self.reply_generation; self.chat.insert('end',''); self._type_chars(text,0,token)
        else:self.chat.insert('end',text+'\n\n')
        self.chat.see('end'); self.chat.configure(state='disabled')
    def _type_chars(self,text,index,token):
        if token!=self.reply_generation or not self.chat.winfo_exists():return
        self.chat.configure(state='normal'); stop=min(index+5,len(text)); self.chat.insert('end',text[index:stop]); self.chat.see('end'); self.chat.configure(state='disabled')
        if stop<len(text):self.root.after(10,lambda:self._type_chars(text,stop,token))
        else:self.chat.configure(state='normal'); self.chat.insert('end','\n\n'); self.chat.configure(state='disabled')
    def add(self,who,text,animate=False):self._append_message('user' if who=='Ты' else 'assistant',text,animate)
    def speak(self,text):
        if self.cfg.get('speak_replies') and self.tts:
            def work():
                try:self.tts.say(text); self.tts.runAndWait()
                except Exception:pass
            threading.Thread(target=work,daemon=True).start()
    def send(self):
        if not hasattr(self,'entry') or not self.entry.winfo_exists():return
        raw=self.entry.get().strip(); self.entry.delete(0,'end')
        if raw:self.ask_agent(raw)
    def choose_image(self):
        path=filedialog.askopenfilename(title='Выбери изображение или снимок экрана',filetypes=[('Изображения','*.png *.jpg *.jpeg *.webp')],parent=self.root)
        if not path:return
        if Path(path).stat().st_size>20*1024*1024:
            messagebox.showwarning('Изображение слишком большое','Выбери изображение размером до 20 МБ.',parent=self.root); return
        from tkinter import simpledialog
        prompt=simpledialog.askstring('Что нужно рассмотреть?','Например: «Опиши, что видно на снимке». Для анализа нужна vision-модель.',initialvalue='Опиши, что видно на этом изображении.',parent=self.root)
        if prompt:self.ask_agent(prompt,path)
    def run_offline_command(self,raw):
        cmd=raw.lower().strip()
        if any(x in cmd for x in ('который час','сколько времени','время')):return 'Сейчас '+datetime.now().strftime('%H:%M')+'.'
        if any(x in cmd for x in ('какая дата','какое число','сегодняшняя дата')):return 'Сегодня '+datetime.now().strftime('%d.%m.%Y')+'.'
        if cmd.startswith(('поиск ','найди ','загугли ')):
            q=cmd.split(' ',1)[1].strip(); webbrowser.open('https://www.google.com/search?q='+quote_plus(q)); return 'Открыл веб-поиск.'
        apps={'youtube':'youtube','steam':'steam','браузер':'browser','google':'browser','блокнот':'notepad','калькулятор':'calculator','проводник':'explorer','файлы':'explorer'}
        for key,app in apps.items():
            if key in cmd:
                try:return self.run_agent_tool('open_app',{'app':app})
                except Exception:return 'Не удалось открыть приложение. Проверь, установлено ли оно.'
        if any(x in cmd for x in ('привет','здравствуй')):return 'Привет! Я ADMENOS. Подключи локальную модель в настройках, чтобы включить ИИ-диалог.'
        return 'ИИ-модель не подключена. Установи Ollama, загрузи локальную модель и выбери её в Настройках.'
    def toggle_listening(self):
        if self.listening:self.listening=False; self.listen_btn.config(text='🎙  Начать голосовой ввод'); self.status.config(text='●  ОСТАНОВЛЕНО',fg=self.c['muted']); return
        self.listening=True; self.listen_btn.config(text='■  Остановить прослушивание'); self.status.config(text='●  СЛУШАЮ',fg=self.c['warn']); threading.Thread(target=self.listen_loop,daemon=True).start()
    def listen_loop(self):
        try:
            import speech_recognition as sr
            recog=sr.Recognizer()
            with sr.Microphone() as mic:
                recog.adjust_for_ambient_noise(mic,duration=.6)
                while self.listening:
                    try:audio=recog.listen(mic,timeout=1,phrase_time_limit=7)
                    except sr.WaitTimeoutError:continue
                    try:
                        phrase=recog.recognize_google(audio,language=self.cfg.get('language','ru-RU'))
                        if not self.cfg.get('wake_word',True):self.events.put(('command',phrase)); continue
                        match=re.search(r'\bадменос\b',phrase,re.IGNORECASE)
                        if match:
                            command=(phrase[:match.start()]+' '+phrase[match.end():]).strip(' ,.!?')
                            if command:self.events.put(('command',command)); self.awaiting_voice_until=0
                            else:self.awaiting_voice_until=time.monotonic()+8; self.events.put(('status','●  СЛУШАЮ КОМАНДУ'))
                        elif time.monotonic()<=self.awaiting_voice_until:self.events.put(('command',phrase)); self.awaiting_voice_until=0
                        else:self.events.put(('status','●  СКАЖИ «АДМЕНОС»'))
                    except sr.UnknownValueError:self.events.put(('status','●  НЕ РАССЛЫШАЛ'))
                    except sr.RequestError:self.events.put(('error','Не удалось связаться с сервисом распознавания речи.')); break
        except Exception as exc:self.events.put(('error','Не удалось включить микрофон: '+str(exc)[:250]))
        self.listening=False; self.events.put(('stopped',None))
    def poll(self):
        try:
            while True:
                kind,value=self.events.get_nowait()
                if kind=='command':
                    if self.current_page!='agent':self.show_agent()
                    self.ask_agent(value)
                elif kind=='answer':
                    answer,tools=value; self.busy=False; self.show_status(bool(self.cached_models))
                    if hasattr(self,'send_btn') and self.send_btn.winfo_exists():self.send_btn.config(state='normal')
                    if hasattr(self,'chat') and self.chat.winfo_exists():
                        if tools:
                            for result in tools:self.chat.configure(state='normal'); self.chat.insert('end','Действие: '+result+'\n','tool'); self.chat.configure(state='disabled')
                        self.add(APP_NAME,answer,animate=True)
                    self.speak(answer)
                elif kind=='connection':self.cached_models=value; self.show_status(bool(value))
                elif kind=='status':self.status.config(text=value,fg=self.c['warn'])
                elif kind=='error':messagebox.showerror('Голосовой ввод',value,parent=self.root)
                elif kind=='stopped':self.listen_btn.config(text='🎙  Начать голосовой ввод'); self.status.config(text='●  ОСТАНОВЛЕНО',fg=self.c['muted'])
        except queue.Empty:pass
        self.root.after(120,self.poll)
    def close(self):self.listening=False; self.root.destroy()

if __name__=='__main__':
    if platform.system()!='Windows': print(APP_NAME+' предназначен для Windows 10/11.')
    root=tk.Tk(); Assistant(root); root.mainloop()
