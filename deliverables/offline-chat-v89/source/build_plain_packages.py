"""Freeze and verify the four Windows packages from the standalone plain source tree."""
import argparse
import hashlib
from importlib.metadata import distribution
import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile

from web_mvp.chat_release import GROUP_RELEASE as VERSION


PROJECT_MODULES = frozenset("""
database_adapter database_wal offline_analysis offline_chat offline_completeness
offline_content offline_content_status offline_daily offline_daily_html offline_direct
offline_document_images offline_documents offline_image_html offline_images
offline_legacy_spreadsheet_annotations offline_markdown offline_media_copy
offline_media_search offline_media_summary offline_pdf_forms offline_pdf_links
offline_period offline_period_html offline_plain_source offline_plain_media
offline_plain_app offline_plain_gui offline_presentation_charts offline_presentation_links
offline_presentation_tables offline_quality offline_recovery_queue offline_reporting
offline_review offline_spreadsheet_annotations offline_spreadsheet_visibility
offline_supplements offline_supplier offline_theme offline_windows_ocr
offline_word_annotations offline_word_fields offline_word_xml rich_content wecom_archive
wecom_content wecom_media windows_media chat_release
""".split())

PACKAGE_NAMES = ('WeChat-Group-Offline','WeCom-Group-Offline','WeChat-Direct-Offline','WeCom-Direct-Offline')


def audit(exe, std_modules):
    from PyInstaller.archive.readers import CArchiveReader
    archive=CArchiveReader(str(exe))
    entry_names=set(archive.toc)
    pyz=next(name for name in entry_names if name.endswith('.pyz'))
    names={name.split('.')[0] for name in archive.open_embedded_archive(pyz).toc}
    # Third-party package internals are covered by their top-level package.
    external=set("""PIL pypdf xlrd olefile msoffcrypto cryptography cffi _cffi_backend pycparser
        zstandard typing_extensions""".split())
    unexpected=names-PROJECT_MODULES-std_modules-external
    if unexpected:
        raise ValueError('Inspect unexpected PYZ packages before release: '+str(sorted(unexpected)))
    if not {'offline_plain_gui','offline_documents','wecom_content','offline_supplier'}<=names:
        raise ValueError('Missing runtime parser modules.')
    return sorted(names & PROJECT_MODULES)


def licenses():
    python_root = Path(sys.base_prefix)
    files = {'licenses/Python/LICENSE.txt': python_root / 'LICENSE.txt',
             'licenses/Tk/license.terms': python_root / 'tcl' / 'tk8.6' / 'license.terms'}
    for package in ('PyInstaller','Pillow','pypdf','xlrd','msoffcrypto-tool','olefile',
                    'zstandard','cryptography','cffi','pycparser','typing_extensions'):
        dist = distribution(package)
        entries = [item for item in dist.files if '.dist-info/' in item.as_posix()
                   and ('/licenses/' in item.as_posix() or item.name.startswith(('LICENSE','COPYING','NOTICE')))]
        if not entries:
            raise ValueError(f'Missing distribution notices for {package}')
        for item in entries:
            files[f'licenses/{package}/{item.name}'] = dist.locate_file(item)
    return files


def build(root, output, deps):
    payload=root/'web_mvp'
    modules={path.stem for path in payload.glob('*.py')}
    if modules!=PROJECT_MODULES:
        raise ValueError(f'Source module inventory mismatch: {sorted(modules ^ PROJECT_MODULES)}')
    output.mkdir(parents=True,exist_ok=False)
    env=os.environ.copy()
    if deps:env['PYTHONPATH']=str(deps.resolve())
    else:env.pop('PYTHONPATH',None)
    if deps:sys.path.insert(0,env['PYTHONPATH'])
    build_args=[sys.executable,'-m','PyInstaller','--onedir','--console','--name','offline-chat',
        '--distpath',str(output/'dist'),'--workpath',str(output/'work'),'--specpath',str(output),
        '--paths',str(payload),'--hidden-import','zstandard','--collect-all','zstandard',
        '--exclude-module','numpy','--exclude-module','PIL.ImageQt','--exclude-module','IPython',
        '--exclude-module','pytest','--exclude-module','matplotlib','--exclude-module','pandas',
        '--exclude-module','fontTools','--exclude-module','lxml',
        str(payload/'offline_plain_app.py')]
    if deps:build_args[3:3]=['--paths',str(deps.resolve())]
    with (output/'build.log').open('wb') as log:
        subprocess.run(build_args,cwd=root,env=env,stdout=log,stderr=subprocess.STDOUT,check=True)
    dist=output/'dist'/'offline-chat'
    exe=dist/'offline-chat.exe'
    pyz_modules=audit(exe,set(sys.stdlib_module_names))
    packages=output/'packages';packages.mkdir()
    # Python, Tcl/Tk and the file readers are distributed in one directory.
    runtime=[p for p in sorted(dist.rglob('*')) if p.is_file() and p!=exe]
    unexpected=[p for p in runtime if p.suffix.lower() in ('.exe','.bat','.cmd','.ps1')]
    if unexpected:raise ValueError('Unexpected runtime executable: '+str(unexpected))
    notices = licenses()
    records=[]
    for name in PACKAGE_NAMES:
        archive=packages/f'{name}-{VERSION}-Windows-x64.zip'
        entry=name+'.exe'
        with zipfile.ZipFile(archive,'x',zipfile.ZIP_DEFLATED,compresslevel=3) as z:
            z.write(exe,entry)
            for item in runtime:z.write(item,item.relative_to(dist))
            z.writestr('Start.cmd',f'@echo off\r\npushd "%~dp0"\r\n"{entry}" %*\r\nset "rc=%errorlevel%"\r\npopd\r\nexit /b %rc%\r\n'.encode('ascii'))
            z.write(root/'README.md','README.md')
            for label,path in notices.items():
                z.write(path,label)
        with archive.open('rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
        records.append({'name':archive.name,'bytes':archive.stat().st_size,'sha256':digest,'executable':entry})
    (output/'package-audit.json').write_text(json.dumps({'version':VERSION,'python':sys.version,
        'projectModulesInPYZ':pyz_modules,'packages':records},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return records


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--deps',type=Path,help='Optional directory containing the installed build dependencies')
    args=parser.parse_args()
    print(json.dumps(build(Path(__file__).resolve().parent,args.output.resolve(),args.deps),indent=2))
