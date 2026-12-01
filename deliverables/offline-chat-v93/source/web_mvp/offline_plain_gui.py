"""Local operator workflow for plaintext archive packages."""
from argparse import Namespace
from datetime import datetime
import os
import webbrowser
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


def progress_text(event):
    stage = event.get('stage')
    if stage == 'parsing':
        return f"正在解析 {event['chatName']}，已处理 {event['processed']} 条消息。"
    if stage == 'finalizing':
        return f"已处理 {event['processed']} 条消息，正在写入预览。"
    if stage == 'attachment_text':
        return f"正在读取附件正文，已处理 {event.get('processedFiles', 0)} 个文件。"
    if stage == 'supplement_search':
        return f"正在核对补充附件，已检查 {event.get('filesChecked', 0)} 个文件。"
    if stage == 'media_search':
        return f"正在查找本地附件，已扫描 {event.get('files', 0)} 个文件。"
    return '正在准备复核材料…'


def build_window(window, client, mode):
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
    selector=ttk.Frame(panel)
    selector.grid(row=6,column=0,columnspan=3,sticky='ew',pady=(8,0))
    selector.columnconfigure(1,weight=1)
    query=tk.StringVar()
    ttk.Label(selector,text='按名称或 ID 筛选').grid(row=0,column=0,sticky='w',padx=(0,8))
    search=ttk.Entry(selector,textvariable=query)
    search.grid(row=0,column=1,sticky='ew')
    matches=tk.StringVar()
    ttk.Label(selector,textvariable=matches).grid(row=0,column=2,padx=(6,0))
    ttk.Label(selector,text='选择会话').grid(row=1,column=0,sticky='w')
    chats=ttk.Combobox(selector,state='readonly')
    chats.grid(row=1,column=1,columnspan=2,sticky='ew',pady=(4,0))
    actions=ttk.Frame(panel)
    actions.grid(row=7,column=0,columnspan=3,sticky='w',pady=10)
    checks={}
    review_widgets=[]
    for index,(key,label) in enumerate(REVIEW_CHECKS.items(),8):
        checks[key]=tk.BooleanVar()
        checkbox=ttk.Checkbutton(panel,text=label.replace('群名称与群 ID','会话名称与 ID'),variable=checks[key])
        checkbox.grid(row=index,column=0,columnspan=3,sticky='w')
        review_widgets.append(checkbox)
    status=tk.StringVar(value='选择副本和保存位置后读取会话。')
    ttk.Label(panel,textvariable=status,wraplength=600).grid(row=12,column=0,columnspan=3,sticky='ew',pady=8)
    ocr=tk.BooleanVar(); ocr_images=tk.BooleanVar()
    ttk.Checkbutton(panel,text='文档 OCR',variable=ocr).grid(row=13,column=0,sticky='w')
    ttk.Checkbutton(panel,text='聊天图片 OCR',variable=ocr_images).grid(row=13,column=1,sticky='w')
    records=[]; visible=[]; current={}; queue=Queue(); busy=False
    buttons={}
    def refresh(*_):
        output_ready=bool(values['output'].get().strip())
        allowed={'读取会话':bool(values['source'].get().strip()),
                 '解析':output_ready and chats.current() >= 0,
                 '预览':bool(current.get('preview')),
                 '只看待复核':bool(current.get('gaps')),
                 '正式导出':output_ready and bool(current.get('review')) and all(v.get() for v in checks.values()),
                 '打开导出目录':bool(current.get('export')), '供应商画像':output_ready}
        for label,button in buttons.items():
            button.state(['!disabled' if allowed[label] and not busy else 'disabled'])
        for widget in panel.winfo_children():
            if isinstance(widget,(ttk.Entry,ttk.Button,ttk.Checkbutton)):
                locked=busy or (widget in review_widgets and not current.get('review'))
                widget.state(['disabled' if locked else '!disabled'])
        search.state(['!disabled' if records and not busy else 'disabled'])
        chats.configure(state='readonly' if visible and not busy else 'disabled')
    def poll(callback):
        nonlocal busy
        while True:
            try: ok,value=queue.get_nowait()
            except Empty:
                window.after(100,lambda:poll(callback))
                return
            if ok is not None:
                break
            status.set(progress_text(value))
        busy=False
        refresh()
        if ok:callback(value)
        else:
            status.set('操作未完成，可核对输入后重试。')
            messagebox.showerror(title,str(value),parent=window)
        refresh()
    def task(action,callback,**args):
        nonlocal busy
        if busy:return
        busy=True
        refresh()
        status.set({'list':'正在读取会话…','prepare':'正在准备副本…','publish':'正在校验并写入正式导出…',
                    'speakers':'正在读取群发言人…','profile':'正在生成供应商画像…'}[action])
        def worker():
            try:queue.put((True,dispatch(Namespace(action=action,**args),client,mode,
                                        progress=lambda event:queue.put((None,event)))))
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
    def filter_chats(*_):
        term=query.get().strip().casefold()
        visible[:]=[item for item in records if term in item['name'].casefold() or term in item['id'].casefold()]
        chats['values']=[item['name']+' · '+item['id'] for item in visible]
        selected=next((i for i,item in enumerate(visible) if item['id']==current.get('chat')),None)
        if selected is not None:chats.current(selected)
        elif len(visible)==1:chats.current(0)
        else:chats.set('')
        matches.set(f'{len(visible)} / {len(records)} 个会话' if records else '')
        selection_changed()
        if records and not visible:status.set('没有匹配的会话，请更换名称或 ID。')
        elif records and chats.current()<0:status.set('请选择要解析的会话。')
    def listed(value):
        records[:]=value['conversations']
        current.clear()
        clear_review()
        query.set('')
        if not records:status.set(value.get('notice') or '这个副本没有可选会话。')
    def prepared(value):
        current['review']=value['review'];current['preview']=value['preview']
        current.pop('export',None)
        for flag in checks.values():flag.set(False)
        summary=value['summary']
        current['gaps'] = summary['affectedMessages']
        detail = (f"{current['gaps']} 条消息有 {summary['gapOccurrences']} 处内容缺口，可点“只看待复核”。"
                  if current['gaps'] else '本次解析没有记录到内容缺口，请预览并核对清单。')
        status.set(f"{summary['chat']['name']} 已解析 {summary['exportedRows']} 条。{detail}")
    def prepare():
        config=source()
        index=chats.current()
        if index<0:raise ValueError('请先读取当前来源的会话并选择一项。')
        review=output('复核')
        clear_review()
        task('prepare',prepared,**config,**date_args(),chat=visible[index]['id'],review=review,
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
    def review_gaps():
        uri = Path(current['preview']).resolve().as_uri() + '#review-only'
        if not webbrowser.open(uri):
            raise OSError('默认浏览器未打开。请点击“预览”，再选择“只看待复核”。')
    def guarded(action):
        def execute():
            if busy:return
            try:action()
            except (OSError,ValueError) as error:messagebox.showerror(title,str(error),parent=window)
        return execute
    for label,action in [('读取会话',lambda:task('list',listed,**source())),('解析',prepare),('预览',preview),
                         ('只看待复核',review_gaps),
                         ('正式导出',publish),('打开导出目录',lambda:os.startfile(current['export'])),('供应商画像',profile)]:
        button=buttons[label]=ttk.Button(actions,text=label,command=guarded(action))
        button.pack(side='left',padx=(0,5))
    def clear_review(*_):
        for key in ('review','preview','export','gaps'):current.pop(key,None)
        for flag in checks.values():flag.set(False)
        refresh()
    def selection_changed(*_):
        index=chats.current()
        key=visible[index]['id'] if index>=0 else None
        if current.get('chat')!=key:
            clear_review()
            current['chat']=key
            if key:status.set('已选择 '+visible[index]['name']+'，可开始解析。')
        refresh()
    def source_changed(*_):
        records.clear()
        current.clear()
        clear_review()
        query.set('')
        status.set('来源已变更，请重新读取会话。')
    for key in ('source','self_id'):
        values[key].trace_add('write',source_changed)
    def settings_changed(*_):
        clear_review()
        if current.get('chat'):status.set('解析设置已更改，请重新解析所选会话。')
    for key in ('attachments','start','end'):
        values[key].trace_add('write',settings_changed)
    for flag in (ocr,ocr_images):
        flag.trace_add('write',settings_changed)
    for flag in checks.values():flag.trace_add('write',refresh)
    values['output'].trace_add('write',refresh)
    query.trace_add('write',filter_chats)
    chats.bind('<<ComboboxSelected>>',selection_changed)
    refresh()
    window.protocol('WM_DELETE_WINDOW',lambda: messagebox.showinfo(title,'请等待本次操作结束。',parent=window) if busy else window.destroy())


def run(client,mode):
    window=tk.Tk()
    build_window(window,client,mode)
    window.mainloop()
