"""Time the real publish implementation, using the generated XLSX benchmark input.

python benchmark_publish_stages.py --output publish-stages.json
Requires Python 3.14, openpyxl and the v94/v95 source directories beside each other.
"""
from argparse import ArgumentParser, Namespace
from collections import Counter
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
from time import perf_counter_ns
from types import SimpleNamespace
from unittest.mock import patch

from benchmark_forwarded_media import CHECKS, inspect_export, wechat_fixture


def measure(metrics, key, func, *args, **kwargs):
    begin = perf_counter_ns()
    try:
        return func(*args, **kwargs)
    finally:
        metrics[key] += perf_counter_ns() - begin


class CopyStream:
    def __init__(self, stream, counts, times, side):
        self.stream, self.counts, self.times, self.side = stream, counts, times, side

    def __enter__(self):
        self.stream.__enter__()
        return self

    def __exit__(self, *exc):
        return measure(self.times, self.side + 'Close', self.stream.__exit__, *exc)

    def read(self, size):
        data = measure(self.times, 'read', self.stream.read, size)
        self.counts['readBytes'] += len(data)
        return data

    def write(self, data):
        written = measure(self.times, 'write', self.stream.write, data)
        self.counts['writtenBytes'] += written
        return written


def profiled_publish(args, mode):
    import offline_plain_app as app
    import offline_review as review
    local = threading.local()
    jobs, main = [], Counter()
    old_copy, old_open = review._copy_file, Path.open
    old_read, old_write = Path.read_text, Path.write_text
    old_stat, old_sha = review.shutil.copystat, review.hashlib.sha256

    def copy(job):
        local.times, local.counts = Counter(), Counter()
        try:
            elapsed = perf_counter_ns()
            result = old_copy(job)
            elapsed = perf_counter_ns() - elapsed
            local.times['fileOther'] = elapsed - sum(local.times.values())
            jobs.append((threading.get_ident(), local.times, local.counts))
            return result
        finally:
            del local.times, local.counts

    def open_path(path, mode='r', *a, **kw):
        if not hasattr(local, 'times') or mode not in ('rb', 'xb'):
            return old_open(path, mode, *a, **kw)
        side = 'source' if mode == 'rb' else 'target'
        stream = measure(local.times, side + 'Open', old_open, path, mode, *a, **kw)
        return CopyStream(stream, local.counts, local.times, side)

    def checksum():
        digest = old_sha()
        def update(data):
            measure(local.times, 'sha256Update', digest.update, data)
            local.counts['hashedBytes'] += len(data)
        return SimpleNamespace(update=update, hexdigest=digest.hexdigest)

    def stat(*a, **kw):
        return measure(local.times, 'copystat', old_stat, *a, **kw)

    def manifest_read(path, *a, **kw):
        return measure(main, 'manifestRead', old_read, path, *a, **kw) if path.name == 'manifest.json' else old_read(path, *a, **kw)

    def manifest_write(path, *a, **kw):
        return measure(main, 'manifestWrite', old_write, path, *a, **kw) if path.name == 'manifest.json' else old_write(path, *a, **kw)

    with ExitStack() as stack:
        def replace(obj, name, value):
            stack.enter_context(patch.object(obj, name, value))
        def timed(key, func):
            def wrapped(*a, **kw):
                return measure(main, key, func, *a, **kw)
            return wrapped
        replace(review, '_copy_file', copy)
        replace(Path, 'open', open_path)
        replace(Path, 'read_text', manifest_read)
        replace(Path, 'write_text', manifest_write)
        replace(review.shutil, 'copystat', stat)
        replace(review, 'hashlib', SimpleNamespace(sha256=checksum))
        replace(review, 'json', SimpleNamespace(loads=timed('manifestDecode', json.loads), dumps=timed('manifestEncode', json.dumps)))
        for name, key in [('_copy_reviewed_files', 'copyAndVerify'), ('write_json', 'writeReview'),
                          ('completion_report', 'writeCompletionReport'), ('_hash_file', 'rehashFinalMetadata'),
                          ('publish_directory', 'publishDirectory')]:
            replace(review, name, timed(key, getattr(review, name)))
        start = perf_counter_ns()
        app.publish(args, 'wechat', mode)
        total = perf_counter_ns() - start
    main['other'] = total - sum(main.values())
    assert main['other'] >= 0
    times, counts = Counter(), Counter()
    for _, job_times, job_counts in jobs:
        times.update(job_times)
        counts.update(job_counts)
    files = json.loads((Path(args.review)/'review-state.json').read_bytes())['files']
    byte_count = sum(f['bytes'] for f in files)
    assert len(jobs) == len(files) and all(counts[key] == byte_count for key in ('readBytes','writtenBytes','hashedBytes'))
    return dict(totalMs=total/1e6, wallMs={k:t/1e6 for k,t in main.items()}, copyJobCumulativeMs={k:t/1e6 for k,t in times.items()},
                workerThreadsObserved=len({tid for tid,_,_ in jobs}), copiedFiles=len(files), copiedBytes=byte_count)


def worker(source_tree, source_db, chat, mode, review, output):
    sys.path.insert(0, source_tree)
    import offline_plain_app as app
    args = Namespace(source=source_db, chat=chat, self_id='10', attachments=None, start=None, end=None,
                     review=review, output=output, confirm=CHECKS, ocr=False, ocr_images=False)
    if not Path(review).exists():
        app.prepare(args, 'wechat', mode)
    print(json.dumps(profiled_publish(args, mode)))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    releases = Path(__file__).resolve().parents[2]
    results = {}
    with TemporaryDirectory() as work:
        root = Path(work)
        fixtures = {m:wechat_fixture(root/m, m) for m in ('group','direct')}
        for i in range(3):
            for ver in (('v94','v95') if i % 2 == 0 else ('v95','v94')):
                tree = releases/f'offline-chat-{ver}/source/web_mvp'
                for mode, (db, chat, gold) in fixtures.items():
                    out = root/f'{ver}-{mode}-out-{i}'
                    cmd = [sys.executable,'-B','-X','utf8',__file__,'--worker',tree,db,chat,mode,root/f'{ver}-{mode}-review',out]
                    proc = subprocess.run(cmd, check=True, capture_output=True)
                    metrics = json.loads(proc.stdout)
                    _, _, verified = inspect_export(out, gold)
                    assert len(verified) == (24 if ver == 'v94' else len(gold))
                    metrics['verifiedXlsx'] = len(verified)
                    record = results.setdefault(mode, {}).setdefault(ver, dict(runs=[],publishModuleSha256=sha256((tree/'offline_review.py').read_bytes()).hexdigest()))
                    record['runs'].append(metrics)
    for modes in results.values():
        for record in modes.values():
            runs = record['runs']
            record['medianTotalMs'] = median(r['totalMs'] for r in runs)
            for field in ('wallMs', 'copyJobCumulativeMs'):
                record['median'+field[0].upper()+field[1:]] = {k:median(r[field][k] for r in runs) for k in runs[0][field]}
    report = dict(input='benchmark_forwarded_media.wechat_fixture 创建的合成 SQLite 和 27 份独立报价 XLSX。各版本和轮次使用相同源文件。'
                  '各入口、各版本先 prepare 一次，然后每轮从同一复核结果发布到全新目录；画像和输出 XLSX 复核在计时之外。',
                  measurement='直接调用源码 offline_plain_app.publish，PC 上 perf_counter_ns 的仪器化墙钟，单位毫秒。'
                  '排除 EXE 进程启动及 prepare，每组 3 轮。探针保留所有文件访问、校验、目录切换。读取通常已有系统缓存。',
                  wallMs='每次运行的顶层墙钟互斥且合计等于 totalMs。copyAndVerify 包括目录遍历与输出子目录创建、调度、全部逐文件复制校验。'
                  'writeReview、writeCompletionReport 分别包括生成和写 review.json、完成报告。manifestRead/Decode/Encode/Write 对应最终清单的读、反序列化、'
                  '序列化和写出。rehashFinalMetadata 是两份已改小文件的 SHA-256 回读。publishDirectory 是最后目录发布。other 含读复核状态、审批、'
                  '生成中间目录、stat、重建清单条目和其余主线程工作。逐项中位数独立计算，不能要求各列中位数之和恰等于总中位数。',
                  copyJobCumulativeMs='copyAndVerify 内逐文件分解，同一文件各项互斥，跨文件按工作线程累计墙钟，包含等待。不可与上层 copyAndVerify 相加，'
                  '不可从整个发布或复制阶段墙钟中减去并发线程累计值。read/write 是 Python 缓冲流的字节读写调用；targetClose 包含关闭时冲刷缓冲区。'
                  'sourceOpen/sourceClose/targetOpen 以实际操作计时。sha256Update 只计逐块摘要更新，copystat 为复制文件时间戳等元数据。'
                  'fileOther 为每个任务剩余时间，包括摘要初始化和最终尺寸/摘要比较、循环和探针开销。非物理磁盘耗时或线程 CPU 时间。',
                  integrity='复制文件数与复核清单行数相同，逐轮核对读、写、SHA 更新的字节数都等于复核清单字节总和；对正式导出的 XLSX 重新核对原件、摘要和报价坐标。',
                  results=results)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf8')


if __name__ == '__main__':
    if '--worker' in sys.argv:
        worker(*sys.argv[2:])
    else:
        main()
