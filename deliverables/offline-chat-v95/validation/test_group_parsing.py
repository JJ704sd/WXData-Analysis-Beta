"""Focused source regressions. Run with the standalone source dependencies installed."""
from argparse import Namespace
from contextlib import closing
from hashlib import md5
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'source' / 'web_mvp'))
from offline_plain_app import prepare


def create_db(path, schema, inserts):
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript(schema)
        for sql, rows in inserts:
            db.executemany(sql, rows)


def parse(folder, client, chat, review='review', start='2023-11-15'):
    args = Namespace(source=str(folder / 'db'), chat=chat, review=str(folder / review),
                     self_id='10', start=start, end='2023-11-15',
                     attachments=None, ocr=False, ocr_images=False)
    prepare(args, client, 'group')
    return [json.loads(line) for line in (folder / review / 'preview/messages.jsonl').read_bytes().splitlines()]


class GroupParsingTests(unittest.TestCase):
    def test_transfer_amount_and_memo_remain_verbatim(self):
        from offline_content import interpret
        def transfer(fields):
            return interpret('<appmsg><type>2000</type><title>转账</title><wcpayinfo>' + fields + '</wcpayinfo></appmsg>', 49)
        full = transfer('<feedesc>￥1,280.50</feedesc><pay_memo>运费 &lt;A仓&gt;</pay_memo>')
        self.assertEqual(full['payment'], {'amountText': '￥1,280.50', 'memo': '运费 <A仓>'})
        self.assertEqual(full['text'], '转账\n卡片金额：￥1,280.50\n转账备注：运费 <A仓>')
        partial = transfer('<pay_memo>可能是 1,000</pay_memo>')
        self.assertEqual((partial['payment']['amountText'], partial['parseStatus']), ('', 'transfer_amount_unavailable'))

    def test_only_complete_wecom_text_blocks_survive_truncation(self):
        from wecom_content import fields, typed_message
        block = bytes.fromhex('0a0b080012070a055553442032')  # text block containing USD 2
        result = typed_message(block + bytes.fromhex('0a0b0800'), 2)
        self.assertEqual(result['text'], 'USD 2[后续文本未完整解析]')
        self.assertEqual((result['parseStatus'], result['links']), ('unsupported_text_blocks', []))
        self.assertEqual(fields(block + bytes.fromhex('0a0b0800')), [])

    def test_quote_body_is_independent_of_author_and_time(self):
        from wecom_content import typed_message
        body = bytes.fromhex('0a0b080012070a055553442032')
        for metadata, expected in [(b'\x10\x01', ['sender_id']), (b'\x08\x0b\x08\x0c\x10\x01', ['sender_id']),
                                   (b'\x08\x0b', ['send_time'])]:
            entry = metadata + b'\x28\x02\xaa\x06' + bytes([len(body)]) + body
            envelope = b'\x0a' + bytes([len(entry)]) + entry
            extra = b'\xd2\x3e' + bytes([len(envelope)]) + envelope
            q = typed_message(body, 2, extra=extra)['quote']
            self.assertEqual(q['resolutionStatus'], 'embedded_partial')
            self.assertEqual((q['message']['text'], q['message']['metadataIssues']), ('USD 2', expected))
            self.assertEqual(q['senderId'], '' if 'sender_id' in expected else '11')

    def test_forwarded_location_preserves_place_and_marks_missing_fields(self):
        from offline_content import interpret
        xml = ('<msg><appmsg><type>19</type><recorditem><recordinfo><datalist>'
               '<dataitem datatype="6"><locitem><lat>22.51</lat><lng>114.06</lng>'
               '<label>福田</label><poiname>一号仓</poiname></locitem></dataitem>'
               '<dataitem datatype="6"><locitem/></dataitem></datalist></recordinfo></recorditem></appmsg></msg>')
        record = interpret(xml, 49)['record']
        valid, missing = record['items']
        self.assertEqual(valid['location'], {'x': '22.51', 'y': '114.06', 'label': '福田', 'poiname': '一号仓'})
        self.assertEqual(valid['text'], '福田 · 一号仓 · 22.51, 114.06')
        self.assertEqual((record['status'], missing['parseStatus']), ('partially_supported', 'unsupported_location_fields'))

    def test_wecom_card_and_text_gap(self):
        from wecom_content import typed_message
        def string_field(tag, body):
            return bytes([tag * 8 + 2, len(body)]) + body
        card = typed_message(string_field(3, b'Quote') + string_field(4, b'USD 980'), 13)
        self.assertEqual((card['kind'], card['description'], card['parseStatus']), ('card', 'USD 980', 'ok'))
        self.assertEqual(typed_message(string_field(9, b'opaque'), 13)['parseStatus'], 'unsupported_card_fields')
        def text_block(value):
            return string_field(1, b'\x08\x00' + string_field(2, string_field(1, value)))
        message = typed_message(text_block(b'https://example.invalid') + string_field(1, b'\x08\x00') + text_block(b'/rates'), 2)
        self.assertEqual(message['text'], 'https://example.invalid[文本片段未完整解析]/rates')
        self.assertEqual((message['parseStatus'], message['links']), ('unsupported_text_blocks', []))

    def test_embedded_quote_requires_matching_local_body(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            source = folder / 'db'
            source.mkdir()
            chat = 'rates@chatroom'
            table = 'Msg_' + md5(chat.encode()).hexdigest()
            create_db(source / 'contact.db', 'CREATE TABLE contact(username,nick_name);',
                      [('INSERT INTO contact VALUES (?,?)', [(chat, '报价群'), ('11', '甲')])])
            create_db(source / 'session.db', 'CREATE TABLE SessionTable(username,sort_timestamp);',
                      [('INSERT INTO SessionTable VALUES (?,?)', [(chat, 1700000000)])])
            schema = ('CREATE TABLE Name2Id(user_name); INSERT INTO Name2Id VALUES ("11");'
                      f'CREATE TABLE {table}(local_id,server_id,local_type,create_time,real_sender_id,message_content);')
            def quote(amount, server):
                return (f'<msg><appmsg><type>57</type><title>确认</title><refermsg><type>1</type>'
                        f'<chatusr>11</chatusr><svrid>{server}</svrid><content>USD {amount}</content></refermsg></appmsg></msg>')
            rows = [(1, 101, 1, 1700000000, 1, '11:\nUSD 980'),
                    (2, 102, 49, 1700000001, 1, quote(980, 101)), (3, 103, 49, 1700000002, 1, quote(990, 101)),
                    (4, 104, 1, 1700000003, 1, 'USD 980'), (5, 104, 1, 1700000004, 1, 'USD 980'),
                    (6, 105, 49, 1700000005, 1, quote(980, 104))]
            create_db(source / 'message_0.db', schema, [(f'INSERT INTO {table} VALUES (?,?,?,?,?,?)', rows)])
            original, same, changed, _, _, ambiguous = parse(folder, 'wechat', chat)
            self.assertEqual(same['quote']['sourceMessageId'], original['id'])
            self.assertEqual(same['quote']['resolutionStatus'], 'embedded')
            self.assertEqual(changed['quote']['message']['text'], 'USD 990')
            self.assertEqual(changed['quote']['sourceLinkStatus'], 'source_content_conflict')
            self.assertEqual(ambiguous['quote']['sourceLinkStatus'], 'ambiguous_source')
            for row in (changed, ambiguous):
                self.assertNotIn('sourceMessageId', row['quote'])
            analysis = folder / 'review' / 'preview' / 'analysis'
            corpus = [json.loads(line) for line in (analysis / 'corpus.jsonl').read_bytes().splitlines()]
            self.assertEqual(corpus[1]['replyTo'], {'ref': 1, 'basis': 'local_source'})
            self.assertIsNone(corpus[2]['replyTo'])
            self.assertIsNone(corpus[5]['replyTo'])
            counts = json.loads((analysis / 'index.json').read_bytes())['links']
            self.assertEqual((counts['replyLinked'], counts['replyUnlinked']), (1, 2))

    def test_duplicate_local_id_is_stable_across_date_ranges(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            source = folder / 'db'
            source.mkdir()
            chat = 'R:fixture'
            create_db(source / 'user.db', 'CREATE TABLE user_table(id INTEGER,name);', [])
            create_db(source / 'session.db', 'CREATE TABLE conversation_table(id TEXT,name);',
                      [('INSERT INTO conversation_table VALUES (?,?)', [(chat, '群')])])
            schema = ('CREATE TABLE message_table(message_id INTEGER,server_id INTEGER,sender_id INTEGER,'
                      'conversation_id TEXT,content_type INTEGER,send_time INTEGER,content BLOB)')
            create_db(source / 'message.db', schema, [('INSERT INTO message_table VALUES (?,?,?,?,?,?,?)', [
                (1, 101, 11, chat, 1001, 1699913600, b'A'), (1, 102, 11, chat, 1001, 1700000000, b'B'),
                (2, 103, 11, chat, 1001, 1700000001, b'C'), (2, 104, 11, 'R:another', 1001, 1700000002, b'D')])])
            a, b, c = parse(folder, 'wecom', chat, start='2023-11-14')
            filtered = parse(folder, 'wecom', chat, review='day')
            self.assertEqual([r['id'] for r in filtered], [b['id'], c['id']])
            self.assertEqual((a['localId'], b['localId']), (1, 1))
            self.assertNotEqual(a['id'], b['id'])
            self.assertEqual(c['id'], 'message.db|message_table|2')

    def test_quotes_and_revokes_check_the_original_across_shards_and_dates(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            source = folder / 'db'
            source.mkdir()
            chat = 'fixture@chatroom'
            table = 'Msg_' + md5(chat.encode()).hexdigest()
            create_db(source / 'contact.db', 'CREATE TABLE contact(username, nick_name);',
                      [('INSERT INTO contact VALUES (?,?)', [(chat, '群'), ('11', '甲'), ('10', '乙')])])
            create_db(source / 'session.db', 'CREATE TABLE SessionTable(username,sort_timestamp);',
                      [('INSERT INTO SessionTable VALUES (?,?)', [(chat, 1700000000)])])
            schema = ('CREATE TABLE Name2Id(user_name); INSERT INTO Name2Id VALUES ("11");'
                      f'CREATE TABLE {table}(local_id INTEGER,server_id INTEGER,local_type INTEGER,'
                      'create_time INTEGER,real_sender_id INTEGER,message_content);')
            insert = f'INSERT INTO {table} VALUES (?,?,?,?,?,?)'
            create_db(source / 'message_0.db', schema, [(insert, [(1, 100, 1, 1699913600, 1, '原报价')])])
            def reply(kind, origin='', server=100):
                return (f'<msg><appmsg><type>57</type><title>回复</title><refermsg><type>{kind}</type>'
                        f'<fromusr>{origin}</fromusr><chatusr>11</chatusr><svrid>{server}</svrid></refermsg></appmsg></msg>')
            def revoke(server, session):
                return (f'<sysmsg><revokemsg><session>{session}</session><newmsgid>{server}</newmsgid>'
                        '<replacemsg>已撤回</replacemsg></revokemsg></sysmsg>')
            create_db(source / 'message_1.db', schema,
                      [(insert, [(2, 101, 49, 1700000000, 1, reply(1, chat)), (3, 102, 49, 1700000001, 1, reply(3)),
                                 (4, 103, 49, 1700000002, 1, reply(1, 'other@im.chatroom')),
                                 (5, 104, 1, 1700000003, 1, '10:\n待核报价'),
                                 (6, 105, 49, 1700000004, 1, reply(1, chat, 104)),
                                 (7, 106, 10000, 1700000005, 1, revoke(100, chat)),
                                 (8, 107, 10000, 1700000006, 1, revoke(102, chat)),
                                 (9, 108, 10000, 1700000007, 1, revoke(104, 'other@chatroom')),
                                 (10, 102, 1, 1700000008, 1, '稍后同步的同编号消息')])])
            good, conflict, foreign, disputed, unresolved, old, duplicate, other, _ = parse(folder, 'wechat', chat)
            self.assertEqual((good['quote']['sourceLocalId'], good['quote']['message']['text']), (1, '原报价'))
            self.assertEqual(conflict['quote']['resolutionStatus'], 'source_type_conflict')
            self.assertNotIn('sourceMessageId', conflict['quote'])
            self.assertEqual(foreign['quote']['resolutionStatus'], 'source_chat_conflict')
            self.assertNotIn('sourceMessageId', foreign['quote'])
            self.assertEqual((disputed['senderId'], disputed['direction'], disputed['text']), ('', 'unknown', '待核报价'))
            self.assertEqual((disputed['provenance']['mappedSenderId'], disputed['provenance']['contentSenderId']), ('11', '10'))
            self.assertEqual(unresolved['quote']['resolutionStatus'], 'source_sender_conflict')
            self.assertEqual((old['revokeLinkStatus'], old['revokedMessageId']),
                             ('matched_local_source', good['quote']['sourceMessageId']))
            self.assertEqual((duplicate['revokeLinkStatus'], other['revokeLinkStatus']),
                             ('ambiguous_source', 'source_chat_conflict'))
            self.assertNotIn('revokedMessageId', duplicate)
            self.assertNotIn('revokedMessageId', other)

    def test_mixed_units_and_tables_order_by_millisecond_before_local_id(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            source = folder / 'db'
            source.mkdir()
            chat = 'R:fixture'
            create_db(source / 'user.db', 'CREATE TABLE user_table(id INTEGER,name);', [])
            create_db(source / 'session.db', 'CREATE TABLE conversation_table(id TEXT,name);',
                      [('INSERT INTO conversation_table VALUES (?,?)', [(chat, '群')])])
            columns = '(message_id INTEGER,server_id INTEGER,sender_id INTEGER,conversation_id TEXT,content_type INTEGER,send_time INTEGER,content BLOB)'
            schema = f'CREATE TABLE message_table{columns}; CREATE TABLE message_small_table{columns};'
            create_db(source / 'message.db', schema, [
                ('INSERT INTO message_table VALUES (?,?,?,?,?,?,?)',
                 [(1, 101, 11, chat, 1001, 1700000000900, b'A'), (4, 104, 11, chat, 1001, 1700000000, b'B')]),
                ('INSERT INTO message_small_table VALUES (?,?,?,?,?,?,?)', [(2, 102, 11, chat, 1001, 1700000000100, b'C')])])
            rows = parse(folder, 'wecom', chat)
            self.assertEqual([row['localId'] for row in rows], [4, 2, 1])
            self.assertEqual([row['time'][17:] for row in rows], ['20+08:00', '20.100+08:00', '20.900+08:00'])


if __name__ == '__main__':
    unittest.main()
