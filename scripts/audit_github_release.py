"""Inspect publishable files and reachable Git history without printing secrets."""
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
GIT=['git','-c',f'safe.directory={ROOT.as_posix()}','-c','core.quotepath=false']
PATTERNS={
    'api_token':re.compile(rb'\b(?:sk-(?:proj-)?[A-Za-z0-9]{20,}[A-Za-z0-9_-]*|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[A-Z0-9]{16})'),
    'private_key':re.compile(rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),
    'jwt':re.compile(rb'eyJ[A-Za-z0-9_-]{12,}\.[A-Za-z0-9_-]{12,}\.[A-Za-z0-9_-]{12,}'),
    'credential_literal':re.compile(rb'''(?i)(?:api[_-]?key|access[_-]?token|refresh[_-]?token|client_secret)\s*["']?\s*[:=]\s*["'][A-Za-z0-9+/=_-]{32,}["']'''),
}
TEXT={'.py','.md','.json','.txt','.toml','.yml','.yaml','.cmd','.ps1','.ini','.cfg','.env','.cs','.xml','.svg','.js','.html','.css'}


def git(*args):
    return subprocess.check_output([*GIT,*args],cwd=ROOT)


def private_path(name):
    name=name.replace('\\','/').lower()
    path=Path(name)
    return (name.startswith(('data/','extensions/','runtime/','dist/','.codex/','.aws/','.ssh/','credentials/',
                             'image-reference/','image-inference/','voice-reference/test-fixtures/',
                             'design/character-final/qwen-image-3.0/')) or
            name=='voice-reference/prepared/asr-far-end-echo.wav' or
            re.search(r'\.(sqlite3?|db)(-.*)?$',path.name) is not None or
            path.name.startswith(('auth.json','.env','client-models.bin')) and path.name not in ('.env.example',) or
            path.suffix in ('.sqlite','.sqlite3','.db','.lnk','.jsonl') or
            name in ('config/client-preferences.json','config/gpu-fan-curve.json',
                     'config/realtime-voice.json','config/qwen-voice-enrollment.json'))


def inspect(data,location,scope,findings):
    if b'\x00' in data: return
    for kind,pattern in PATTERNS.items():
        for match in pattern.finditer(data):
            findings.append(dict(scope=scope,path=location,line=data.count(b'\n',0,match.start())+1,kind=kind))


def main():
    findings=[]
    inspect(git('log','--all','--format=%B'),'commit messages','history',findings)
    staged=git('diff','--cached','--name-only','--diff-filter=ACMRT','-z').decode('utf8').split('\0')
    for name in filter(None,staged):
        if private_path(name): findings.append(dict(scope='index',path=name,kind='private_path'))
        if int(git('cat-file','-s',':'+name))<=4_000_000:
            inspect(git('show',':'+name),name,'index',findings)
    names=set(git('ls-files','-co','--exclude-standard','-z').decode('utf8').split('\0'))-{''}
    for name in sorted(names):
        path=ROOT/name
        if not path.is_file(): continue
        if private_path(name): findings.append(dict(scope='working_tree',path=name,kind='private_path'))
        if path.stat().st_size<=4_000_000:
            inspect(path.read_bytes(),name,'working_tree',findings)
    objects={}
    for row in git('rev-list','--objects','--all').decode('utf8').splitlines():
        sha,_,name=row.partition(' ')
        if not name: continue
        if private_path(name): findings.append(dict(scope='history',path=name,kind='private_path'))
        if Path(name).suffix.lower() in TEXT or Path(name).name.startswith('.env'):
            objects[sha]=name
    if objects:
        result=subprocess.run([*GIT,'cat-file','--batch'],cwd=ROOT,input=''.join(sha+'\n' for sha in objects).encode(),capture_output=True,check=True).stdout
        offset=0
        for sha,name in objects.items():
            end=result.index(b'\n',offset)
            header=result[offset:end].split()
            size=int(header[2]); offset=end+1
            if header[1]==b'blob': inspect(result[offset:offset+size],name,'history',findings)
            offset+=size+1
    report=dict(passed=not findings,working_files=len(names),history_text_objects=len(objects),findings=findings)
    output=ROOT/'runtime/github-release-audit.json'
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(report,ensure_ascii=False))
    return int(bool(findings))


if __name__=='__main__': sys.exit(main())
