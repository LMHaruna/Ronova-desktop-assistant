import concurrent.futures
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
TARGET=ROOT/'runtime/ui-acceptance'
MODULES='theme library_foldout_theme codex_workspace model_providers codex_chat companion incoming_calls desktop_sort desktop_client startup_assets client_models client_memory memory_safety memory_summary memory_assistant bond_oath game_fps gpu_cooling workspace_capture workspace_voice workspace_design settings_design call_design companion_design launcher_design markup_design shared_controls reply_actions chat_ui_stability page_transitions transition_cache relationship_portraits autostart global_hotkey native_resources tts_selection client_lore'.split()
def run(name):
    name='scripts.test_'+name
    begin=time.monotonic()
    env={**os.environ,'QT_QPA_PLATFORM':'offscreen','PYTHONPATH':str(ROOT)+';'+str(ROOT/'scripts'),'RONOVA_PREVIEW_DIR':str(TARGET/'previews')}
    try:
        completed=subprocess.run([sys.executable,'-X','utf8','-B','-m','unittest',name,'-v'],cwd=ROOT,env=env,capture_output=True,text=True,encoding='utf8',errors='replace',timeout=240)
        output=completed.stdout+completed.stderr
        result=dict(module=name,code=completed.returncode,seconds=round(time.monotonic()-begin,2),tests=int(next(iter(re.findall(r'Ran (\d+) tests?',output)),0)))
    except subprocess.TimeoutExpired as error:
        output=str(error); result=dict(module=name,code='timeout',seconds=240,tests=0)
    (TARGET/(name+'.log')).write_text(output,encoding='utf8')
    print(json.dumps(result),flush=True)
    return result
if __name__=='__main__':
    TARGET.mkdir(parents=True,exist_ok=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(run,MODULES))
    (TARGET/'results.json').write_text(json.dumps(results,indent=2),encoding='utf8')
    sys.exit(int(any(row['code']!=0 for row in results)))
