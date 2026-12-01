"""Replay with Python, openpyxl and the two releases' Windows ZIP directories.

python benchmark_forwarded_media.py --baseline <v94 ZIP dir> --candidate <v95 ZIP dir> --output <reports dir>
"""
import argparse
from collections import Counter
from contextlib import closing
from datetime import datetime
from hashlib import md5, sha256
from html import escape
from io import BytesIO
import json
from pathlib import Path
import sqlite3
from statistics import median
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter
from zipfile import ZipFile

from openpyxl import Workbook, load_workbook


STAMP = 1700000000
CHECKS = ('accountGroup', 'rangeCount', 'content', 'gaps')
SHEET = '海运报价'
NAME = '报价.xlsx'


def make_db(path, schema, insert=None, rows=()):
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript(schema)
        if insert:
            db.executemany(insert, rows)


def workbook(value):
    with BytesIO() as raw:
        book = Workbook()
        sheet = book.active
        sheet.title = SHEET
        sheet['B2'], sheet['C2'] = 'USD', value
        book.save(raw)
        book.close()
        return raw.getvalue()


def varint(value):
    out = bytearray()
    while value >= 128:
        out.append(128 | (value & 127))
        value >>= 7
    return bytes(out) + bytes([value])


def pb(field, value):
    if isinstance(value, int):
        return varint(field * 8) + varint(value)
    data = value.encode() if isinstance(value, str) else value
    return varint(field * 8 + 2) + varint(len(data)) + data


def wecom_fixture(root):
    chat = 'R:attachments'
    source = root / 'Data'
    source.mkdir(parents=True)
    cache = root / 'Cache'
    cache.mkdir()
    gold, entries = {}, []
    for i, (amount, author) in enumerate(((980, 11), (920, 12))):
        file = cache / f'offer-{i}.xlsx'
        data = workbook(amount)
        file.write_bytes(data)
        gold[(1, str(i))] = (file, amount, str(author))
        body = pb(2, NAME) + pb(10, md5(data).hexdigest()) + pb(4, len(data))
        entries.append(pb(1, author) + pb(2, STAMP) + pb(5, 15) + pb(103, body) + pb(17, pb(1, 'Cache/' + file.name)))
    forward = pb(2, '本周报价') + b''.join(pb(1, entry) for entry in entries) + bytes.fromhex('0a0801')
    make_db(source/'session.db', 'CREATE TABLE conversation_table(id TEXT,name TEXT);',
            'INSERT INTO conversation_table VALUES (?,?)', [(chat, '合成报价群')])
    make_db(source/'user.db', 'CREATE TABLE user_table(id INTEGER,name TEXT);',
            'INSERT INTO user_table VALUES (?,?)', [(11, '甲'), (12, '乙')])
    make_db(source/'message.db', 'CREATE TABLE message_table(message_id INTEGER,server_id INTEGER,sequence INTEGER,'
            'sender_id INTEGER,conversation_id TEXT,content_type INTEGER,send_time INTEGER,flag INTEGER,content BLOB,'
            'extra_content BLOB,local_extra_content BLOB);', 'INSERT INTO message_table VALUES (?,?,?,?,?,?,?,?,?,?,?)',
            [(1, 101, 1, 11, chat, 4, STAMP, 0, forward, b'', b'')])
    return source, chat, gold


def wechat_fixture(root, mode):
    chat = 'rates@chatroom' if mode == 'group' else 'vendor'
    source = root / 'db_storage'
    (source / 'hardlink').mkdir(parents=True)
    month = datetime.fromtimestamp(STAMP).strftime('%Y-%m')
    cache = root / 'msg/file' / month
    cache.mkdir(parents=True)
    gold, entries, index_rows = {}, [], []
    parts = [(1, str(i)) for i in range(24)] + [(1, '1000'), (1, '1001.0.0.0.0.0.0'), (2, '0')]
    for i, key in enumerate(parts):
        amount = 801 + i * 11
        author = 'vendor' if i % 2 == 0 else 'agent'
        file = cache / f'offer-{i:02}.xlsx'
        data = workbook(amount)
        file.write_bytes(data)
        digest = md5(data).hexdigest()
        gold[key] = (file, amount, author)
        index_rows.append((file.name, 1, 0, digest))
        entries.append(f'<dataitem datatype="8"><sourceusername>{author}</sourceusername><datatitle>{NAME}</datatitle>'
                       f'<fullmd5>{digest}</fullmd5></dataitem>')
    def record(content):
        return '<recordinfo><datalist>' + content + '</datalist></recordinfo>'
    def app(content):
        return '<msg><appmsg><type>19</type><recorditem>' + escape(content) + '</recorditem></appmsg></msg>'
    nested = entries[25]
    for _ in range(6):
        nested = '<dataitem datatype="17"><recordxml>' + record(nested) + '</recordxml></dataitem>'
    filler = '<dataitem datatype="1"><datadesc>船期通知</datadesc></dataitem>' * 976
    missing = f'<dataitem datatype="8"><datatitle>{NAME}</datatitle><fullmd5>{md5(b"absent").hexdigest()}</fullmd5></dataitem>'
    payloads = [app(record(''.join(entries[:24]) + filler + entries[24] + nested + missing)),
                app('<recordinfo><datalist>' + entries[26] + '<dataitem datatype="8"><')]
    table = 'Msg_' + md5(chat.encode()).hexdigest()
    make_db(source/'contact.db', 'CREATE TABLE contact(username,nick_name);', 'INSERT INTO contact VALUES (?,?)',
            [(chat, '合成会话'), ('10', '我')])
    make_db(source/'session.db', 'CREATE TABLE SessionTable(username,sort_timestamp);', 'INSERT INTO SessionTable VALUES (?,?)', [(chat, STAMP)])
    make_db(source/'message_0.db', 'CREATE TABLE Name2Id(user_name); INSERT INTO Name2Id VALUES ("vendor");'
            f'CREATE TABLE {table}(local_id,server_id,local_type,create_time,real_sender_id,message_content);',
            f'INSERT INTO {table} VALUES (?,?,?,?,?,?)', [(i, i+100, 49, STAMP+i, 1, p) for i, p in enumerate(payloads, 1)])
    make_db(source/'hardlink/hardlink.db', "CREATE TABLE dir2id(username); INSERT INTO dir2id VALUES ('" + month + "');"
            "CREATE TABLE file_hardlink_info_v4(file_name,dir1,dir2,md5);",
            'INSERT INTO file_hardlink_info_v4 VALUES (?,?,?,?)', index_rows)
    return source, chat, gold


def unpack(folder, packages, name):
    zip_path, = packages.glob(name + '-v*-Windows-x64.zip')
    with ZipFile(zip_path) as zipped:
        zipped.extractall(folder)
    return folder/(name + '.exe'), sha256(zip_path.read_bytes()).hexdigest()


def command(exe, *args):
    start = perf_counter()
    result = subprocess.run([str(arg) for arg in (exe, *args)], capture_output=True, check=False)
    elapsed = perf_counter() - start
    if result.returncode:
        raise RuntimeError(f'{exe.name} {args[0]} failed: {(result.stdout + result.stderr).decode("utf8", "replace")[-1000:]}')
    if not json.loads(result.stdout)['ok']:
        raise ValueError(f'{exe.name} {args[0]} did not return ok')
    return elapsed


def json_rows(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()]


def leaves(record):
    for child in record['items']:
        if child['kind'] == 'file':
            yield child
        if 'record' in child:
            yield from leaves(child['record'])


def inspect_export(output, gold):
    messages = json_rows(output/'messages.jsonl')
    seen, verified, statuses = set(), [], Counter()
    for line, message in enumerate(messages, 1):
        for child in leaves(message['record']):
            key = message['localId'], child['part']
            asset = child['asset']
            statuses[asset['status']] += 1
            if asset['status'] != 'ready':
                assert not asset.get('path')
                continue
            assert key not in seen and key in gold
            seen.add(key)
            file, amount, author = gold[key]
            raw = file.read_bytes()
            exported = (output/asset['path']).read_bytes()
            digest = sha256(exported).hexdigest()
            assert exported == raw and (asset.get('sha256') or asset['digest']) == digest
            assert (child['senderId'], child['media']['filename'], child['media']['md5']) == (author, NAME, md5(raw).hexdigest())
            with BytesIO(exported) as stream:
                book = load_workbook(stream, read_only=True, data_only=True)
                assert book.sheetnames == [SHEET] and (book[SHEET]['B2'].value, book[SHEET]['C2'].value) == ('USD', amount)
                book.close()
            attachment = child['attachmentContent']
            section, = [s for s in attachment['sections'] if s['location'] == f'工作表 {SHEET} 行 2']
            assert attachment['extractionStatus'] == 'extracted' and section['text'].split('\t') == ['B2=USD', f'C2={amount}']
            verified.append(dict(line=line, messageId=message['id'], part=child['part'], originalAuthor=author,
                                 filename=NAME, sheet=SHEET, currencyCell='B2', currency='USD', amountCell='C2',
                                 amount=amount, md5=md5(raw).hexdigest(), sha256=digest))
    return messages, statuses, verified


def exercise(exe, fixture, version, folder, profile):
    source, chat, gold = fixture
    review, output = folder / 'review', folder / 'export'
    elapsed = command(exe, 'prepare', '--source', source, '--chat', chat, '--self-id', '10', '--review', review)
    publication = command(exe, 'publish', '--review', review, '--output', output, '--confirm', *CHECKS)
    messages, statuses, verified = inspect_export(output, gold)
    assert len(verified) == (len(gold) if version == 'v95' else 24)
    assert len(list((output / 'assets').glob('*.xlsx'))) == len(verified)
    if exe.name.startswith('WeChat'):
        missing, = [c for c in leaves(messages[0]['record']) if c['part'] == '1002']
        assert missing['asset']['status'] != 'ready' and 'path' not in missing['asset']
    else:
        assert messages[0]['record']['status'] == 'incomplete_forward_record'
    if profile:
        dest = folder / 'profile'
        speaker = ('--speaker', '11' if chat.startswith('R:') else 'vendor') if '-Group-' in exe.name else ()
        command(exe, 'profile', '--export', output, '--output', dest, '--start', '2023-11-15', '--end', '2023-11-15',
                '--supplier', '合成供应商', *speaker)
        evidence = json_rows(dest/'evidence.jsonl')
        assert len(evidence) == len(messages)
        by_line = {}
        for row in evidence:
            origin, = row['sources']
            line = origin['line']
            msg = messages[line - 1]
            assert line not in by_line and row['originalMessage'] == msg
            assert (row['messageId'], row['chatId']) == (msg['id'], chat)
            by_line[line] = row['evidenceId']
        for item in verified:
            item['evidenceId'] = by_line[item['line']]
    return dict(prepareSeconds=round(elapsed, 4), publishSeconds=round(publication, 4), messages=len(messages),
                verifiedOriginals=len(verified), mediaStatuses=dict(statuses)), verified


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf8')


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument('--baseline', type=Path, required=True)
    args.add_argument('--candidate', type=Path, required=True)
    args.add_argument('--output', type=Path, required=True)
    args.add_argument('--rounds', type=int, default=3)
    options = args.parse_args()
    options.output.mkdir(parents=True, exist_ok=True)
    performance = dict(scope='合成个微群聊与私聊，各有 2 条转发消息、27 份内容不同的 XLSX 原件、1 项缺少匹配原件。'
                       '前 24 份正常，另含高索引、七层嵌套、截断前完整附件各 1 份。所有展示文件名相同。',
                       timing='每次计时从启动 ZIP 中 EXE 到进程退出，包括启动成本。两版共用每个入口的同一份 SQLite 和附件。'
                       '每轮交替版本顺序，不计解包、生成输入、独立复核与画像命令。prepare 含解析、附件处理和复核写入，'
                       'publish 含读取复核产物、正式复制校验及写入。EXE 未分别暴露逐文件复制、校验、写入的独立耗时。',
                       baseline='v94', candidate='v95', rounds=options.rounds, packages={})
    fields = dict(scope='取 v95 正式导出的 XLSX 原件按字节与源文件比对，独立用 openpyxl 逐份读工作表 B2 和 C2，'
                  '逐项核对正文区块中的工作表、币种、报价、子项作者，并按画像证据行号、会话及消息 ID 回查完整原消息。', packages={})
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        for mode in ('group', 'direct'):
            package = f'WeChat-{mode.title()}-Offline'
            fixture = wechat_fixture(root/mode, mode)
            bins = {v: unpack(root/v/package, p, package) for v, p in [('v94', options.baseline), ('v95', options.candidate)]}
            results = {v:dict(zipSha256=h, runs=[]) for v, (_,h) in bins.items()}
            for i in range(options.rounds):
                for version in (['v94','v95'] if i % 2 == 0 else ['v95','v94']):
                    with TemporaryDirectory(dir=root) as work:
                        profile = version == 'v95' and i == 0
                        result, details = exercise(bins[version][0], fixture, version, Path(work), profile)
                        results[version]['runs'].append(result)
                        if profile:
                            fields['packages'][package] = dict(verified=len(details), items=details)
            for group in results.values():
                group['medianSeconds'] = {k:median(run[k+'Seconds'] for run in group['runs']) for k in ('prepare','publish')}
            performance['packages'][package] = results
        package = 'WeCom-Group-Offline'
        exe, digest = unpack(root/'v95'/package, options.candidate, package)
        _, details = exercise(exe, wecom_fixture(root/'wecom'), 'v95', root/'wc-result', True)
        fields['packages'][package] = dict(zipSha256=digest, recordStatus='incomplete_forward_record', verified=len(details), items=details)
    write_json(options.output/'forwarded-xlsx.json', fields)
    write_json(options.output/'media-performance.json', performance)


if __name__ == '__main__':
    main()
