"""Read complete WeChat forward entries before a damaged XML tail."""
from hashlib import md5
from html import escape
from pathlib import Path
import tempfile
import unittest

from test_group_parsing import create_db, parse


class IncompleteWeChatForward(unittest.TestCase):
    def test_export_retains_only_closed_entries_with_their_sender(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            source = folder / 'db'
            source.mkdir()
            chat = 'rates@chatroom'
            table = 'Msg_' + md5(chat.encode()).hexdigest()
            create_db(source / 'contact.db', 'CREATE TABLE contact(username,nick_name);',
                      [('INSERT INTO contact VALUES (?,?)', [(chat, '报价群'), ('11', '转发人')])])
            create_db(source / 'session.db', 'CREATE TABLE SessionTable(username,sort_timestamp);',
                      [('INSERT INTO SessionTable VALUES (?,?)', [(chat, 1700000000)])])
            closed = ('<dataitem datatype="1"><sourceusername>vendor_17</sourceusername>'
                      '<datadesc>USD 84/箱</datadesc></dataitem>')
            # The second entry has closed fields but no closing dataitem element.
            unfinished = '<dataitem datatype="1"><datadesc>USD 99</datadesc>'
            inner = '<recordinfo><datalist count="2">' + closed + unfinished
            raw = '<appmsg><type>19</type><recorditem>' + escape(inner) + '</recorditem></appmsg>'
            create_db(source / 'message_0.db',
                      'CREATE TABLE Name2Id(user_name); INSERT INTO Name2Id VALUES ("11");'
                      f'CREATE TABLE {table}(local_id,server_id,local_type,create_time,real_sender_id,message_content);',
                      [(f'INSERT INTO {table} VALUES (?,?,?,?,?,?)', [(1, 101, 49, 1700000000, 1, raw)])])

            row, = parse(folder, 'wechat', chat)
            record = row['record']
            item, = record['items']
            self.assertEqual((row['parseStatus'], record['status']), ('incomplete_forward_record',) * 2)
            self.assertEqual((record['declaredCount'], record['count']), (2, 1))
            self.assertEqual((item['part'], item['senderId'], item['text']), ('0', 'vendor_17', 'USD 84/箱'))
            self.assertEqual(row['rawContent'], raw)
            preview = (folder / 'review/preview/chat.html').read_text('utf8')
            self.assertIn('USD 84/箱', preview)
            self.assertIn('原文声明 2 条，实际列出 1 条', preview)
            self.assertNotIn('USD 99', preview)


if __name__ == '__main__':
    unittest.main()
