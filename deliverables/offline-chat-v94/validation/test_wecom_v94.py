"""WeCom group exports with a truncated forward or text body."""
from pathlib import Path
import tempfile
import unittest

from test_group_parsing import create_db, parse
from wecom_content import typed_message


def varint(value):
    result = bytearray()
    while value >= 128:
        result.append((value & 127) | 128)
        value >>= 7
    result.append(value)
    return bytes(result)


def field(tag, value):
    if isinstance(value, int):
        return varint(tag * 8) + varint(value)
    return varint(tag * 8 + 2) + varint(len(value)) + value


def block(parts):
    return field(1, field(1, 0) + field(2, parts))


class WeComPartialContentTests(unittest.TestCase):
    def test_partial_forward_keeps_complete_entries_through_export(self):
        def entry(sender, text):
            message = block(field(1, text.encode()))
            return field(1, field(1, sender) + field(2, 1700000000) + field(5, 2) + field(101, message))

        intact = field(2, '运费确认'.encode()) + entry(11, 'USD 980') + entry(12, '15 kg')
        chat = 'R:freight'
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            db = folder / 'db'
            db.mkdir()
            create_db(db / 'user.db', 'CREATE TABLE user_table(id INTEGER,name);', [])
            create_db(db / 'session.db', 'CREATE TABLE conversation_table(id TEXT,name);',
                      [('INSERT INTO conversation_table VALUES (?,?)', [(chat, '合成群')])])
            schema = ('CREATE TABLE message_table(message_id INTEGER,server_id INTEGER,sender_id INTEGER,'
                      'conversation_id TEXT,content_type INTEGER,send_time INTEGER,content BLOB)')
            create_db(db / 'message.db', schema, [('INSERT INTO message_table VALUES (?,?,?,?,?,?,?)', [
                (1, 1, 10, chat, 4, 1700000000, intact), (2, 2, 10, chat, 4, 1700000001, intact + b'\x0a\x08\x01')])])
            complete, partial = parse(folder, 'wecom', chat)
        self.assertEqual(complete['parseStatus'], 'ok')
        self.assertEqual(partial['parseStatus'], 'incomplete_forward_record')
        record = partial['record']
        self.assertEqual((record['title'], record['status'], record['count']), ('运费确认', 'incomplete_forward_record', 2))
        self.assertEqual(record['items'], complete['record']['items'])
        self.assertEqual([(item['senderId'], item['text']) for item in record['items']], [('11', 'USD 980'), ('12', '15 kg')])

    def test_nested_text_gap_keeps_framed_value_and_separates_link_fragments(self):
        tail = b'\x0a\x08\x01'
        data = block(field(1, b'USD 980 https://example.invalid') + tail) + block(field(1, b'/rates'))
        parsed = typed_message(data, 2)
        self.assertEqual(parsed['text'], 'USD 980 https://example.invalid[文本片段未完整解析]/rates')
        self.assertEqual((parsed['links'], parsed['parseStatus']), ([], 'unsupported_text_blocks'))
