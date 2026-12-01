"""Local operator workflow for plaintext archive packages."""
from argparse import Namespace
from datetime import datetime
import os
from pathlib import Path
from queue import Queue, Empty
from threading import Thread
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog

from offline_plain_app import VERSION, dispatch
from offline_review import REVIEW_CHECKS


def choose_speakers(parent, candidates):
    dialog = tk.Toplevel(parent)
    dialog.title('选择供应商的群发言人')
    dialog.transient(parent)
    body = ttk.Frame(dialog, padding=12)
    body.pack(fill='both', expand=True)
    ttk.Label(body, text='点选属于该供应商的账号，可多选。同名时请核对 ID。' if candidates
              else '所选时段没有可确认的群发言人，可仅整理上下文。').pack(anchor='w')
    listing = ttk.Frame(body)
    listing.pack(fill='both', expand=True, pady=8)
    members = tk.Listbox(listing, selectmode=tk.MULTIPLE, exportselection=False,
                         width=72, height=max(3, min(12, len(candidates))))
    scroll = ttk.Scrollbar(listing, orient='vertical', command=members.yview)
    members.configure(yscrollcommand=scroll.set)
    members.pack(side='left', fill='both', expand=True)
    scroll.pack(side='right', fill='y')
    for item in candidates:
        members.insert('end', f"{' / '.join(item['names'])}  ·  {item['senderId']}  ·  {item['messages']} 条")
    selected = None
    def finish(ids):
        nonlocal selected
        selected = ids
        dialog.destroy()
    def confirm():
        indices = members.curselection()
        if indices:
            finish([candidates[index]['senderId'] for index in indices])
        else:
            messagebox.showinfo('选择发言人', '请选择账号，或点击“仅整理上下文”。', parent=dialog)
    buttons = ttk.Frame(body)
    buttons.pack(anchor='e')
    ttk.Button(buttons, text='使用选中账号', command=confirm,
               state='normal' if candidates else 'disabled').pack(side='left')
    ttk.Button(buttons, text='仅整理上下文', command=lambda:finish([])).pack(side='left', padx=6)
    ttk.Button(buttons, text='取消', command=dialog.destroy).pack(side='left')
    dialog.bind('<Escape>', lambda _:dialog.destroy())
    dialog.grab_set()
    members.focus_set()
    parent.wait_window(dialog)
    return selected


def run(client,mode):
    window=tk.Tk()
    title=('个微' if client=='wechat' else '企微')+('群聊' if mode=='group' else '私聊')
    window.title(title+'离线解析 '+VERSION)
    panel=ttk.Frame(window,padding=16)
    panel.grid(sticky='nsew')
    window.columnconfigure(0,weight=1)
    panel.columnconfigure(1,weight=1)
    values={}
    def directory(label,key,row):
        value=values[key]=tk.StringVar()
        ttk.Label(panel,text=label).grid(row=row,column=0,sticky='w',pady=3)
        ttk.Entry(panel,textvariable=value,width=55).grid(row=row,column=1,sticky='ew')
        def choose():
            selected=filedialog.askdirectory(parent=window,title=label)
            if selected:value.set(selected)
        ttk.Button(panel,text='选择…',command=choose).grid(row=row,column=2,padx=(6,0))
    directory('明文 SQLite 副本','source',0)
    directory('附件目录（可选）','attachments',1)
    directory('保存位置','output',2)
    for row,key,label in [(3,'self_id','本人 ID（可选）'),(4,'start','开始日期 YYYY-MM-DD'),(5,'end','结束日期 YYYY-MM-DD')]:
        values[key]=tk.StringVar()
        ttk.Label(panel,text=label).grid(row=row,column=0,sticky='w',pady=3)
        ttk.Entry(panel,textvariable=values[key]).grid(row=row,column=1,sticky='ew')
    chats=ttk.Combobox(panel,state='readonly')
    chats.grid(row=6,column=1,sticky='ew')
    ttk.Label(panel,text='会话').grid(row=6,column=0,sticky='w')
    actions=ttk.Frame(panel)
    actions.grid(row=7,column=0,columnspan=3,sticky='w',pady=10)
    checks={}
    for index,(key,label) in enumerate(REVIEW_CHECKS.items(),8):
        checks[key]=tk.BooleanVar()
        ttk.Checkbutton(panel,text=label.replace('群名称与群 ID','会话名称与 ID'),variable=checks[key]).grid(row=index,column=0,columnspan=3,sticky='w')
    status=tk.StringVar(value='选择副本和保存位置后读取会话。')
    ttk.Label(panel,textvariable=status,wraplength=600).grid(row=12,column=0,columnspan=3,sticky='ew',pady=8)
    ocr=tk.BooleanVar(); ocr_images=tk.BooleanVar()
    ttk.Checkbutton(panel,text='文档 OCR',variable=ocr).grid(row=13,column=0,sticky='w')
    ttk.Checkbutton(panel,text='聊天图片 OCR',variable=ocr_images).grid(row=13,column=1,sticky='w')
    records=[]; current={}; queue=Queue(); busy=False
    def input_state(locked):
        for widget in panel.winfo_children():
            if isinstance(widget,(ttk.Entry,ttk.Button,ttk.Checkbutton)):
                widget.state(['disabled' if locked else '!disabled'])
    def poll(callback):
        nonlocal busy
        try: ok,value=queue.get_nowait()
        except Empty:
            window.after(100,lambda:poll(callback))
            return
        busy=False
        input_state(False)
        if ok:callback(value)
        else:
            status.set('操作未完成，可核对输入后重试。')
            messagebox.showerror(title,str(value),parent=window)
    def task(action,callback,**args):
        nonlocal busy
        if busy:return
        busy=True; input_state(True); status.set('处理中…')
        def worker():
            try:queue.put((True,dispatch(Namespace(action=action,**args),client,mode)))
            except Exception as exc:queue.put((False,exc))
        Thread(target=worker,daemon=True).start()
        window.after(100,lambda:poll(callback))
    def source():
        if not values['source'].get().strip():raise ValueError('请选择数据库副本。')
        return {k:values[k].get().strip() for k in ('source','attachments','self_id')}
    def output(prefix):
        if not values['output'].get().strip():raise ValueError('请选择保存位置。')
        return str(Path(values['output'].get())/(prefix+'-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f')))
    def date_args():return {k:values[k].get().strip() or None for k in ('start','end')}
    def listed(value):
        records[:]=value['conversations']
        current.clear(); current['source']=source()
        chats['values']=[item['name']+' · '+item['id'] for item in records]
        selection_changed()
        if records:chats.current(0)
        else:chats.set('')
        status.set(value.get('notice') or f'已读取 {len(records)} 个会话。')
    def prepared(value):
        current['review']=value['review'];current['preview']=value['preview']
        current.pop('export',None)
        for flag in checks.values():flag.set(False)
        status.set('已解析 '+str(value['summary']['exportedRows'])+' 条。请打开预览、核对清单，再正式导出。')
    def prepare():
        config=source()
        index=chats.current()
        if index<0 or current.get('source')!=config:raise ValueError('请先读取当前来源的会话并选择一项。')
        task('prepare',prepared,**config,**date_args(),chat=records[index]['id'],review=output('复核'),
             ocr=ocr.get(),ocr_images=ocr_images.get())
    def published(value):
        current['export']=value['output']
        status.set('已正式导出至 '+value['output'])
    def publish():
        if not current.get('review'):raise ValueError('请先解析并预览。')
        if not all(v.get() for v in checks.values()):raise ValueError('请逐项核对复核清单。')
        task('publish',published,review=current['review'],output=output('正式导出'),confirm=list(checks))
    def profile():
        export=current.get('export') or filedialog.askdirectory(parent=window,title='选择已复核的正式导出')
        if not export:return
        name=simpledialog.askstring(title,'供应商名称或标识',parent=window)
        if not name:return
        options = dict(export=export, supplier=name, output=output('供应商画像'), **date_args())
        def ready(value):
            counts = value['overview']
            status.set(f"时段内 {counts['datedMessages']} 条，归属供应商 {counts['attributedMessages']} 条。报告已保存至 {value['output']}")
            try:os.startfile(value['htmlFile'])
            except OSError as error:messagebox.showerror(title,str(error),parent=window)
        def choose(value):
            status.set('请选择属于该供应商的群发言人。')
            speakers = choose_speakers(window, value['speakers'])
            if speakers is None:
                status.set('已取消生成画像。')
            else:
                task('profile', ready, speaker=speakers, **options)
        if mode == 'group':
            task('speakers', choose, export=export, start=options['start'], end=options['end'])
        else:
            task('profile', ready, speaker=[], **options)
    def preview():
        if not current.get('preview'):raise ValueError('请先解析所选会话。')
        os.startfile(current['preview'])
    def guarded(action):
        def execute():
            if busy:return
            try:action()
            except (OSError,ValueError) as error:messagebox.showerror(title,str(error),parent=window)
        return execute
    for label,action in [('读取会话',lambda:task('list',listed,**source())),('解析',prepare),('预览',preview),('正式导出',publish),('供应商画像',profile)]:
        ttk.Button(actions,text=label,command=guarded(action)).pack(side='left',padx=(0,5))
    def selection_changed(*_):
        for key in ('review','preview','export'):current.pop(key,None)
        for flag in checks.values():flag.set(False)
    def source_changed(*_):
        records.clear()
        current.clear()
        chats.set('')
        chats['values'] = []
        selection_changed()
        status.set('来源已变更，请重新读取会话。')
    for key in ('source','attachments','self_id'):
        values[key].trace_add('write',source_changed)
    for key in ('start','end'):
        values[key].trace_add('write',selection_changed)
    for flag in (ocr,ocr_images):
        flag.trace_add('write',selection_changed)
    chats.bind('<<ComboboxSelected>>',selection_changed)
    window.protocol('WM_DELETE_WINDOW',lambda: messagebox.showinfo(title,'请等待本次操作结束。',parent=window) if busy else window.destroy())
    window.mainloop()
