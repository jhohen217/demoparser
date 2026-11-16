"""Load required animation metadata directly from the installed CS2 VPK.

One Dockcase cache is bound to its VPK directory, exporter and VRF libraries.
Clips retain timing/events only; compressed bone data is not duplicated in JSON.
No runtime trees, game assets or historical pinned references are modified.
"""
import json
import hashlib
from pathlib import Path
import re
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .dockcase_output_path_v1 import fresh_directory
from .viewmodel_sync_catalog_v1 import weapon_branches
from .weapon_model_resources_v1 import vpk_entries,read_vpk_entry


def compiled_name(resource):
    if (not isinstance(resource,str) or not re.fullmatch(r'animation/[a-z0-9_+./-]+\.vnm(?:graph|clip)(?:_c)?',resource)
            or '..' in resource.split('/') or '//' in resource):
        raise ValueError('One exact installed animation resource path required')
    return resource if resource.endswith('_c') else resource+'_c'


class ResourceBank:
    def __init__(self,directory,*,exporter,vrf_library):
        self.directory=Path(directory)
        if self.directory.exists():io.ordinary_path(self.directory,(io.SCRATCH,))
        else:fresh_directory(self.directory).mkdir()
        self.exporter=Path(exporter);self.library=Path(vrf_library)
        self.vpk=io.GAME/'csgo/pak01_dir.vpk';self.vpk_ref=io.pin(self.vpk)
        self.exporter_ref=io.pin(self.exporter)
        self.libraries=[io.opened(self.library/name,roots=(self.library,))[0]
                        for name in ('ValveResourceFormat.dll','ValveKeyValue.dll')]
        self.environment=dict(vpk=self.vpk_ref,exporter=self.exporter_ref,libraries=self.libraries)
        self.manifest_path=self.directory/'bank.json'
        if self.manifest_path.exists():
            _,self.manifest=io.document(self.manifest_path)
            io.require(self.manifest['schema']=='current-animation-resource-bank.v1'
                       and self.manifest['environment']==self.environment,
                       'Resource bank belongs to different installed assets/exporter/libraries')
        else:
            self.manifest=dict(schema='current-animation-resource-bank.v1',environment=self.environment,
                               producer=io.pin(__file__),assets={})
            self._save()
        self.entries,self.data_start=vpk_entries(self.vpk.read_bytes())
        self.loaded={}

    def _save(self):
        self.manifest_path.write_text(json.dumps(self.manifest,indent=2)+'\n')

    def get(self,resource):
        name=compiled_name(resource)
        if name in self.loaded:return self.loaded[name]
        io.require(name in self.entries,'Installed animation resource is absent: '+name)
        io.require(io.pin(self.vpk)==self.vpk_ref,'Installed VPK directory changed')
        raw,source=read_vpk_entry(self.vpk,self.data_start,self.entries[name])
        saved=self.manifest['assets'].get(name)
        if saved:
            io.require(source==saved['source'] and io.pin(saved['compiled']['path'])==saved['compiled'],
                       'Cached animation payload differs from the installed resource')
            ref,document=io.document(saved['metadata']['path'])
            io.require(ref==saved['metadata'],'Cached animation metadata changed')
        else:
            path=self.directory/name
            path.parent.mkdir(parents=True,exist_ok=True)
            io.ordinary_path(path.parent,(self.directory,))
            if path.exists():
                io.ordinary_path(path,(self.directory,))
                io.require(path.read_bytes()==raw,'Partial cache payload differs from current VPK')
            else:path.write_bytes(raw)
            done=subprocess.run(['dotnet',str(self.exporter),str(self.library),str(path)],
                                capture_output=True,check=True,timeout=60)
            io.require(len(done.stdout)<=16*1024**2,'Bounded animation metadata export required')
            document=json.loads(done.stdout,object_pairs_hook=io.unique_pairs)
            if name.endswith('.vnmclip_c'):
                keys=('m_skeleton','m_nNumFrames','m_flDuration','m_syncTrack','m_events','m_bIsAdditive')
                document={key:document[key] for key in keys}
            encoded=(json.dumps(document,indent=2)+'\n').encode()
            io.require(len(encoded)<=2*1024**2,'Bounded selected animation metadata required')
            metadata=path.with_name(path.name+'.json')
            if metadata.exists():io.ordinary_path(metadata,(self.directory,))
            metadata.write_bytes(encoded)
            saved=dict(source=source,compiled=io.pin(path),metadata=io.pin(metadata),
                       clip_pose_json_omitted=name.endswith('.vnmclip_c'))
            self.manifest['assets'][name]=saved;self._save()
        self.loaded[name]=document
        return document

    def weapon(self,name):
        root=self.get('animation/graphs/viewmodel/viewmodel.vnmgraph')
        branch=weapon_branches(root)['weapons'].get(name)
        io.require(branch is not None,'Weapon has an unresolved installed graph selection: '+name)
        graph=self.get(branch['graph_resource']);bank=self
        class Clips(dict):
            def __missing__(self,resource):
                io.require(resource in graph['m_resources'],'Clip is not selected by the installed weapon graph')
                value=bank.get(resource);self[resource]=value;return value
        return root,graph,Clips()

    def check_unchanged(self):
        io.require(io.pin(self.vpk)==self.vpk_ref and io.pin(self.exporter)==self.exporter_ref,
                   'Animation resource environment changed')
        for ref in self.libraries:
            io.require(io.opened(ref['path'],roots=(self.library,))[0]==ref,'VRF library changed')

    def receipt(self):
        self.check_unchanged()
        # The live index grows as new weapons request assets. Reports pin an
        # immutable snapshot, so later cache additions cannot invalidate them.
        raw=(json.dumps(self.manifest,indent=2)+'\n').encode()
        snapshots=self.directory/'receipts';snapshots.mkdir(exist_ok=True)
        io.ordinary_path(snapshots,(self.directory,))
        snapshot=snapshots/(hashlib.sha256(raw).hexdigest()+'.json')
        if snapshot.exists():
            io.ordinary_path(snapshot,(self.directory,))
            io.require(snapshot.read_bytes()==raw,'Resource receipt content changed')
        else:snapshot.write_bytes(raw)
        return dict(manifest=io.pin(snapshot),environment=self.environment,loader=io.pin(__file__),
                    selected_resource_count=len(self.manifest['assets']),game_assets_modified=False)
