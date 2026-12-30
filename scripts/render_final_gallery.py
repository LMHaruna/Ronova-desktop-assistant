import concurrent.futures
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
def render(name):
    env={**os.environ,'QT_QPA_PLATFORM':'offscreen','PYTHONPATH':str(ROOT)+';'+str(ROOT/'scripts')}
    source="import runpy,sys; from unittest.mock import patch; sys.argv=['scripts/"+name+".py','after']; patcher=patch('client_codex.CodexAppServer.start'); patcher.start(); runpy.run_path(sys.argv[0],run_name='__main__')"
    result=subprocess.run([sys.executable,'-X','utf8','-B','-c',source],cwd=ROOT,env=env,capture_output=True,text=True,encoding='utf8',errors='replace',timeout=180)
    print(name,result.returncode,result.stdout[-160:],result.stderr[-500:],flush=True)
    return dict(script=name,code=result.returncode)
if __name__=='__main__':
    names=['render_launcher_review','render_call_review','render_chat_review','render_settings_review','render_desktop_review','render_markup_review','render_workspace_review']
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        rows=list(pool.map(render,names))
    (ROOT/'runtime/ui-acceptance/render-results.json').write_text(json.dumps(rows,indent=2),encoding='utf8')
    sys.exit(int(any(row['code'] for row in rows)))
