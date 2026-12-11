"""Loss-aware WeCom protobuf presentation. Unknown fields stay in rawColumns.
Field mappings are based on Windows 5.0.12 source snapshots, not WeChat types.
No generated protobuf runtime or network access is required.
"""
from datetime import datetime, timezone, timedelta
import hashlib
import re
from rich_content import http_links

MAX_BYTES, MAX_FIELDS, MAX_DEPTH = 4 * 1024 * 1024, 10000, 10
_CONTROL_TEXT = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f]')
FORWARD_FIELDS = {0: 101, 2: 101, 4: 107, 14: 103, 15: 103, 20: 103, 22: 105, 23: 105, 29: 106}


def _read_fields(data):
    if not isinstance(data, bytes) or len(data) > MAX_BYTES:
        return [], False
    offset, result = 0, []
    def varint():
        nonlocal offset
        value = 0
        for shift in range(0, 70, 7):
            if offset >= len(data):
                raise ValueError
            byte = data[offset]
            offset += 1
            value |= (byte & 127) << shift
            if byte < 128:
                return value
        raise ValueError
    try:
        while offset < len(data):
            tag = varint()
            number, wire = tag >> 3, tag & 7
            if not number or len(result) >= MAX_FIELDS:
                raise ValueError
            if wire == 0:
                value = varint()
            elif wire in (1, 5):
                size = 8 if wire == 1 else 4
                value = data[offset:offset + size]
                offset += size
            elif wire == 2:
                size = varint()
                value = data[offset:offset + size]
                offset += size
                if len(value) != size:
                    raise ValueError
            else:
                raise ValueError
            if offset > len(data):
                raise ValueError
            result.append((number, wire, value))
        return result, True
    except (ValueError, IndexError):
        return result, False


def fields(data):
    rows, complete = _read_fields(data)
    return rows if complete else []


def _all(rows, number, wire=2):
    return [item for field, kind, item in rows if field == number and kind == wire]


def _first(rows, number, default=b'', wire=2):
    for field, kind, item in rows:
        if field == number and kind == wire:
            return item
    return default


def values(data, number, wire=2):
    return _all(fields(data), number, wire)


def value(data, number, default=b'', wire=2):
    return _first(fields(data), number, default, wire)


def forward_parts(data):
    """Keep framed entries in order, including their positions for media lookup."""
    rows, complete = _read_fields(data)
    return _all(rows, 1), _first(rows, 2), complete


def text(data):
    if isinstance(data, str):
        return data
    try:
        decoded = data.decode('utf8')
        return '' if _CONTROL_TEXT.search(decoded) else decoded
    except (UnicodeError, AttributeError):
        return ''


def _text_fields(rows, *numbers):
    raw = [_first(rows, number) for number in numbers]
    decoded = [text(item) for item in raw]
    return decoded, any(original and not item for original, item in zip(raw, decoded))


def leaves(data, depth=0):
    if depth >= MAX_DEPTH:
        return []
    result = []
    for _, wire, child in fields(data):
        if wire != 2:
            continue
        nested = fields(child)
        if nested:
            result.extend(leaves(child, depth + 1))
        elif text(child):
            result.append(text(child))
    return result


def _unique(rows, number, wire, default=None):
    matches = [(w, item) for n, w, item in rows if n == number]
    return matches[0][1] if len(matches) == 1 and matches[0][0] == wire else default


def _quote_envelope(envelopes):
    return fields(envelopes[0]) if len(envelopes) == 1 else []


def quote_entry(extra):
    return _unique(_quote_envelope(values(extra, 1002)), 1, 2, b'')


def quote_identifier(envelope, entry):
    if not entry:
        return ''
    identifiers = _all(entry, 16)
    if not identifiers or identifiers == [b'']:
        identifiers = _all(envelope, 2)
    return text(identifiers[0]) if len(identifiers) == 1 and len(identifiers[0]) <= 256 else ''


def _entry_metadata(rows):
    sender_id = _unique(rows, 1, 0)
    sender = str(sender_id) if sender_id is not None else ''
    stamp = _unique(rows, 2, 0)
    names, bad_name = _text_fields(rows, 11)
    name = names[0]
    issues = ['sender_name'] if bad_name else []
    if sender_id is None:
        issues.append('sender_id')
    if stamp is None:
        issues.append('send_time')
    millis = 0
    if stamp is not None and stamp > 20000000000:
        stamp, millis = divmod(stamp, 1000)
    try:
        moment = datetime.fromtimestamp(stamp, timezone(timedelta(hours=8))) if stamp else None
        iso = (moment.replace(microsecond=millis * 1000).isoformat(timespec='milliseconds')
               if millis else moment.isoformat() if moment is not None else '')
    except (ValueError, OSError, OverflowError):
        iso = ''
        stamp = None
        issues.append('send_time')
    return sender, stamp, iso, issues, name


def _inline_message(data, depth):
    """Type 123 uses framed parts, but the outer message owns the text and media."""
    entries, _, complete = forward_parts(data)
    chunks, media, links, mentions = [], [], [], []
    for index, entry in enumerate(entries):
        parts = fields(entry)
        kind = _unique(parts, 5, 0)
        field = FORWARD_FIELDS.get(kind)
        payload = _unique(parts, field, 2) if field else None
        # A separately authored item must not become a statement by the sender.
        if (kind not in (0, 2, 14, 29) or not payload or
                any(v != 0 for n, _, v in parts if n in (1, 2)) or _first(parts, 11)):
            chunks.append('[未解析片段]')
            complete = False
            continue
        child = typed_message(payload, kind, depth=depth + 1)
        if child['parseStatus'] != 'ok' or not child['text']:
            complete = False
        if kind in (0, 2):
            chunks.append(child['text'] or '[未解析片段]')
            links.extend(child['links'])
            mentions.extend(child['mentions']['ids'])
        else:
            chunks.append('[图片]' if kind == 14 else '[表情]')
            media.append({**child, 'inlineIndex': index})
    return {'kind': 'text', 'text': ''.join(chunks) or '[未解析图文消息]', 'inlineMedia': media,
            'parseStatus': 'ok' if complete and chunks else 'unsupported_text_blocks',
            'links': links, 'mentions': {'ids': list(dict.fromkeys(mentions)), 'self': None,
                                        'status': 'structured_wecom' if mentions else 'none'}}


def typed_message(data, kind, *, depth=0, extra=b'', prefix=''):
    result = {'kind': 'unknown', 'text': '', 'links': [], 'parseStatus': 'unsupported_wecom_type', 'baseType': kind, 'subType': 0,
              'mentions': {'ids': [], 'self': None, 'status': 'none'}}
    if depth >= MAX_DEPTH:
        return {**result, 'parseStatus': 'depth_limit'}
    if kind in (0, 2):
        chunks, link_chunks, gap_spans, mention_ids = [], [], [], []
        offset = 0

        def append_chunk(part, *, gap=False, mention=False):
            nonlocal offset
            if not part:
                return
            chunks.append(part)
            # Keep the visible mention and its width, but end any URL at this block.
            link_chunks.append(' ' * len(part) if mention else part)
            if gap:
                gap_spans.append((offset, offset + len(part)))
            offset += len(part)

        blocks, complete = _read_fields(data)
        for block in _all(blocks, 1):
            block_fields = fields(block)
            body = _first(block_fields, 2)
            block_type = _first(block_fields, 1, -1, 0)
            if block_type in (0, 3):
                body_fields, body_complete = _read_fields(body)
                body_values = _all(body_fields, 1)
                for raw in body_values:
                    part = text(raw)
                    if part:
                        append_chunk(part)
                    elif raw:
                        append_chunk('[文本片段未完整解析]', gap=True)
                if not body_values or not body_complete:
                    append_chunk('[文本片段未完整解析]', gap=True)
            elif block_type in (5, 10):
                mention_fields = fields(body)
                member = _first(mention_fields, 1, None, 0)
                name = text(_first(mention_fields, 2))
                if member is not None and name:
                    append_chunk('@' + name, mention=True)
                    mention_ids.append(str(member))
                else:
                    append_chunk((name if name.strip() else '') + '[提及对象未记录]', gap=True)
            else:
                append_chunk('[文本片段未完整解析]', gap=True)
        if not complete:
            append_chunk('[后续文本未完整解析]', gap=True)
        result.update(kind='text', text=''.join(chunks), parseStatus='ok' if not gap_spans and (chunks or not data) else 'unsupported_text_blocks',
                      mentions={'ids': list(dict.fromkeys(mention_ids)), 'self': None, 'status': 'structured_wecom' if mention_ids else 'none'})
        result['links'] = http_links(''.join(link_chunks), excluded_spans=gap_spans)
    elif kind == 123:
        result.update(_inline_message(data, depth))
    elif kind in (14, 15, 20, 22, 23, 29, 101, 102):
        media_fields = fields(data)
        label = {14: 'image', 15: 'file', 20: 'file', 22: 'video', 23: 'video', 29: 'emoji', 101: 'image', 102: 'file'}[kind]
        filename_fields = (2,) if kind in (14, 15, 20, 102) else (107,) if kind == 22 else ()
        filenames, bad_filename = _text_fields(media_fields, *filename_fields)
        filename = filenames[0] if filenames else label
        digest_field = 6 if kind == 29 else 9 if kind in (22, 23) else 10
        result.update(kind=label, text=filename or label,
                      parseStatus='unsupported_text_fields' if bad_filename else 'ok',
                      media={'filename': filename or label, 'md5': text(_first(media_fields, digest_field)),
                             'size': _first(media_fields, 3 if kind in (22, 23) else 4, 0, 0),
                             'width': _first(media_fields, 5, 0, 0), 'height': _first(media_fields, 6, 0, 0),
                             'thumbnailMd5': text(_first(media_fields, 30 if kind in (14, 101) else 18)),
                             'thumbnailSize': _first(media_fields, 27 if kind in (14, 101) else 17, 0, 0)})
        if kind == 29:
            digest = _first(media_fields, digest_field)
            result['media']['md5'] = digest.hex() if len(digest) == 16 else text(digest).lower()
            result['media']['filename'] = result['text'] = '表情'
        if kind in (101, 102) and (not re.fullmatch('[a-fA-F0-9]{32}', result['media']['md5'])
                or (kind == 102 and not filename)):
            result.update(kind='unknown', text='未完整适配的企微媒体结构；原始字段保留。', parseStatus='unsupported_media_schema')
            result.pop('media')
        elif result['parseStatus'] == 'ok' and not any(filenames) and not any(
                v for key, v in result['media'].items() if key != 'filename'):
            result['parseStatus'] = 'unsupported_media_schema'
    elif kind == 4:
        items = []
        entries, raw_title, complete = forward_parts(data)
        for index, entry in enumerate(entries):
            entry_fields = fields(entry)
            subtype = _first(entry_fields, 5, -1, 0)
            # Embedded content lives in a field specific to its message type.
            field = FORWARD_FIELDS.get(subtype)
            payload = _first(entry_fields, field) if field else b''
            part = prefix + '.' + str(index) if prefix else str(index)
            row = typed_message(payload, subtype, depth=depth + 1, extra=_first(entry_fields, 17), prefix=part) if payload else {
                **result, 'parseStatus': 'unsupported_forward_payload'}
            sender, stamp, iso, issues, name = _entry_metadata(entry_fields)
            row.update(part=part, dataType=subtype, senderId=sender,
                       senderName=name, timestamp=stamp, time=iso)
            if issues:
                row.update(metadataIssues=issues, contentParseStatus=row['parseStatus'], parseStatus='invalid_metadata')
            items.append(row)
        title = text(raw_title)
        bad_title = bool(raw_title and not title)
        if not complete:
            status = 'incomplete_forward_record'
        elif bad_title or not items or any(item['parseStatus'] != 'ok' for item in items):
            status = 'partially_supported'
        else:
            status = 'ok'
        result.update(kind='record', text=title or '转发聊天记录',
                      parseStatus='unsupported_text_fields' if bad_title else status,
                      record={'title': title, 'items': items, 'count': len(items), 'status': status})
    elif kind in (13, 31, 38, 104):
        card_fields = fields(value(data, 1) if kind == 31 else data)
        title_field = 3 if kind == 13 else 1
        description_field = 4 if kind == 13 else 2
        url_field = 1 if kind == 13 else 5 if kind == 31 else 3
        (title, description, url), bad_fields = _text_fields(card_fields, title_field, description_field, url_field)
        is_link = url.lower().startswith(('https://', 'http://'))
        status = 'unsupported_text_fields' if bad_fields else 'ok'
        if not (title.strip() or description.strip() or is_link):
            status = 'unsupported_card_fields'
        result.update(kind='link' if is_link else 'card', text=title,
                      description=description, links=[url] if is_link else [],
                      parseStatus=status)
    elif kind in (503, 1001, 1002, 1003, 1004, 1011, 1017, 1022, 1023, 1051, 1052):
        body = text(data)
        result.update(kind='system', text=body or '企微系统事件（原始字段见 JSONL）',
                      parseStatus='plain_system' if body.strip() else 'unsupported_system_payload')
    else:
        # Do not treat arbitrary protobuf strings (keys, server IDs) as prose.
        result['text'] = '未适配的企微消息类型 ' + str(kind) + '；原始字段已保留。'
    if extra and (envelopes := values(extra, 1002)):
        envelope = _quote_envelope(envelopes)
        entry = _unique(envelope, 1, 2, b'')
        entry_fields = fields(entry)
        source_type = _unique(entry_fields, 5, 0, -1)
        bad_type = source_type == -1 and any(n == 5 for n, _, _ in entry_fields)
        field = FORWARD_FIELDS.get(source_type)
        payload = _unique(entry_fields, field, 2, b'') if field else b''
        bad_payload = field and not payload and any(n == field for n, _, item in entry_fields if item != b'')
        sender, stamp, iso, issues, name = _entry_metadata(entry_fields)
        missing_origin = not sender and stamp is None
        if missing_origin:
            # Keep the raw envelope, without presenting an unbound payload as a quote.
            payload = b''
        source_extra = _first(entry_fields, 17)
        message = typed_message(payload, source_type, depth=depth + 1, extra=source_extra) if payload else {
            'kind': 'unknown', 'text': '', 'parseStatus': 'unsupported_quote_source', 'links': []}
        message.update(senderId=sender, senderName=name, timestamp=stamp, time=iso)
        if issues:
            message.update(metadataIssues=issues, contentParseStatus=message['parseStatus'], parseStatus='invalid_metadata')
        token = text(value(value(source_extra, 3045), 1))
        status = ('unsupported_quote_schema' if missing_origin or bad_type or bad_payload else 'embedded' if payload and message['parseStatus'] == 'ok'
                  else 'embedded_partial' if payload else 'source_not_found')
        result['quote'] = {'senderId': sender, 'senderName': name, 'message': message,
                           'sourceType': source_type, 'sourceTimestamp': stamp,
                           'sourceToken': token if re.fullmatch(r'[0-9a-fA-F]{32}', token) else '',
                           'sourceIdentifier': quote_identifier(envelope, entry_fields),
                           'contentSha256': hashlib.sha256(payload).hexdigest() if payload else '',
                           'resolutionStatus': status}
        raw_stamp = _unique(entry_fields, 2, 0)
        if stamp is not None and raw_stamp is not None and raw_stamp > 20000000000:
            result['quote']['sourceTimestampMs'] = raw_stamp
        if result['kind'] == 'text':
            result['kind'] = 'quote'
        if result['parseStatus'] == 'ok' and status != 'embedded':
            result['parseStatus'] = 'partial_quote'
    return result
