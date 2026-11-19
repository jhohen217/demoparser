"""Add explicit physical frame provenance to an isolated resident-field reader."""
import argparse
import json
from pathlib import Path
from .current_capture_2000938 import destination_dockcase_v1 as io
from .dockcase_output_path_v1 import fresh_directory
from .prepare_qangle_writer_build_v1 import replace_once,sha

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False);p.add_argument('--out',type=Path,required=True);a=p.parse_args(argv);fresh_directory(a.out)
    base=io.SCRATCH/'qangle-writer-build-20261119-v1';ref,receipt=io.document(base/'source-receipt.json');a.out.mkdir();source=a.out/'source';source.mkdir();inputs={}
    effective={};shadowed=[]
    for relative,entry in receipt['outputs'].items():
        normalized=relative.replace('\\','/')
        if normalized in effective:
            io.require(normalized=='src/boundary.rs'and relative=='src/boundary.rs'
                and effective[normalized]==receipt['inputs']['DemoWriter\\src\\boundary.rs'],
                'Only the explicitly patched old boundary declaration may be superseded')
            shadowed.append(dict(path=normalized,original_declaration=effective[normalized],patched_declaration=entry))
        effective[normalized]=entry
    for relative,entry in effective.items():
        old=base/'source'/relative;data=old.read_bytes();io.require(dict(bytes=len(data),sha256=sha(data))==entry,'Exact retained isolated library input required')
        path=source/relative;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data);inputs[relative]=entry
    path=source/'src/boundary.rs';text=path.read_text()
    text=replace_once(text,'pub struct AuditedEntityField {','pub struct AuditedEntityField {\n    pub source_frame_ordinal: Option<usize>,\n    pub source_frame_command: Option<u32>,')
    text=replace_once(text,"pub struct EntityEditor<'a> {","pub struct EntityEditor<'a> {\n    audit_source_frame: Option<(usize, u32)>,")
    marker="impl<'a> EntityEditor<'a> {";text=replace_once(text,marker,marker+'\n    pub fn note_audit_source_frame(&mut self, ordinal: usize, command: u32) {\n        self.audit_source_frame = Some((ordinal, command));\n    }')
    text=replace_once(text,'        let scheduled_by_tick_entity = index_scheduled_writes(&edit.scheduled_writes);\n        Self {','        let scheduled_by_tick_entity = index_scheduled_writes(&edit.scheduled_writes);\n        Self {\n            audit_source_frame: None,')
    text=replace_once(text,'self.stats.audited_entity_fields.push(AuditedEntityField {','self.stats.audited_entity_fields.push(AuditedEntityField {\n                    source_frame_ordinal: self.audit_source_frame.map(|v| v.0),\n                    source_frame_command: self.audit_source_frame.map(|v| v.1),')
    path.write_text(text,encoding='utf8',newline='\n')
    path=source/'src/lib.rs';text=path.read_text();start='fn rewrite_restore_entity_fields_impl(';end='\n#[derive(Debug, Clone)]\npub struct VerifiedClipInspection {'
    io.require(text.count(start)==text.count(end)==1,'Unique complete read-only audit implementation required')
    head,rest=text.split(start);body,tail=rest.split(end)
    marker='    for frame in &idx.frames {\n        offsets.insert(frame.frame_offset as u32, out.len() as u32);'
    body=replace_once(body,marker,'    for frame in &idx.frames {\n        editor.note_audit_source_frame(frame.index, frame.cmd);\n        offsets.insert(frame.frame_offset as u32, out.len() as u32);')
    path.write_text(head+start+body+end+tail,encoding='utf8',newline='\n')
    original=source/'src/bin/audit-entity-fields.rs';bin_source=original.read_bytes();(source/'src/bin/audit-source-packet-fields-v1.rs').write_bytes(bin_source)
    outputs={str(p.relative_to(source)):dict(bytes=len(p.read_bytes()),sha256=sha(p.read_bytes()))for p in source.rglob('*')if p.is_file()}
    doc=dict(schema='packet-field-reader-isolated-source.v1',producer=io.pin(__file__),base_source_receipt=ref,inputs=inputs,outputs=outputs,source=str(source),root_library_unchanged=True,
        explicit_old_receipt_path_aliases=shadowed,
        purpose='Read-only frame ordinal/command tags; existing exact generation, schema and unchanged-demo checks retained')
    with (a.out/'source-receipt.json').open('x',encoding='utf8')as f:json.dump(doc,f,indent=2)
    print(json.dumps(dict(source=str(source),outputs=len(outputs))))

if __name__=='__main__':main()
