"""Temporarily test a Nuke T model through ordinary server map settings.

Only installs when no server override exists. Closing the owned client must
precede removal; an unexpected replacement is preserved and reported.
The loose base file changes one model list; native selection must be checked.
"""
from contextlib import contextmanager
import json
import hashlib
import os
from pathlib import Path
import subprocess

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..dockcase_output_path_v1 import fresh_directory


CONFIG = io.GAME/'csgo/gamemodes.txt'
def stock_replacement():
    from ..weapon_model_resources_v1 import vpk_entries,read_vpk_entry
    path=io.GAME/'csgo/pak01_dir.vpk';ref=io.pin(path)
    io.require(ref['sha256']=='C0E1624A60DD628EBEDF45ADE8D0BB03A5A4211D795FE744310DA5F725A01638','Reviewed stock configuration index required')
    entries,start=vpk_entries(path.read_bytes());raw,proof=read_vpk_entry(path,start,entries['gamemodes.txt'])
    io.require(proof['sha256']=='969BE3CDA14F64FCCFFF3D56FA005E94CAE5968213662A79894CB43FA0CD547F','Reviewed complete stock configuration required')
    content=replace_nuke_models(raw)
    io.require(io.pin(path)==ref,'Stock configuration changed')
    return content,dict(index=ref,payload=proof)


def replace_nuke_models(raw):
    """Change exactly Nuke's T model list; preserve all other bytes and values."""
    import copy
    import re
    from tools.weapon_zoo.qualify_item_weapon_rigs_14188_v2 import kv,one
    matches=list(re.finditer(rb'("de_nuke"\s*\{[^{}]*?)("t_models"\s*\{[^{}]*\})',raw))
    io.require(len(matches)==1,'One unambiguous Nuke model block required')
    original=kv(raw.decode('utf-8-sig'));expected=copy.deepcopy(original)
    nuke=one(one(one(expected,'GameModes.txt'),'maps'),'de_nuke')
    current=one(nuke,'t_models')
    io.require(current==[(name,'')for name in ('tm_phoenix','tm_phoenix_variantA','tm_phoenix_variantB','tm_phoenix_variantC','tm_phoenix_variantD')],'Expected stock Nuke T list required')
    for index,(key,value)in enumerate(nuke):
        if key=='t_models':nuke[index]=(key,[('tm_balkan_variantg','')])
    match=matches[0];lo,hi=match.span(2)
    content=raw[:lo]+b'"t_models"\n\t\t\t{\n\t\t\t\t"tm_balkan_variantg" ""\n\t\t\t}'+raw[hi:]
    io.require(kv(content.decode('utf-8-sig'))==expected,'Only Nuke T model list may change')
    return content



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
    content,source=stock_replacement()
    ref = dict(path=str(CONFIG),bytes=len(content),sha256=hashlib.sha256(content).hexdigest().upper())
    initial = out/'installed.json'
    created = False
    try:
        with CONFIG.open('xb') as stream:
            created = True
            stream.write(content)
        io.require(io.pin(CONFIG)==ref,'Owned map configuration write differs')
        info = dict(schema='owned-nuke-base-agent-config.2000946.v1',producer=io.pin(__file__),
            config=ref,source=source,original_absent=True,model='tm_balkan_variantg',map='de_nuke')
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
