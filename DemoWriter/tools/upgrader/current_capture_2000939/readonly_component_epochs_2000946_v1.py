"""Observe schema-bound component time candidates beside stable pose/recipe data.

Four-byte raw samples and alternative numeric views are retained explicitly.
A schema name or correlation does not qualify a cached-bone timestamp.
"""
import math
import struct
from .readonly_recipe_epoch_2000946_v1 import RecipeEpochReader,CLOCK_KEYS
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import read,pointer,number

FIELDS=(('C_BaseEntity','m_nSimulationTick'),('C_BaseEntity','m_flAnimTime'),
        ('C_BaseEntity','m_flSimulationTime'),('CBaseAnimGraphController','m_nPrevAnimUpdateTick'))


def numeric_views(raw):
    io.require(type(raw)is bytes and len(raw)==4,'Exact four-byte component candidate required')
    value=struct.unpack('<f',raw)[0]
    return dict(raw_hex=raw.hex(),i32_candidate=struct.unpack('<i',raw)[0],
        u32_candidate=struct.unpack('<I',raw)[0],f32_candidate=value if math.isfinite(value)else None,
        f32_finite=math.isfinite(value),native_type_interpretation_qualified=False)


def annotated(actor,before,after,final_clock):
    io.require(before==after and all(final_clock[k]==actor['raw_clock'][k]for k in CLOCK_KEYS),
               'Component time/pose bracket changed across paired reads')
    io.require('_component_epoch_candidates'not in actor['graph_fields'],'Component annotation collision')
    return dict(actor,graph_fields=dict(actor['graph_fields'],_component_epoch_candidates=dict(
        schema='paired-component-epoch-candidates.2000946.v1',native_graph_member=False,fields=before,
        full_outer_bracket_equal=True,bone_evaluation_timestamp_qualified=False)))


class ComponentEpochReader(RecipeEpochReader):
    def _component_fields(self,actor):
        if not hasattr(self,'_component_offsets'):
            declarations={};offsets={}
            for cls,name in FIELDS:
                offsets[cls,name]=self.field(cls,name)
                rows=[r for r in self.schemas[cls]['fields']if r['name']==name]
                io.require(len(rows)==1,'Unique component schema declaration required')
                row=rows[0];type_word=struct.unpack_from('<Q',bytes.fromhex(row['raw_record']),8)[0]
                loaded_type_word=number(self,self.client+int(row['field_record_rva'],16)+8,'Q')
                declarations[cls,name]=dict(schema_class=cls,field=name,offset=offsets[cls,name],
                    field_record_rva=row['field_record_rva'],type_word_hex=hex(type_word),
                    loaded_type_word_hex=hex(loaded_type_word),static_type_word_matches_loaded=loaded_type_word==type_word,
                    read_width_bytes=4,read_width_semantics_qualified=False)
            self._component_offsets=offsets;self._component_declarations=declarations
        fields={}
        for role in ('pawn','weapon'):
            entity=actor[role+'_entity'];values={}
            for cls,name in FIELDS:
                if role=='weapon'and cls=='CBaseAnimGraphController':continue
                base=entity if cls=='C_BaseEntity'else pointer(self,entity+0x30)+0x510
                raw=read(self,base+self._component_offsets[cls,name],4)
                values[name]=dict(declaration=self._component_declarations[cls,name],**numeric_views(raw))
            fields[role]=values
        return fields

    def _recipe_bracket(self,first):
        before=self._component_fields(first)
        result=super()._recipe_bracket(first)
        after=self._component_fields(result)
        current=self.bound_actor(first['index'],first['source_wire_handle'])
        io.require(all(current[k]==first[k]for k in('pawn_full_handle','pawn_entity','weapon_entity',
            'active_weapon_full_handle','active_weapon_wire_handle')),'Component observation actor generation changed')
        return annotated(result,before,after,self.clock())
