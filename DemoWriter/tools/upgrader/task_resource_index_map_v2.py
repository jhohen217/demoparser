"""Exact installed-body resource indices, keyed by name and resource identity.

No basename/family fallback and no clip extraction. A mapping is not a pose or
format conversion: the caller must validate the graph/context and rebuild the
whole supported task stream with its target index width.
"""
from pathlib import Path
import re

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_graph_resource_bank_v1 import compiled_name

DEFAULT_PROFILE=Path(__file__).parent/'profiles/task_resource_indices_2000947.json'


class ResourceIndexMap:
    def __init__(self,document):
        io.require(document['schema']in('task-resource-index-map.2000943.v1','task-resource-index-map.2000945.v1',
                                       'task-resource-index-map.2000946.v1','task-resource-index-map.2000947.v1'),
                   'Current resource index map required')
        self.document=document;self.reference=None;self.contexts={}
        io.require(set(document['contexts'])=={'2','65539'},'Exactly native-observed resource contexts required')
        for key,c in document['contexts'].items():
            version=int(key);count=c['resource_count'];mask_count=c['mask_count']
            io.require(type(count)is int and 0<count<=4096 and c['resource_index_bits']==count.bit_length()
                and type(mask_count)is int and 0<mask_count<=4096 and c['mask_index_bits']==mask_count.bit_length(),
                'Complete bounded index/mask context required')
            self.contexts[version]=dict(c)
        self.by_name={};self.by_index={v:{}for v in self.contexts};ids=set()
        rows=document['resources'];io.require(type(rows)is list and 0<len(rows)<=8192,'Bounded resource catalog required')
        for row in rows:
            name=row['name'];identity=row['resource_id_hex'];indices=row['indices']
            io.require(type(name)is str and compiled_name(name)==name and name not in self.by_name,
                       'Unique canonical compiled animation name required')
            io.require(type(identity)is str and re.fullmatch('[0-9A-F]{16}',identity)and int(identity,16)!=0 and identity not in ids,
                       'Unique exact nonzero resource identity required')
            io.require(type(indices)is dict and indices and set(indices)<={'2','65539'},'Observed version/index bindings required')
            ids.add(identity);self.by_name[name]=row
            for key,index in indices.items():
                version=int(key)
                io.require(type(index)is int and 0<=index<self.contexts[version]['resource_count']and index not in self.by_index[version],
                           'Unique in-range resource index required')
                self.by_index[version][index]=row
        for version,c in self.contexts.items():
            io.require(set(self.by_index[version])==set(range(c['resource_count'])),'Every resource table slot must be accounted for')
        io.require(re.fullmatch('[0-9A-F]{16}',document['graph_resource_id_hex'])is not None,
                   'Exact primary graph identity required')

    @classmethod
    def current(cls,path=DEFAULT_PROFILE):
        ref,document=io.document(path)
        io.require(set(document['environment'])=={'client','resource_system','vpk'},
                   'Complete installed resource-map environment required')
        for value in document['environment'].values():
            io.require(io.pin(value['path'])==value,'Installed resource-map environment changed')
        result=cls(document);result.reference=ref
        return result

    def context(self,version):
        io.require(type(version)is int and version in self.contexts,'Unobserved resource context version')
        return dict(self.contexts[version])

    def require_context(self,context):
        version=context['recipe_version'];expected=self.context(version)
        io.require(all(context.get(k)==v for k,v in expected.items())and
                   context.get('graph_resource_id_hex')==self.document['graph_resource_id_hex'],
                   'Graph/resource context differs from this index map')

    def resource_name(self,index,version):
        self.context(version)
        io.require(type(index)is int and index in self.by_index[version],'Resource index outside observed context')
        return self.by_index[version][index]['name']

    def clip_index(self,name,version):
        self.context(version);name=compiled_name(name)
        io.require(name.endswith('.vnmclip_c'),'A sample must reference a clip, not a graph')
        row=self.by_name.get(name)
        io.require(row is not None and str(version)in row['indices'],'Clip unavailable in target resource context: '+name)
        return row['indices'][str(version)]

    def translate_sample(self,index,source_version,target_version):
        return self.clip_index(self.resource_name(index,source_version),target_version)
