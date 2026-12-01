"""Make a consistent local copy of the selected plaintext SQLite databases."""
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
import sqlite3

from database_wal import apply_wal


def file_digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def _files(root, client):
    if client == 'wecom':
        names = ['message.db', 'session.db', 'user.db']
        if not all((root / name).is_file() for name in names):
            raise ValueError('企微副本应包含 message.db、session.db 和 user.db。')
        if (root / 'file.db').is_file():
            names.append('file.db')
        return [root / name for name in names]
    dirs = [root] + [root / name for name in ('message', 'contact', 'session', 'biz_message', 'hardlink')]
    pattern = re.compile(r'(?:contact|session|(?:biz_)?message_\d+|media_\d+|message_resource|hardlink)\.db\Z', re.I)
    files = [p for folder in dirs if folder.is_dir() for p in folder.iterdir() if pattern.fullmatch(p.name) and p.is_file()]
    if not files:
        raise ValueError('所选目录缺少个微 SQLite 业务副本。')
    return sorted(files)


def _inventory(root, client):
    result = {}
    for db in _files(root, client):
        journal = Path(str(db) + '-journal')
        if journal.exists() and journal.stat().st_size:
            raise ValueError('数据库带有写入中的回滚日志，请选择已完成复制的副本。')
        for p in (db, Path(str(db) + '-wal')):
            if p.exists():
                if p.resolve() != p or not p.is_file():
                    raise ValueError('请选择由普通文件组成的数据库副本。')
                st = p.stat()
                result[p] = (st.st_size, st.st_mtime_ns)
    return result


def snapshot(root, destination, client):
    root = Path(root).resolve(strict=True)
    if client == 'wecom' and (root / 'Data' / 'message.db').is_file():
        root = root / 'Data'
    if client == 'wechat' and (root / 'db_storage').is_dir():
        root = root / 'db_storage'
    before = _inventory(root, client)
    destination.mkdir()
    for db in (p for p in before if p.suffix.lower() == '.db'):
        copy = destination / db.relative_to(root)
        copy.parent.mkdir(parents=True, exist_ok=True)
        with db.open('rb') as source:
            header = source.read(100)
            if not header.startswith(b'SQLite format 3\0'):
                raise ValueError('请选择已解密的 SQLite 副本。')
            with copy.open('xb') as output:
                output.write(header)
                shutil.copyfileobj(source, output, 1024 * 1024)
        wal = Path(str(db) + '-wal')
        if wal in before:
            size = int.from_bytes(header[16:18], 'big')
            apply_wal(copy, wal, expected_page_size=65536 if size == 1 else size)
        with closing(sqlite3.connect(copy.as_uri() + '?mode=ro&immutable=1', uri=True)) as conn:
            if conn.execute('PRAGMA quick_check(1)').fetchone() != ('ok',):
                raise ValueError('SQLite 完整性检查失败。')
    if before != _inventory(root, client):
        raise ValueError('复制期间数据来源发生变化，请选择稳定的离线副本。')
    info = {'client': client, 'createdAt': datetime.now(timezone.utc).isoformat(), 'sourceRoot': str(root)}
    (destination / 'manifest.json').write_text(json.dumps(info, ensure_ascii=False), encoding='utf-8')
    return root
