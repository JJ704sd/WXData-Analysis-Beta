"""Export a group conversation whose replies reference other local rows."""
from pathlib import Path
import tempfile
import unittest

from test_group_parsing import create_db, parse
from test_wecom_v94 import block, field


def create_quote_chain(folder):
    chat = 'R:quote-chain'
    start = 1700000000
    db = folder / 'db'
    db.mkdir()
    create_db(db / 'user.db', 'CREATE TABLE user_table(id INTEGER,name);', [])
    create_db(db / 'session.db', 'CREATE TABLE conversation_table(id TEXT,name);',
              [('INSERT INTO conversation_table VALUES (?,?)', [(chat, '合成群')])])

    def body(text):
        return block(field(1, text.encode()))

    def original(key):
        return field(3045, field(3, field(3, key.encode())))

    def reply(key, author, timestamp):
        source = field(1, author) + field(2, timestamp) + field(5, 2) + field(16, key.encode())
        return field(1002, field(1, source))

    rows = [
        (1, 11, body('USD 980'), original('A')),
        (2, 12, body('确认本周'), original('B') + reply('A', 11, start)),
        (3, 13, body('收到'), reply('B', 12, start + 1)),
        (4, 11, body('预计 15 kg') + bytes.fromhex('0a0801'), original('D')),
        (5, 12, body('请核对'), reply('D', 11, start + 3)),
    ]
    schema = ('CREATE TABLE message_table(message_id INTEGER,server_id INTEGER,sender_id INTEGER,'
              'conversation_id TEXT,content_type INTEGER,send_time INTEGER,content BLOB,extra_content BLOB)')
    create_db(db / 'message.db', schema, [('INSERT INTO message_table VALUES (?,?,?,?,?,?,?,?)', [
        (mid, 100 + mid, author, chat, 2, start + mid - 1, content, extra)
        for mid, author, content, extra in rows])])
    return chat


class WeComLocalQuoteTests(unittest.TestCase):
    def test_chain_and_partial_source_through_export(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            chat = create_quote_chain(folder)
            a, b, c, d, e = parse(folder, 'wecom', chat)
        self.assertEqual(c['parseStatus'], 'ok')
        for quote, original, sender, text in [(c['quote'], b, '12', '确认本周'),
                                              (c['quote']['message']['quote'], a, '11', 'USD 980')]:
            self.assertEqual(quote['sourceMessageId'], original['id'])
            self.assertEqual(quote['resolutionStatus'], 'linked_local_source')
            self.assertEqual((quote['message']['senderId'], quote['message']['text']), (sender, text))
        self.assertEqual((e['parseStatus'], e['decodeStatus']), ('partial_quote', 'partially_supported'))
        self.assertEqual(e['quote']['sourceMessageId'], d['id'])
        partial = e['quote']['message']
        self.assertEqual((partial['text'], partial['parseStatus']), ('预计 15 kg[后续文本未完整解析]', 'unsupported_text_blocks'))
