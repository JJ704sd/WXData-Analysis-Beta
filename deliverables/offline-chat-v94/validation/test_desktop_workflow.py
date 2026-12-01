"""Exercise the desktop's Tk callbacks without showing windows or opening external files."""
from pathlib import Path
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'source' / 'web_mvp'))
import offline_plain_gui as gui


class DesktopWorkflow(unittest.TestCase):
    def test_filter_progress_review_and_switch(self):
        window = tk.Tk()
        window.withdraw()
        self.addCleanup(window.destroy)
        gate = threading.Event()
        self.addCleanup(gate.set)
        calls = []
        def dispatch(args, client, mode, *, progress):
            calls.append(args)
            if args.action == 'list':
                return {'conversations': [{'name': '同名群', 'id': 'R:first'}, {'name': '同名群', 'id': 'R:second'}]}
            if args.action == 'prepare':
                progress({'stage': 'parsing', 'chatName': '同名群', 'processed': 2})
                if not gate.wait(4):
                    raise TimeoutError('UI did not display progress')
                return {'review': 'review', 'preview': 'preview', 'summary': {
                    'chat': {'name': '同名群'}, 'exportedRows': 3, 'affectedMessages': 1, 'gapOccurrences': 2}}
            return {'output': 'export'}

        with patch.object(gui, 'dispatch', dispatch), patch.object(gui.os, 'startfile') as opened:
            gui.build_window(window, 'wecom', 'group')
            panel, = window.winfo_children()
            selector, actions = [child for child in panel.winfo_children() if isinstance(child, ttk.Frame)]
            boxes = [child for child in panel.winfo_children() if isinstance(child, ttk.Checkbutton)][:4]
            entries = [child for child in panel.winfo_children() if isinstance(child, ttk.Entry)]
            search, chats = [child for child in selector.winfo_children() if isinstance(child, ttk.Entry)]
            buttons = {b['text']: b for b in actions.winfo_children()}
            def enabled(name):
                return buttons[name].instate(['!disabled'])
            def wait_for(condition):
                deadline = time.monotonic() + 4
                while not condition() and time.monotonic() < deadline:
                    window.update()
                    time.sleep(.01)
                self.assertTrue(condition())
            def displayed(fragment):
                return any(fragment in str(w['text']) for w in panel.winfo_children() if isinstance(w, ttk.Label))
            self.assertFalse(enabled('读取会话'))
            entries[0].insert(0, '合成库')
            entries[2].insert(0, '合成输出')
            buttons['读取会话'].invoke()
            wait_for(lambda: len(chats['values']) == 2)
            self.assertFalse(enabled('解析'))
            search.insert(0, 'SECOND')
            self.assertTrue(enabled('解析'))
            buttons['解析'].invoke()
            wait_for(lambda: displayed('已处理 2 条'))
            self.assertTrue(search.instate(['disabled']) and chats.instate(['disabled']))
            self.assertFalse(enabled('预览'))
            gate.set()
            wait_for(lambda: enabled('预览'))
            self.assertEqual(calls[-1].chat, 'R:second')
            self.assertTrue(displayed('1 条消息'))
            self.assertTrue(displayed('2 处内容缺口'))
            with patch.object(gui.webbrowser, 'open') as navigate:
                buttons['只看待复核'].invoke()
                self.assertEqual(navigate.call_args.args, (gui.Path('preview').resolve().as_uri() + '#review-only',))
            for box in boxes[:-1]:
                box.invoke()
            self.assertFalse(enabled('正式导出'))
            boxes[-1].invoke()
            buttons['正式导出'].invoke()
            wait_for(lambda: enabled('打开导出目录'))
            buttons['打开导出目录'].invoke()
            opened.assert_called_once_with('export')
            search.delete(0, 'end')
            self.assertTrue(enabled('预览'))
            chats.current(0)
            chats.event_generate('<<ComboboxSelected>>')
            window.update()
            self.assertFalse(any(enabled(name) for name in ('预览', '只看待复核', '正式导出', '打开导出目录')))
            search.insert(0, 'absent')
            self.assertFalse(enabled('解析'))
            self.assertTrue(displayed('没有匹配'))


if __name__ == '__main__':
    unittest.main()
