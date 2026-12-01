"""Desktop and CLI for reading a user-selected plaintext database copy."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import multiprocessing
import os
from pathlib import Path
import sys
import tempfile
import uuid

from chat_release import GROUP_RELEASE as VERSION


PACKAGES = {
    'WeChat-Group-Offline': ('wechat', 'group'), 'WeChat-Direct-Offline': ('wechat', 'direct'),
    'WeCom-Group-Offline': ('wecom', 'group'), 'WeCom-Direct-Offline': ('wecom', 'direct'),
}


def read_json(path):
    return json.loads(path.read_bytes())


def separate(destination, inputs):
    for path in inputs:
        if path and destination.resolve().is_relative_to(Path(path).resolve()):
            raise ValueError('请在输入资料目录之外选择新的输出目录。')


@contextmanager
def open_archive(args, client):
    from offline_chat import LocalArchive
    from offline_plain_source import snapshot
    from wecom_archive import WeComArchive
    with tempfile.TemporaryDirectory(prefix='offline-source-') as work:
        target = Path(work) / 'db'
        source = snapshot(args.source, target, client)
        config = {'sourceRoot': str(source), 'ocrEnabled':getattr(args,'ocr',False),
                  'ocrImages':getattr(args,'ocr_images',False)}
        if args.attachments:
            folder = Path(args.attachments).resolve(strict=True)
            if not folder.is_dir():
                raise ValueError('附件来源应为文件夹。')
            config['supplementRoot'] = str(folder)
        cls = WeComArchive if client == 'wecom' else LocalArchive
        archive = cls(target, args.self_id, config)
        with archive.integrity_scope():
            yield archive


def prepare(args, client, mode, *, progress=None):
    from offline_direct import select
    from offline_plain_source import file_digest
    from offline_review import atomic_write_json
    review = Path(args.review).resolve()
    separate(review, [args.source, args.attachments])
    if review.exists():
        raise ValueError('复核输出目录已存在。请选择新目录。')
    review.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=review.parent, prefix='.review-build-') as temp:
        staged = Path(temp) / 'review'
        staged.mkdir()
        with open_archive(args, client) as archive:
            chat = select(archive, chat_id=args.chat, mode=mode)
            result = archive.export(staged / 'preview', chat_id=chat['id'], start=args.start,
                                    end=args.end, copy_media=True, report_destination=review / 'preview', progress=progress)
            source = Path(archive.media_config['sourceRoot'])
            result['sourceRoot'] = str(source)
            manifest = staged / 'preview' / 'manifest.json'
            atomic_write_json(manifest, result)
            summary = {name: result[name] for name in ('chat','coverage','exportedRows','kinds','parseStatuses','warnings','limitations')}
            quality = result['contentQuality']
            summary['affectedMessages'] = quality['affectedMessages']
            summary['gapOccurrences'] = quality['counts'].get('occurrences', 0)
            summary.update(version=1, client=client, conversationMode=mode, reviewId=uuid.uuid4().hex,
                           accountDirectory=source.parent.name if source.name in {'Data','db_storage'} else source.name,
                           selfId=archive.state['self_id'], peerId=chat.get('peerId'),
                           startDate=args.start, endDate=args.end, copyMediaRequested=True,
                           sourceFingerprint=hashlib.sha256(str(source).encode()).hexdigest())
            files = result['artifacts'] + [{'path':manifest.name, 'bytes':manifest.stat().st_size,
                                            'sha256':file_digest(manifest)}]
            state = {'summary':summary,'files':sorted(files, key=lambda item:Path(item['path'])),
                     'sources':[str(source), str(Path(args.attachments).resolve())] if args.attachments else [str(source)]}
            atomic_write_json(staged / 'review-state.json', state)
        staged.rename(review)
    return {'review': str(review), 'preview':str(review/'preview'/'chat.html'), 'summary':summary}


def publish(args, client, mode):
    from offline_review import publish_review
    folder = Path(args.review).resolve()
    state = read_json(folder / 'review-state.json')
    summary = state['summary']
    if (client, mode) != (summary['client'],summary['conversationMode']):
        raise ValueError('复核材料属于其他入口。')
    destination = Path(args.output).resolve()
    separate(destination, [folder, *state['sources']])
    pending = {**state, 'root':folder/'preview'}
    report = publish_review(pending, destination, {key:True for key in args.confirm})
    return {'output':str(destination),'exportedRows':report['exportedRows'],'reviewId':summary['reviewId']}


def dates(root, start, end):
    if start and end:
        return start,end
    minimum=maximum=None
    with (root/'messages.jsonl').open(encoding='utf-8') as stream:
        for line in stream:
            stamp = (json.loads(line).get('time') or '')[:10]
            if stamp:
                minimum = min(minimum,stamp) if minimum else stamp
                maximum = max(maximum,stamp) if maximum else stamp
    if not minimum:
        raise ValueError('消息日期未知，请显式指定画像起止日期。')
    return start or minimum,end or maximum


def profile_scope(args, client, mode):
    export = Path(args.export).resolve()
    review = read_json(export/'review.json')
    if (client,mode)!=(review.get('client'),review.get('conversationMode')):
        raise ValueError('正式导出属于其他入口。')
    chat = review['chat']['id']
    start,end = dates(export,args.start,args.end)
    return export, chat, start, end


def speakers(args, client, mode):
    from offline_supplier import load_materials, speaker_choices
    if mode != 'group':
        raise ValueError('私聊画像按已核对的会话对方归属，无需选择群发言人。')
    export, chat, start, end = profile_scope(args, client, mode)
    materials = load_materials([export], client=client, chat_ids=[chat], start=start, end=end)
    return {'chatId':chat, 'start':start, 'end':end, 'speakers':speaker_choices(materials)}


def profile(args, client, mode):
    from offline_supplier import build_supplier_report
    export, chat, start, end = profile_scope(args, client, mode)
    return build_supplier_report([export],client=client,chat_ids=[chat],start=start,end=end,
        supplier_label=args.supplier,output=args.output,version=VERSION,
        group_speakers={chat:args.speaker} if mode=='group' else {})


def dispatch(args, client, mode, *, progress=None):
    if args.action=='list':
        from offline_direct import conversations
        with open_archive(args, client) as archive:
            rows = conversations(archive,mode)
            result = {'conversations':rows}
            if client == 'wecom' and mode == 'direct' and not rows and not archive.state['self_id']:
                result['notice'] = '未找到可确认的企微私聊。请核对用户和会话成员表，填写本人 ID 后重新读取。'
            return result
    if args.action == 'prepare':
        return prepare(args, client, mode, progress=progress)
    return {'publish':publish,'profile':profile,'speakers':speakers}[args.action](args,client,mode)


def parser(mode=None):
    result=argparse.ArgumentParser(description='从明文 SQLite 副本解析并复核导出聊天记录')
    result.add_argument('--version',action='version',version=VERSION)
    sub=result.add_subparsers(dest='action',required=True)
    actions = ['list','prepare','publish','profile']
    if mode != 'direct':
        actions.append('speakers')
    for action in actions:
        command=sub.add_parser(action)
        if action in ('list','prepare'):
            command.add_argument('--source',required=True)
            command.add_argument('--self-id',default='')
            command.add_argument('--attachments')
        if action=='prepare':
            command.add_argument('--chat',required=True)
            command.add_argument('--document-ocr','--ocr',dest='ocr',action='store_true',help='对文档中的图像启用本机 OCR')
            command.add_argument('--ocr-images',action='store_true',help='对聊天图片启用本机 OCR')
        if action in ('prepare','publish'):
            command.add_argument('--review',required=True)
        if action in ('prepare','profile','speakers'):
            command.add_argument('--start')
            command.add_argument('--end')
        if action in ('publish','profile'):
            command.add_argument('--output',required=True)
        if action=='publish':
            command.add_argument('--confirm',nargs='+',required=True)
        if action in ('profile','speakers'):
            command.add_argument('--export',required=True)
        if action=='profile':
            command.add_argument('--supplier',required=True)
            command.add_argument('--speaker',action='append',default=[])
    return result


def main():
    if getattr(sys,'frozen',False):
        client,mode=PACKAGES[Path(sys.executable).stem]
        argv=sys.argv[1:]
    else:
        dev=argparse.ArgumentParser(add_help=False)
        dev.add_argument('--package',choices=PACKAGES,required=True)
        args,argv=dev.parse_known_args()
        client,mode=PACKAGES[args.package]
    if not argv:
        from offline_plain_gui import run
        run(client,mode)
        return 0
    for stream in (sys.stdout, sys.stderr):
        if stream is not None:
            stream.reconfigure(encoding='utf-8')
    args=parser(mode).parse_args(argv)
    try:
        result=dispatch(args,client,mode)
    except Exception as error:
        print(json.dumps({'ok':False,'error':str(error)},ensure_ascii=False))
        return 2
    print(json.dumps({'ok':True,**result},ensure_ascii=False))
    return 0


if __name__=='__main__':
    multiprocessing.freeze_support()
    raise SystemExit(main())
