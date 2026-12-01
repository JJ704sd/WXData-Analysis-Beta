"""A parsed WeChat record supplies the exact attachment at each part."""
from datetime import datetime
from hashlib import md5, sha256
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from test_group_parsing import create_db, parse
from windows_media import descriptor


class ForwardedMedia(TestCase):
    def test_verified_originals_at_high_and_nested_parts(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            db = root / 'db/db_storage'
            db.mkdir(parents=True)
            chat, stamp = 'files@chatroom', 1700000000
            key = md5(chat.encode()).hexdigest()
            month = datetime.fromtimestamp(stamp).strftime('%Y-%m')
            cache = db.parent / 'msg/attach' / key / month / 'Rec'
            prices = (b'USD 141.00', b'USD 252.00')
            for i, data in enumerate(prices):
                file = cache / str(i) / 'File/quote.txt'
                file.parent.mkdir(parents=True)
                file.write_bytes(data)

            def item(data):
                return ('<dataitem datatype="8"><datatitle>quote.txt</datatitle>'
                        f'<fullmd5>{md5(data).hexdigest()}</fullmd5></dataitem>')
            def record(items):
                return '<recordinfo><datalist>' + items + '</datalist></recordinfo>'

            nested = item(prices[1])
            for _ in range(6):
                nested = '<dataitem datatype="17"><recordxml>' + record(nested) + '</recordxml></dataitem>'
            items = '<dataitem datatype="1"><datadesc>note</datadesc></dataitem>' * 1000
            payload = record(items + item(prices[0]) + nested + item(b'missing'))
            xml = '<appmsg><type>19</type><recorditem>' + escape(payload) + '</recorditem></appmsg>'
            table = 'Msg_' + key
            create_db(db / 'contact.db', 'CREATE TABLE contact(username,nick_name);',
                      [('INSERT INTO contact VALUES (?,?)', [(chat, 'Files')])])
            create_db(db / 'session.db', 'CREATE TABLE SessionTable(username,sort_timestamp);',
                      [('INSERT INTO SessionTable VALUES (?,?)', [(chat, stamp)])])
            create_db(db / 'message_0.db', 'CREATE TABLE Name2Id(user_name); INSERT INTO Name2Id VALUES ("vendor");'
                      f'CREATE TABLE {table}(local_id,server_id,local_type,create_time,real_sender_id,message_content);',
                      [(f'INSERT INTO {table} VALUES (?,?,?,?,?,?)', [(1, 101, 49, stamp, 1, xml)])])
            with patch('windows_media.xml_root', side_effect=AssertionError('attachment reread parent XML')):
                row, = parse(root, 'wechat', chat)
            high, deep, missing = row['record']['items'][-3:]
            for _ in range(6):
                deep, = deep['record']['items']
            for node, part, data in [(high, '1000', prices[0]), (deep, '1001.0.0.0.0.0.0', prices[1])]:
                self.assertEqual(node['part'], part)
                asset = node['asset']
                self.assertEqual((asset['status'], asset['digest']), ('ready', sha256(data).hexdigest()))
                self.assertEqual((root / 'review/preview' / asset['path']).read_bytes(), data)
                self.assertEqual(descriptor({'kind': 'record', '_raw': xml}, part),
                                 ('file', 'quote.txt', md5(data).hexdigest()))
            self.assertEqual(missing['asset']['status'], 'pending')
            self.assertNotIn('path', missing['asset'])
