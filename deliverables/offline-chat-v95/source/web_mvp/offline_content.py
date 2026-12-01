"""Loss-aware interpretation for local archives; source columns stay in JSONL.

No URL is fetched. Display names and textual @ tokens are never identity proof.
"""
import hashlib
import re

from database_adapter import DatabaseAdapter, GROUP_ID, _decode
from rich_content import closed_record_prefix, http_links, number, plain, record_payload, sticker_label, strip_sender, xml_root, xml_text as _node_text

MAX_DEPTH = 10
MAX_RECORD_ITEMS = 10000
_UNPARSED = object()


def body_text(item):
    attempts = []
    for field in ('compress_content', 'message_content'):
        value = item.get(field)
        if value in (None, '', b''):
            continue
        text, status = _decode(value)
        attempts.append({'field': field, 'status': status})
        if status == 'ok':
            return text, status, attempts
    if not attempts:
        return '', 'ok', []
    return '', attempts[0]['status'], attempts


def _fields(node):
    if node is None:
        return {}
    return {'attributes': dict(node.attrib), 'fields': {
        child.tag: child.text or '' for child in node if len(child) == 0}}


def _system_template(template, body):
    """Use display names in template order, keeping unresolved slots visible."""
    replacements = {}
    for link in template.findall('./link_list/link'):
        names = [name.text for name in link.findall('./memberlist/member/nickname') if name.text]
        value = '、'.join(names) or link.findtext('plain') or link.findtext('title')
        if link.get('name') and value:
            replacements[link.get('name')] = value
    missing = set()
    def fill(match):
        key = match[1]
        if key in replacements:
            return replacements[key]
        missing.add(key)
        return match[0]
    return re.sub(r'\$([A-Za-z0-9_]+)\$', fill, body), missing


def _record(text, depth, prefix):
    if depth > MAX_DEPTH:
        return {'items': [], 'status': 'depth_limit'}
    root = xml_root(text) if isinstance(text, str) else text
    recovered = root is None
    if recovered:
        root = closed_record_prefix(text) if text else None
        if root is None:
            return {'items': [], 'status': 'invalid_xml'}
    nodes = root.findall('./datalist/dataitem')
    items = []
    for index, node in enumerate(nodes[:MAX_RECORD_ITEMS]):
        datatype = number(node.get('datatype'))
        part = f'{prefix}.{index}' if prefix else str(index)
        row = {'part': part, 'dataType': datatype, 'dataId': node.get('dataid', ''),
               'senderName': node.findtext('sourcename') or '',
               'senderId': node.findtext('sourceusername') or node.findtext('fromusr') or '',
               'time': node.findtext('sourcetime') or node.findtext('srcMsgCreateTime') or '',
               'text': node.findtext('datadesc') or node.findtext('datatitle') or '',
               'metadata': _fields(node)}
        row['kind'] = {1: 'text', 2: 'image', 3: 'voice', 4: 'video', 5: 'link',
                       6: 'location', 8: 'file', 17: 'record'}.get(datatype, 'unknown')
        row['links'] = [value for value in (node.findtext('weburl'), node.findtext('url')) if value]
        if datatype == 1:
            row['links'] = list(dict.fromkeys([*row['links'], *http_links(row['text'])]))
        elif datatype == 5:
            # Forwarded web cards can put their readable fields inside weburlitem.
            title = node.findtext('datatitle', '')
            description = node.findtext('datadesc', '')
            row['title'] = title if title.strip() else node.findtext('weburlitem/title', '')
            row['description'] = description if description.strip() else node.findtext('weburlitem/desc', '')
            urls = [*row['links'], node.findtext('weburlitem/link', '')]
            row['links'] = list(dict.fromkeys(url.strip() for url in urls if url.strip()))
            row['text'] = row['description'] if row['description'].strip() else row['title']
            if not (row['text'].strip() or row['links']):
                row['parseStatus'] = 'unsupported_link_fields'
        if row['kind'] in ('image', 'video', 'file', 'voice'):
            row['media'] = {'filename': node.findtext('datatitle') or row['kind'],
                            'md5': node.findtext('fullmd5') or node.findtext('md5') or '',
                            'size': number(node.findtext('datasize')),
                            'duration': number(node.findtext('duration'))}
        if datatype == 6:
            loc = node.find('locitem')
            location = {}
            for key, alias in (('x', 'lat'), ('y', 'lng'), ('label', 'label'), ('poiname', 'poiname')):
                if loc is not None:
                    location[key] = loc.findtext(alias) or loc.get(alias) or loc.findtext(key) or loc.get(key) or ''
            row['location'] = location
            labels = [row['text'], location.get('label'), location.get('poiname')]
            if location.get('x') and location.get('y'):
                labels.append(location['x'] + ', ' + location['y'])
            row['text'] = ' · '.join(dict.fromkeys(value for value in labels if value))
            if not (location.get('label') or location.get('poiname') or (location.get('x') and location.get('y'))):
                row['parseStatus'] = 'unsupported_location_fields'
        if datatype == 17:
            row['record'] = _record(record_payload(node, 'recordxml', 'recorditem'), depth + 1, part)
        row.setdefault('parseStatus', 'unsupported_forward_payload' if row['kind'] == 'unknown'
                       else row.get('record', {}).get('status', 'ok'))
        items.append(row)
    complete = bool(items) and all(item['parseStatus'] == 'ok' for item in items)
    record = {'title': root.findtext('title') or '', 'description': root.findtext('desc') or '',
            'items': items, 'count': len(nodes),
            'status': 'item_limit' if len(nodes) > MAX_RECORD_ITEMS else 'ok' if complete else 'partially_supported'}
    listing = root.find('datalist')
    declared = listing.get('count', '').strip() if listing is not None else ''
    if re.fullmatch('[0-9]{1,18}', declared) and (recovered or int(declared) != len(nodes)):
        record['declaredCount'] = int(declared)
    if record['status'] != 'item_limit':
        if recovered:
            record['status'] = 'incomplete_forward_record'
        elif 'declaredCount' in record:
            record['status'] = 'declared_count_mismatch'
    return record


def interpret(text, local_type, depth=0, *, root=_UNPARSED):
    base, subtype = local_type & 0xffffffff, local_type >> 32
    result = {'kind': 'unknown', 'text': text, 'baseType': base,
              'subType': subtype, 'links': [], 'parseStatus': 'ok'}
    if depth > MAX_DEPTH:
        return {**result, 'text': '', 'parseStatus': 'depth_limit'}
    if base == 1:
        result.update(kind='text', links=http_links(text))
        return result
    if root is _UNPARSED:
        root = xml_root(text)
    if root is None:
        if base == 47:
            return {**result, 'kind': 'emoji', 'text': '表情', 'parseStatus': 'invalid_or_non_xml'}
        return {**result, 'kind': 'system' if base in (10000, 10002) else 'unknown',
                'parseStatus': 'plain_system' if base in (10000, 10002) else 'invalid_or_non_xml'}
    if root.tag == 'sysmsg' or base in (10000, 10002):
        revoke = root.find('.//revokemsg')
        result.update(kind='revoke' if revoke is not None else 'system',
                      metadata=_fields(root))
        if revoke is not None:
            for field in ('replacemsg', 'content'):
                notice = plain(revoke.findtext(field) or '')
                if notice:
                    break
            else:
                notice = '一条消息已撤回'
            result['text'] = notice
            result['revokedServerId'] = revoke.findtext('newmsgid') or revoke.findtext('msgid') or ''
            session = revoke.findtext('session')
            if session:
                result['revokeChatId'] = session
        else:
            template = root.find('.//content_template')
            body = template.findtext('template') if template is not None else ''
            if body:
                result['text'], missing = _system_template(template, body)
                if missing:
                    result.update(parseStatus='partial_system_template', unresolvedTemplateFields=sorted(missing))
            else:
                result['text'] = ' '.join(root.itertext()).strip()
        return result
    elements = {3: ('image', 'img'), 34: ('voice', 'voicemsg'),
                43: ('video', 'videomsg'), 62: ('video', 'videomsg'),
                47: ('emoji', 'emoji'), 48: ('location', 'location'),
                42: ('contact', 'msg'), 50: ('call', 'voipmsg')}
    if base in elements:
        kind, tag = elements[base]
        node = root if root.tag == tag else root.find('.//' + tag)
        if kind == 'location' and node is None:
            node = root if root.tag == 'locationdetail' else root.find('.//locationdetail')
        result.update(kind=kind, text=kind, metadata=_fields(node))
        attrs = node.attrib if node is not None else {}
        if kind == 'location':
            result['location'] = {key: attrs.get(key, '') for key in ('x', 'y', 'label', 'poiname')}
            if not any(result['location'].values()):
                result['parseStatus'] = 'unsupported_location_fields'
            result['text'] = ' · '.join(dict.fromkeys(value for value in
                (attrs.get('label'), attrs.get('poiname')) if value)) or '位置'
        elif kind == 'contact':
            result['contact'] = {key: attrs.get(key, '') for key in ('username', 'nickname', 'alias')}
            result['text'] = (result['contact']['nickname'] or result['contact']['alias'] or
                              result['contact']['username'] or '名片')
        if kind in ('image', 'video', 'emoji', 'voice'):
            attrs = node.attrib if node is not None else {}
            result['media'] = {'filename': kind, 'md5': attrs.get('md5', ''),
                               'size': number(attrs.get('length') or attrs.get('lengthsize')),
                               'duration': number(attrs.get('playlength') or attrs.get('voicelength')),
                               'attributes': dict(attrs)}
            if kind == 'emoji':
                result['text'] = sticker_label(attrs)
                result['media']['filename'] = '表情'
                if attrs.get('productid'):
                    result['media']['productId'] = attrs['productid']
        return result
    if base == 49:
        app = root if root.tag == 'appmsg' else root.find('appmsg')
        if app is None:
            return {**result, 'parseStatus': 'missing_appmsg'}
        app_type = number(app.findtext('type')) or subtype
        title = app.findtext('title') or ''
        result.update(appType=app_type, text=title, description=app.findtext('des') or '',
                      metadata=_fields(app), kind={3: 'music', 4: 'video_card', 5: 'link',
                      6: 'file', 19: 'record', 33: 'miniprogram', 36: 'miniprogram',
                      51: 'finder', 57: 'quote', 63: 'finder',
                      2000: 'transfer', 2001: 'redpacket'}.get(app_type, 'card'))
        result['links'] = [value for value in (app.findtext('url'), app.findtext('lowurl')) if value]
        if app_type in (33, 36):
            info = app.find('weappinfo')
            result['miniProgram'] = {
                'appId': info.findtext('appid', '') if info is not None else '',
                'username': info.findtext('username', '') if info is not None else '',
                'pagePath': info.findtext('pagepath', '') if info is not None else ''}
        if app_type == 6:
            result['media'] = {'filename': title or 'file', 'md5': app.findtext('md5') or app.findtext('appattach/md5') or '',
                               'size': number(app.findtext('appattach/totallen')),
                               'extension': app.findtext('appattach/fileext') or ''}
        elif app_type == 2000:
            amount = app.findtext('wcpayinfo/feedesc') or ''
            memo = app.findtext('wcpayinfo/pay_memo') or ''
            result['payment'] = {'amountText': amount, 'memo': memo}
            parts = [title or '微信转账']
            if amount.strip():
                parts.append('卡片金额：' + amount)
            else:
                result['parseStatus'] = 'transfer_amount_unavailable'
            if memo.strip():
                parts.append('转账备注：' + memo)
            result['text'] = '\n'.join(parts)
        elif app_type == 19:
            result['record'] = _record(record_payload(app, 'recorditem'), depth + 1, '')
            result['parseStatus'] = result['record']['status']
        elif app_type == 57:
            refer = app.find('refermsg')
            if refer is None:
                result['parseStatus'] = 'unsupported_quote_schema'
            else:
                content = _node_text(refer, 'content')
                if not content.strip():
                    result['parseStatus'] = 'partial_quote'
                source_type = refer.findtext('type')
                origin = refer.findtext('fromusr') or ''
                group = origin if GROUP_ID.fullmatch(origin) else ''
                result['quote'] = {'senderId': refer.findtext('chatusr') or ('' if group else origin),
                    'senderName': refer.findtext('displayname') or '', 'serverId': refer.findtext('svrid') or '',
                    'sourceType': number(source_type) if source_type is not None else None,
                    'embeddedContentPresent': bool(content.strip()),
                    'message': interpret(content, number(source_type), depth + 1)}
                if group:
                    result['quote']['sourceChatId'] = group
                if content.strip():
                    result['quote']['embeddedContentSha256'] = hashlib.sha256(content.encode('utf-8')).hexdigest()
        return result
    return {**result, 'parseStatus': 'unknown_type', 'metadata': _fields(root)}


def _outer_msgsource(root):
    nodes = [root]
    while nodes:
        node = nodes.pop()
        if node.tag == 'msgsource':
            return node
        if node.tag not in ('recorditem', 'recordxml', 'refermsg'):
            nodes.extend(reversed(node))
    return None


def mentions(item, raw_text, *, root=_UNPARSED):
    ids, status = DatabaseAdapter._mentions(item)
    content = strip_sender(raw_text)
    if '<msgsource' in content:
        if root is _UNPARSED or (root is None and content != raw_text):
            root = xml_root(content)
        source = _outer_msgsource(root) if root is not None else None
        if source is not None:
            embedded = source.findtext('.//atuserlist') or ''
            extra, _ = DatabaseAdapter._mentions({'atuserlist': embedded})
            ids = sorted(set(ids) | set(extra))
            if status != 'invalid':
                status = 'structured' if ids else 'none'
    return {'ids': ids, 'everyone': 'notify@all' in ids, 'status': status,
            'displayTokens': re.findall(r'@[^\s@<>]{1,100}', content) if int(item['local_type']) & 0xffffffff == 1 else []}
