"""Forwarded webpage fields through the group review export."""
from hashlib import md5
from html import escape
from pathlib import Path
import tempfile
import unittest

from test_group_parsing import create_db, parse


class ForwardedWebCards(unittest.TestCase):
    def test_nested_card_and_unreadable_cover(self):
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
            items = ('<dataitem datatype="5"><sourceusername>vendor_17</sourceusername>'
                     '<weburlitem><title>船期公告</title><desc>盐田周五截关</desc>'
                     '<link>https://example.invalid/cutoff</link></weburlitem></dataitem>'
                     '<dataitem datatype="5"><weburlitem><thumburl>https://example.invalid/cover.png</thumburl>'
                     '</weburlitem></dataitem>'
                     '<dataitem datatype="5"><datatitle>旧版字段</datatitle><weburl>https://example.invalid/flat</weburl>'
                     '<weburlitem><link>https://example.invalid/flat</link></weburlitem></dataitem>')
            inner = '<recordinfo><datalist count="3">' + items + '</datalist></recordinfo>'
            message = '<appmsg><type>19</type><recorditem>' + escape(inner) + '</recorditem></appmsg>'
            create_db(source / 'message_0.db',
                      'CREATE TABLE Name2Id(user_name); INSERT INTO Name2Id VALUES ("11");'
                      f'CREATE TABLE {table}(local_id,server_id,local_type,create_time,real_sender_id,message_content);',
                      [(f'INSERT INTO {table} VALUES (?,?,?,?,?,?)', [(1, 101, 49, 1700000000, 1, message)])])

            row, = parse(folder, 'wechat', chat)
            readable, cover, flat = row['record']['items']
            self.assertEqual((readable['senderId'], readable['title'], readable['text'], readable['description']),
                             ('vendor_17', '船期公告', '盐田周五截关', '盐田周五截关'))
            self.assertEqual((readable['parseStatus'], readable['links']), ('ok', ['https://example.invalid/cutoff']))
            self.assertEqual((cover['parseStatus'], cover['links']), ('unsupported_link_fields', []))
            self.assertEqual((flat['text'], flat['links']), ('旧版字段', ['https://example.invalid/flat']))
            self.assertEqual(row['parseStatus'], 'partially_supported')
            preview = (folder / 'review/preview/chat.html').read_text('utf8')
            self.assertIn('盐田周五截关', preview)
            self.assertIn('href="https://example.invalid/cutoff"', preview)
            self.assertNotIn('href="https://example.invalid/cover.png"', preview)


if __name__ == '__main__':
    unittest.main()
