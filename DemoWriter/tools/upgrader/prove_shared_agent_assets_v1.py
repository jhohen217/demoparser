"""Compare current compiled agent graph/skeleton bindings without native access."""
import hashlib
import math
from pathlib import Path
import re
import subprocess
from .current_capture_2000938 import destination_dockcase_v1 as io
from .weapon_model_resources_v1 import vpk_entries,read_vpk_entry

PHOENIX='agents/models/tm_phoenix/tm_phoenix.vmdl'
BALKAN='agents/models/tm_balkan/tm_balkan_variantg.vmdl'
GRAPH='animation/graphs/worldmodel/worldmodel.vnmgraph'
SKELETON='animation/skeletons/characters/worldmodel.vnmskel'


def graph_bindings(text):
    matches=list(re.finditer(r'm_animGraph2Refs\s*=\s*\[(.*?)\]',text,re.S))
    io.require(len(matches)==1,'One graph binding array required')
    rows=re.findall(r'\{\s*m_sIdentifier\s*=\s*"([^"\\]*)"\s*m_hGraph\s*=\s*resource:"([^"\\]+)"\s*\}',matches[0].group(1))
    residue=re.sub(r'\{\s*m_sIdentifier\s*=\s*"[^"\\]*"\s*m_hGraph\s*=\s*resource:"[^"\\]+"\s*\}\s*,?','',matches[0].group(1))
    io.require(rows and not residue.strip()and len({n for n,_ in rows})==len(rows),'Complete unique graph bindings required')
    io.require(dict(rows).get('')==dict(rows).get('worldmodel')==GRAPH,'Shared default/world graph required')
    skeletons=re.findall(r'm_vecNmSkeletonRefs\s*=\s*\[(.*?)\]',text,re.S)
    io.require(len(skeletons)==1,'One skeleton reference array required')
    values=re.findall(r'resource:"([^"\\]+)"',skeletons[0]);io.require(SKELETON in values,'Shared primary skeleton required')
    return dict(graphs=rows,skeletons=values)


def prove():
    from .audit_cross_model_bind_pose_v1 import vectors
    from .audit_cross_model_current_skeleton_v1 import CLI,parse_names,parse_parents,compare

    vpk=io.GAME/'csgo/pak01_dir.vpk';index=io.pin(vpk)
    cli_refs=[io.pin(CLI)]+[io.pin(CLI.with_name(n))for n in
        ('Source2Viewer-CLI.dll','ValveResourceFormat.dll','ValveKeyValue.dll')]
    entries,start=vpk_entries(vpk.read_bytes());payloads=[]
    def extract(path):
        io.require(path in entries,'Installed compiled resource required')
        _,proof=read_vpk_entry(vpk,start,entries[path]);payloads.append(dict(resource=path,**proof))
        proc=subprocess.run([str(CLI),'-i',str(vpk),'-f',path,'-b','DATA'],
            capture_output=True,text=True,encoding='utf8',errors='replace',timeout=120)
        io.require(proc.returncode==0 and len(proc.stdout.encode('utf8'))<8*1024**2 and
            not any(x in proc.stdout+'\n'+proc.stderr for x in ('Exception:','Error:','Traceback (most recent call last)')),
            'Bounded current compiled-resource extraction required')
        return proc.stdout
    primary=extract(SKELETON+'_c');primary_names=parse_names(primary,'m_boneIDs',1)
    primary_parents=parse_parents(primary,'m_parentIndices',len(primary_names),1)
    # The shared graph payload is checked too, rather than relying on its name.
    _,proof=read_vpk_entry(vpk,start,entries[GRAPH+'_c']);payloads.append(dict(resource=GRAPH+'_c',**proof))
    models=[];bones=[];poses=[]
    for model in (PHOENIX,BALKAN):
        text=extract(model+'_c');names=parse_names(text,'m_boneName',2)
        parents=parse_parents(text,'m_nParent',len(names),2);bindings=graph_bindings(text)
        p=vectors(text,'m_bonePosParent',len(names),3);q=vectors(text,'m_boneRotParent',len(names),4)
        poses.append({name:(p[j],q[j])for j,name in enumerate(names)});bones.append((names,parents))
        models.append(dict(model=model,physical_bones=len(names),bindings=bindings,
            primary_names_mapped=[n for n in primary_names if n in names],
            primary_names_without_physical_name=[n for n in primary_names if n not in names],
            primary_hierarchy=compare(names,parents,primary_names,primary_parents),
            extraction_sha256=hashlib.sha256(text.encode('utf8')).hexdigest().upper()))
    hierarchy=compare(*bones[0],*bones[1])
    io.require(not hierarchy['only_first']and not hierarchy['only_second']and not hierarchy['common_parent_differences'],
        'Physical names and named parents must match')
    io.require(models[0]['bindings']==models[1]['bindings'],'Complete graph/skeleton bindings differ')
    io.require(models[0]['primary_names_mapped']==models[1]['primary_names_mapped']and
        models[0]['primary_names_without_physical_name']==models[1]['primary_names_without_physical_name'],
        'Every shared skeleton name must have identical mapped/unmapped coverage')
    changes=[]
    for name in bones[0][0]:
        a,b=poses[0][name],poses[1][name];na=math.sqrt(sum(x*x for x in a[1]));nb=math.sqrt(sum(x*x for x in b[1]))
        io.require(na>0 and nb>0,'Nonzero bind rotations required')
        distance=math.dist(a[0],b[0]);angle=math.degrees(2*math.acos(min(1,abs(sum(x*y for x,y in zip(a[1],b[1]))/(na*nb)))))
        if a!=b:changes.append(dict(name=name,primary=name in primary_names,translation=distance,angle_degrees=angle))
    io.require(all(io.pin(r['path'])==r for r in [index,*cli_refs]),'Asset interpretation inputs changed')
    return dict(schema='shared-agent-animation-assets.v1',producer=io.pin(__file__),index=index,extractor=cli_refs,
        payloads=payloads,models=models,primary_skeleton_bones=len(primary_names),physical_hierarchy=hierarchy,
        bind_differences=changes,same_graph_and_skeleton_bindings=True,same_primary_name_coverage=True,
        complete_primary_name_mapping=not models[0]['primary_names_without_physical_name'],
        identical_physical_order=hierarchy['identical_order'],native_recipe_compatibility_qualified=False,
        renderer_qualified=False,conversion_qualified=False,
        limitations='Shared compiled graph/skeleton bindings and complete named hierarchy support a model-only derived control. Physical order and bind transforms differ; neither is treated as identical. Native graph/resource binding and playback must still be checked. This does not prove original source-pose accuracy or renderer submission.')
