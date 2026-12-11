"""Exercise the upgraded parsers through the four existing DesktopSession routes."""
from contextlib import closing
from datetime import datetime
from hashlib import md5, sha256
from html import escape
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from offline_desktop import DesktopSession
from offline_review import REVIEW_CHECKS
from test_database_adapter import create_shard
from test_four_exports53 import CASES, source_fixture
from test_wecom_archive import pb


STAMP = 1700001000
ORIGINAL = b'USD 1087 per carton'


def wechat_rows(source, chat):
    filename = 'quote.txt'
    month = datetime.fromtimestamp(STAMP).strftime('%Y-%m')
    cache = source.parent / 'msg/attach' / md5(chat.encode()).hexdigest() / month / 'Rec'
    for folder, data in [('0', b'wrong amount'), ('1', ORIGINAL)]:
        path = cache / folder / 'File' / filename
        path.parent.mkdir(parents=True)
        path.write_bytes(data)
    note = '<dataitem datatype="1"><datadesc>占位说明</datadesc></dataitem>'
    attachment = (f'<dataitem datatype="8"><sourceusername>vendor</sourceusername><datatitle>{filename}</datatitle>'
                  f'<fullmd5>{md5(ORIGINAL).hexdigest()}</fullmd5></dataitem>')
    prefix = '<recordinfo><datalist count="1002">' + note * 1000 + attachment
    record = '<appmsg><type>19</type><recorditem>' + escape(prefix + '<dataitem') + '</recorditem></appmsg>'

    def notice(server, owner):
        return (f'<sysmsg><revokemsg><session>{owner}</session><newmsgid>{server}</newmsgid>'
                '<replacemsg>已撤回</replacemsg></revokemsg></sysmsg>')

    messages = [(201, 801, 1, 'USD 980'), (202, 802, 10000, notice(801, chat)),
                (203, 801, 1, 'USD 920'), (204, 804, 10000, notice(801, 'other@chatroom')),
                (205, 805, 1, 'USD 900'), (206, 806, 10000, notice(805, chat)), (207, 807, 49, record)]
    create_shard(source, relative='message/message_9.db', group=chat, rows=[
        {'local': local, 'server': server, 'type': kind, 'text': text, 'time': STAMP + index}
        for index, (local, server, kind, text) in enumerate(messages)])


def wecom_rows(source, chat):
    def body(text):
        return pb(1, pb(1, 0) + pb(2, pb(1, text)))

    def original(key):
        return pb(3045, pb(3, pb(3, key)))

    def reply(key, stamp):
        return pb(1002, pb(1, pb(1, 22) + pb(2, stamp) + pb(5, 2) + pb(16, key)))

    messages = [(201, body('USD 980'), original('A')),
                (202, body('确认本周'), original('B') + reply('A', STAMP)),
                (203, body('收到'), reply('B', STAMP + 1)),
                (204, body('预计 15 kg') + bytes.fromhex('0a0801'), original('D')),
                (205, body('请核对'), reply('D', STAMP + 3))]
    with closing(sqlite3.connect(source / 'message.db')) as db, db:
        db.executemany('INSERT INTO message_table VALUES(?,?,?,?,?,?,?,?,?,?,?)', [
            (mid, mid + 100, mid, 22, chat, 2, STAMP + i, 0, text, extra, b'')
            for i, (mid, text, extra) in enumerate(messages)])


class DesktopParserV96Tests(unittest.TestCase):
    def test_four_desktop_routes_preserve_originals(self):
        for client, mode in CASES:
            with self.subTest(client=client, mode=mode), TemporaryDirectory() as folder:
                base = Path(folder)
                config, chat, _ = source_fixture(base, client, mode, count=0)
                source = Path(config['sourceRoot'])
                if client == 'wechat' and source.name != 'db_storage':
                    source = source.rename(source.with_name('db_storage'))
                    config['sourceRoot'] = str(source)
                additions = wechat_rows if client == 'wechat' else wecom_rows
                additions(source, chat)

                session = DesktopSession(base / 'profile', client=client, conversation_mode=mode)
                # Substitute only OS account discovery. Exercise the original setup,
                # snapshot preparation and saved settings through the desktop session.
                config.pop('sourceRoot')
                with patch.object(session, 'scan', return_value={'accounts': [{'sourceRoot': str(source)}]}):
                    opened = session.automatic_setup(config)
                self.assertEqual(opened['setupMode'], 'reused_or_plaintext')
                self.assertIn(chat, [entry['id'] for entry in opened['groups']])
                review = session.prepare_review(chat, copy_media=True, load_view=False)
                result = session.confirm_export(review['review']['reviewId'],
                                                {key: True for key in REVIEW_CHECKS}, chat=chat)
                output = Path(result['output'])
                rows = {row['localId']: row for row in map(json.loads, (output/'messages.jsonl').read_bytes().splitlines())}
                if client == 'wechat':
                    self.assertEqual(rows[202]['revokeLinkStatus'], 'ambiguous_source')
                    self.assertEqual(rows[204]['revokeLinkStatus'], 'source_chat_conflict')
                    self.assertNotIn('revokedMessageId', rows[202])
                    self.assertNotIn('revokedMessageId', rows[204])
                    self.assertEqual(rows[206]['revokedMessageId'], rows[205]['id'])
                    record = rows[207]['record']
                    child = record['items'][-1]
                    self.assertEqual((record['status'], record['declaredCount'], child['part'], child['senderId']),
                                     ('incomplete_forward_record', 1002, '1000', 'vendor'))
                    self.assertEqual((output / child['asset']['path']).read_bytes(), ORIGINAL)
                    self.assertEqual(child['asset']['digest'], sha256(ORIGINAL).hexdigest())
                else:
                    quote = rows[203]['quote']
                    self.assertEqual(quote['sourceMessageId'], rows[202]['id'])
                    first = quote['message']['quote']['message']
                    self.assertEqual((first['id'], first['text'], first['senderId']), (rows[201]['id'], 'USD 980', '22'))
                    partial = rows[205]['quote']
                    self.assertEqual(partial['sourceMessageId'], rows[204]['id'])
                    self.assertEqual(partial['message']['text'], '预计 15 kg[后续文本未完整解析]')
                    self.assertEqual(rows[205]['parseStatus'], 'partial_quote')
