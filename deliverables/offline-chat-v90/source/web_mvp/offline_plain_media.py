"""Identify ordinary media files from the selected offline copy."""
class PlainImages:
    def __init__(self, config):
        pass

    def decode(self, data, expected_md5=None):
        raise ValueError('此缓存需要解码。请在附件目录提供普通图片原件。')


def media_type(data):
    for signature, mime, ext in (
        (b'\xff\xd8\xff','image/jpeg','jpg'), (b'\x89PNG\r\n\x1a\n','image/png','png'),
        (b'GIF87a','image/gif','gif'), (b'GIF89a','image/gif','gif'),
        (b'%PDF-','application/pdf','pdf'), (b'wxgf','image/wxgf','wxgf')):
        if data.startswith(signature):
            return mime,ext
    if data.startswith(b'RIFF') and data[8:12]==b'WEBP':
        return 'image/webp','webp'
    if data[4:8]==b'ftyp':
        return 'video/mp4','mp4'
    return 'application/octet-stream','bin'
