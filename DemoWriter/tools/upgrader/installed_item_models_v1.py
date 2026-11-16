"""Resolve item definitions through the installed item schema and compiled VPK."""
from .current_capture_2000938 import destination_dockcase_v1 as io
from .weapon_model_resources_v1 import read_vpk_entry,vpk_entries,verify_payloads
from tools.weapon_zoo.qualify_item_weapon_rigs_14188_v2 import kv,one,selected_item


def item_models(items):
    io.require(items and len(items)<=64 and len(items)==len(set(items)) and
               all(type(i) is int and 0<i<65536 for i in items),'One to64 unique item definitions required')
    vpk=io.GAME/'csgo/pak01_dir.vpk';ref=io.pin(vpk)
    entries,start=vpk_entries(vpk.read_bytes());path='scripts/items/items_game.txt'
    io.require(path in entries,'Installed item schema is missing')
    raw,proof=read_vpk_entry(vpk,start,entries[path])
    game=one(kv(raw.decode('utf-8-sig')),'items_game')
    result=[]
    for item in sorted(items):
        definition,model=selected_item(game,item)
        io.require(model.startswith('weapons/') and model.endswith('.vmdl') and model+'_c' in entries,
                   'Current item does not select an available weapon model')
        result.append(dict(item_def_index=item,name=definition['name'],model=model))
    payloads=verify_payloads({r['model']+'_c' for r in result})
    io.require(io.pin(vpk)==ref,'Installed item directory changed')
    return dict(vpk=ref,item_schema=dict(path=path,**proof),items=result,compiled_models=payloads)
