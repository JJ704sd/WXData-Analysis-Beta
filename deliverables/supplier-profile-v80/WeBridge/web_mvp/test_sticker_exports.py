"""Exercise sticker recovery from synthetic source databases through the four desktop exports."""
from contextlib import closing
import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from offline_desktop import DesktopSession
from test_database_adapter import GROUP, PEER, SELF, create_metadata, create_shard
from test_private_chat_integration import direct_source
from test_wecom_archive import fixture, pb


def sticker_source(base, client, mode, gif, png):
    digests = [hashlib.md5(raw).hexdigest() for raw in (gif, png, b'absent sticker')]
    if client == 'wechat':
        relocated = base / 'relocated'
        base = relocated / 'xwechat_files' / 'synthetic'
        source = base / 'db_storage'
        source.mkdir(parents=True)
        digests.append(hashlib.md5(b'original retained on another device').hexdigest())
        create_metadata(source)
        chat, own = (GROUP if mode == 'group' else PEER), SELF
        rows = []
        for mid, digest in enumerate(digests, 20):
            emoji = f'<emoji md5="{digest}" meaning="收到" productid="synthetic-pack"/>'
            rows.append({'local': mid, 'type': 47, 'text': emoji if mid == 20 else '<msg>' + emoji + '</msg>'})
        create_shard(source, group=chat, rows=rows)
        from windows_data_paths import configured_wechat_roots
        from offline_chat import discover
        roaming = relocated.parent / 'roaming'
        ini = roaming / 'Tencent/xwechat/config' / 'location.ini'
        ini.parent.mkdir(parents=True)
        ini.write_text(str(relocated), encoding='utf8')
        with patch.dict(os.environ, {'APPDATA': str(roaming)}):
            configured, = configured_wechat_roots()
            found, = discover([configured])['accounts']
        source = Path(found['sourceRoot'])
        cache = base / 'business' / 'emoticon'
        thumb = cache / 'Thumb' / digests[3][:2] / (digests[3] + '.thumb')
        thumb.parent.mkdir(parents=True)
        thumb.write_bytes(png)
    else:
        if mode == 'direct':
            source, chat, own = direct_source(base, client)
            account = source
            with closing(sqlite3.connect(source / 'user.db')) as db, db:
                db.execute('ALTER TABLE user_table DROP COLUMN real_name')
            with closing(sqlite3.connect(source / 'session.db')) as db, db:
                db.execute('ALTER TABLE conversation_table DROP COLUMN roomname_remark')
                db.execute('ALTER TABLE conversation_table DROP COLUMN last_message_time')
                db.execute('ALTER TABLE conversation_user_table DROP COLUMN nick_name')
        else:
            source, chat, own = base / 'Data', 'R:synthetic', '11'
            fixture(source)
            account = base
        cache = account / 'Emotion'
        with closing(sqlite3.connect(source / 'message.db')) as db, db:
            for mid, digest in enumerate(digests, 20):
                body = pb(6, bytes.fromhex(digest) if mid == 20 else digest.upper())
                db.execute('INSERT INTO message_table VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                           (mid, mid + 10, mid, 11, chat, 29, 1700000000 + mid, 0, body, b'', b''))
    cache.mkdir(parents=True, exist_ok=True)
    (cache / 'renamed-animation').write_bytes(gif)
    still = cache / 'Persist' / digests[1][:2] / digests[1] if client == 'wechat' else cache / 'renamed-static'
    still.parent.mkdir(parents=True, exist_ok=True)
    still.write_bytes(png)
    (cache / digests[2]).write_bytes(png)  # Correct filename, different content.
    return {'sourceRoot': str(source), 'includeMedia': True, 'selfId': own}, chat


class StickerExportTests(unittest.TestCase):
    def test_four_desktop_exports_keep_original_stickers_and_missing_reference(self):
        with io.BytesIO() as stream:
            Image.new('RGB', (9, 6), 'red').save(stream, 'GIF', save_all=True,
                append_images=[Image.new('RGB', (9, 6), 'blue')], duration=100, loop=0)
            gif = stream.getvalue()
        with io.BytesIO() as stream:
            Image.new('RGB', (4, 3), 'green').save(stream, 'PNG')
            png = stream.getvalue()
        for client in ('wechat', 'wecom'):
            for mode in ('group', 'direct'):
                with self.subTest(client=client, mode=mode), tempfile.TemporaryDirectory() as temp:
                    base = Path(temp)
                    account = base / 'account'
                    account.mkdir()
                    config, chat = sticker_source(account, client, mode, gif, png)
                    session = DesktopSession(base / 'profile', client=client, conversation_mode=mode)
                    session.open_source(config)
                    prepared = session.prepare_review(chat, copy_media=True, load_view=False)
                    confirmed = session.confirm_export(prepared['review']['reviewId'],
                        {key: True for key in prepared['reviewChecks']})
                    root = Path(confirmed['output'])
                    rows = [json.loads(line) for line in (root / 'messages.jsonl').read_text('utf8').splitlines()]
                    animated, still, missing, *previews = [row for row in rows if row['kind'] == 'emoji']
                    markdown = (root / 'messages.md').read_text('utf8')
                    for row, raw, mime, width, height, moving in (
                            (animated, gif, 'image/gif', 9, 6, True), (still, png, 'image/png', 4, 3, False)):
                        asset = row['asset']
                        self.assertEqual((root / asset['path']).read_bytes(), raw)
                        self.assertFalse(asset['previewOnly'])
                        self.assertEqual((asset['mime'], asset['width'], asset['height'], asset['animated']),
                                         (mime, width, height, moving))
                        self.assertIn(asset['path'], markdown)
                    self.assertNotIn('path', missing['asset'])
                    if client == 'wechat':
                        self.assertEqual((animated['text'], animated['media']['productId']), ('收到', 'synthetic-pack'))
                        preview, = previews
                        self.assertTrue(preview['asset']['previewOnly'])
                        self.assertEqual((root / preview['asset']['path']).read_bytes(), png)
                    elif mode == 'direct':
                        self.assertEqual(animated['senderName'], '合成发送人')
