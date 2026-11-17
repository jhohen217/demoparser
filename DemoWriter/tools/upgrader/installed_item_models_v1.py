"""Resolve item definitions through the installed item schema and compiled VPK."""
from .current_capture_2000938 import destination_dockcase_v1 as io
from .weapon_model_resources_v1 import read_vpk_entry,vpk_entries,verify_payloads
from tools.weapon_zoo.qualify_item_weapon_rigs_14188_v2 import kv,one,selected_item


def weapon_controls(names,*,knife_variant=None):
    """Resolve console weapon selection from the installed, inherited item data."""
    io.require(0<len(names)<=16 and len(set(names))==len(names),'Bounded unique control weapons required')
    vpk=io.GAME/'csgo/pak01_dir.vpk';ref=io.pin(vpk)
    entries,start=vpk_entries(vpk.read_bytes());path='scripts/items/items_game.txt'
    raw,proof=read_vpk_entry(vpk,start,entries[path]);game=one(kv(raw.decode('utf-8-sig')),'items_game')
    definitions=[entry for section,entries in game if section=='items' for entry in entries];result=[]
    for name in names:
        matches=[int(index) for index,row in definitions if dict(row).get('name')=='weapon_'+name]
        io.require(len(matches)==1,'Unique installed control weapon required: '+name)
        item=matches[0];definition,model=selected_item(game,item);gear=definition.get('item_gear_slot')
        slots={'primary':1,'secondary':2,'melee':3,'grenade':4,'item':5,'boost':12}
        io.require(gear in slots and (gear!='melee' or definition.get('item_gear_slot_position','0')=='0'),
                   'Control slot variant requires explicit qualification: '+name)
        io.require(gear!='item' or definition.get('flexible_loadout_slot')=='c4','Unsupported item control slot')
        io.require(model+'_c' in entries,'Installed control weapon model missing')
        result.append(dict(weapon=name,item_def_index=item,model=model,gear_slot=gear,
                           select_command='slot'+str(slots[gear])))
    if knife_variant is not None:
        io.require(type(knife_variant) is int and 0<knife_variant<65536 and names in (['knife'],['knife_t']),
            'One default carrier and one explicit economy knife required')
        definition,model=selected_item(game,knife_variant)
        io.require(definition.get('item_gear_slot')=='melee' and model+'_c'in entries
            and definition['name'] not in ('weapon_knife','weapon_knife_t'),'Available economy knife model required')
        result[0].update(model=model,requested_variant=dict(item_def_index=knife_variant,name=definition['name'],
            acquisition='subclass_create; default item carrier is preserved'))
    io.require(io.pin(vpk)==ref,'Installed control item directory changed')
    return dict(vpk=ref,item_schema=dict(path=path,**proof),weapons=result)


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
