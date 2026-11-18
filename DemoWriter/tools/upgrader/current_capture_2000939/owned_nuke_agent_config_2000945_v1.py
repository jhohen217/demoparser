"""Temporarily test a Nuke T model through ordinary server map settings.

Only installs when no server override exists. Closing the owned client must
precede removal; an unexpected replacement is preserved and reported.
The game's merge may retain existing models; native selection must be checked.
"""
from contextlib import contextmanager
import json
import hashlib
import os
from pathlib import Path
import subprocess

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..dockcase_output_path_v1 import fresh_directory


CONFIG = io.GAME/'csgo/gamemodes_server.txt'
CONTENT = ('"GameModes_Server.txt"\n{\n "maps"\n {\n  "de_nuke"\n  {\n'
           '   "t_models"\n   {\n    "tm_balkan_variantg" ""\n   }\n  }\n }\n}\n').encode('utf8')


def no_client():
    value = subprocess.run(['powershell.exe','-NoProfile','-Command',
        'if(Get-Process cs2 -ErrorAction SilentlyContinue){exit 1}'],capture_output=True)
    io.require(value.returncode == 0, 'No client may use the temporary map-model settings')


@contextmanager
def installed(out):
    out = fresh_directory(out)
    out.mkdir()
    no_client();io.ordinary_path(CONFIG.parent,(io.GAME,))
    io.require(not os.path.lexists(CONFIG), 'Preserve existing server map settings')
    ref = dict(path=str(CONFIG),bytes=len(CONTENT),sha256=hashlib.sha256(CONTENT).hexdigest().upper())
    initial = out/'installed.json'
    created = False
    try:
        with CONFIG.open('xb') as stream:
            created = True
            stream.write(CONTENT)
        io.require(io.pin(CONFIG)==ref,'Owned map configuration write differs')
        info = dict(schema='owned-nuke-agent-config.2000945.v1',producer=io.pin(__file__),
            config=ref,original_absent=True,model='tm_balkan_variantg',map='de_nuke')
        with initial.open('x',encoding='utf8',newline='') as stream:
            stream.write(json.dumps(info,indent=2)+'\n')
        yield io.pin(initial)
    finally:
        restoration = dict(schema='owned-nuke-agent-config-restoration.v1',
            installed=io.pin(initial)if initial.exists()else None,config=ref,restored=not created)
        try:
            if created:
                no_client();io.require(io.pin(CONFIG)==ref, 'Changed map settings must be preserved')
                subprocess.run(['powershell.exe','-NoProfile','-Command',
                    "$ErrorActionPreference='Stop'; $p=$env:OWNED_AGENT_CONFIG; "
                    "$s=[IO.File]::Open($p,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::None); "
                    "$s.Dispose(); Remove-Item -LiteralPath $p -ErrorAction Stop"],
                    env={**os.environ,'OWNED_AGENT_CONFIG':str(CONFIG)},check=True,capture_output=True)
                io.require(not os.path.lexists(CONFIG), 'Owned temporary map settings remain')
                restoration['restored']=True
        except Exception as error:
            restoration['error']=str(error)
            raise
        finally:
            with (out/'restoration.json').open('x',encoding='utf8',newline='') as stream:
                stream.write(json.dumps(restoration,indent=2)+'\n')
