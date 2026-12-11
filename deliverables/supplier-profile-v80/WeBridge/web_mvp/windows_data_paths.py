"""Bounded current-user path hints; no disk-wide search or process access."""
import os
from pathlib import Path


def configured_wechat_roots():
    """Windows Weixin stores the custom data location as one path in a small INI file."""
    roaming = os.environ.get('APPDATA')
    if not roaming:
        return
    folder = Path(roaming) / 'Tencent/xwechat/config'
    for ini in sorted(folder.glob('*.ini')):
        try:
            with ini.open('rb') as stream:
                raw = stream.read(2049)
            if len(raw) > 2048:
                continue
            encoding = 'utf-16' if raw.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8-sig'
            value = raw.decode(encoding).strip()
            if not value or any(ord(char) < 32 for char in value):
                continue
            path = Path(value)
            if not path.is_absolute() or len(path.drive) != 2:
                continue
            root = path if path.name.casefold() == 'xwechat_files' else path / 'xwechat_files'
            if root.is_dir():
                yield root
        except (OSError, UnicodeError, ValueError):
            continue


def path_hints(*, include_weixin_config=True):
    documents = [Path.home() / 'Documents']
    custom = []
    if os.name == 'nt':
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                    r'Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders') as key:
                value, _ = winreg.QueryValueEx(key, 'Personal')
                if isinstance(value, str) and value:
                    documents.insert(0, Path(os.path.expandvars(value)))
        except OSError:
            pass
        for relative in (r'Software\Tencent\WeChat', r'Software\Tencent\Weixin'):
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, relative) as key:
                    for field in ('FileSavePath', 'DataPath'):
                        try:
                            value, _ = winreg.QueryValueEx(key, field)
                            if isinstance(value, str) and value and value != 'MyDocument:':
                                path = Path(os.path.expandvars(value)).expanduser()
                                if path.is_absolute():
                                    custom.append(path)
                        except OSError:
                            continue
            except OSError:
                continue
    roots = list(configured_wechat_roots()) if os.name == 'nt' and include_weixin_config else []
    roots.extend(folder / name for folder in documents for name in ('xwechat_files', 'WeChat Files'))
    for folder in custom:
        roots.extend((folder, folder / 'xwechat_files', folder / 'WeChat Files'))
    return list(dict.fromkeys(roots))[:16]


def wecom_path_hints():
    roots = [Path(value) / 'Tencent' / 'WXWork' / 'Data'
             for name in ('APPDATA', 'LOCALAPPDATA') if (value := os.environ.get(name))]
    roots.extend(path.parent / 'WXWork' for path in path_hints(include_weixin_config=False))
    return list(dict.fromkeys(roots))[:16]
