"""Compare historical-name Nuke window resources with installed counterparts.

The provider is July 2025, not the original 14055 build. Content agreement is
evidence for a registration-only test candidate, never original-map fidelity.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import zlib

from .current_capture_2000938 import destination_dockcase_v1 as io
from . import numeric_evidence_destination_2000947_v1 as large
from .dockcase_output_path_v1 import fresh_directory
from .weapon_model_resources_v1 import vpk_entries


VRF_ROOT = Path('D:/S2DVR_av/vendor/ValveResourceFormat')
WINDOW = re.compile(r'maps/de_nuke/entities/(\d+)_window_additive_\1_2\.vmdl_c')
CURRENT_MESH_ADDITIONS = (
    'm_nAppliedIndexOffset = 0', 'm_nEmissivePrimitiveCount = -1',
    'm_nDepthVertexBufferIndex = 255', 'm_nMeshletPackedIVBIndex = 255',
    'm_rigidMeshParts = [  ]', 'm_rootBvhNodes = [  ]',
    'm_rtProxyDrawCalls = [  ]', 'm_bUseUV2ForCharting = false',
    'm_bEmbeddedMapMesh = false', 'm_bEnableEyeBulgeDeformation = false',
)


def digest(data):
    return hashlib.sha256(data).hexdigest().upper()


def glb_signature(data):
    """Read exact accessor element bytes, including interleaved buffers."""
    io.require(len(data) >= 20 and struct.unpack_from('<III', data) == (0x46546c67, 2, len(data)),
               'Complete GLB v2 required')
    at, chunks = 12, []
    while at < len(data):
        io.require(at+8 <= len(data), 'Truncated GLB chunk')
        size, kind = struct.unpack_from('<II', data, at)
        at += 8
        io.require(size % 4 == 0 and at+size <= len(data), 'Invalid GLB chunk extent')
        chunks.append((kind, data[at:at+size])); at += size
    io.require([k for k,_ in chunks] == [0x4e4f534a, 0x004e4942], 'One JSON and one embedded BIN required')
    doc = json.loads(chunks[0][1]); raw = chunks[1][1]
    io.require(len(doc['buffers']) == 1 and 'uri' not in doc['buffers'][0]
               and doc['buffers'][0]['byteLength'] <= len(raw)
               and not doc.get('extensionsUsed') and not doc.get('skins') and not doc.get('animations')
               and len(doc['meshes']) == len(doc['nodes']) == len(doc['scenes']) == 1,
               'Single static embedded mesh without extensions required')

    def accessor(index):
        item = doc['accessors'][index]
        io.require(not item.get('sparse') and not item.get('extensions') and item['count'] > 0,
                   'Dense nonempty accessor required')
        component = {5120:1, 5121:1, 5122:2, 5123:2, 5125:4, 5126:4}[item['componentType']]
        width = component * {'SCALAR':1, 'VEC2':2, 'VEC3':3, 'VEC4':4}[item['type']]
        view = doc['bufferViews'][item['bufferView']]
        stride = view.get('byteStride', width)
        io.require(view['buffer'] == 0 and stride >= width, 'Valid embedded accessor stride required')
        offset = view.get('byteOffset', 0)+item.get('byteOffset', 0)
        end = offset+(item['count']-1)*stride+width
        io.require(offset >= view.get('byteOffset', 0) and end <= view.get('byteOffset', 0)+view['byteLength']
                   and end <= doc['buffers'][0]['byteLength'], 'Accessor outside its buffer view')
        values = b''.join(raw[offset+i*stride:offset+i*stride+width] for i in range(item['count']))
        return dict(type=item['type'], componentType=item['componentType'], count=item['count'],
                    normalized=item.get('normalized', False), hex=values.hex())

    primitives = doc['meshes'][0]['primitives']
    io.require(len(primitives) == 1 and set(primitives[0]) <= {'attributes','indices','mode','material'},
               'One ordinary primitive required')
    primitive = primitives[0]
    io.require(set(primitive['attributes']) == {'POSITION','NORMAL','TANGENT','TEXCOORD_0','COLOR_0'}
               and primitive.get('mode', 4) == 4, 'Complete expected triangle attributes required')
    attributes = {name:accessor(index) for name,index in primitive['attributes'].items()}
    attributes['INDICES'] = accessor(primitive['indices'])
    io.require(attributes['POSITION']['count'] == 4 and attributes['INDICES']['count'] == 6,
               'Four-vertex, six-index additive window required')
    return dict(nodes=[{k:v for k,v in node.items() if k != 'name'} for node in doc['nodes']],
        scene=doc.get('scene', 0), scenes=[{k:v for k,v in scene.items() if k != 'name'} for scene in doc['scenes']],
        attributes=attributes, primitive={k:v for k,v in primitive.items() if k not in ('attributes','indices')},
        materials=[{k:v for k,v in material.items() if k != 'name'} for material in doc.get('materials',[])])


def strip_once(text, expression):
    result, count = re.subn(expression, '', text)
    io.require(count == 1, 'Expected exactly one declared model-format difference: '+expression)
    return result


def block_profile(row, role, logical_path):
    blocks = {block['type']:block['text'] for block in row['blocks']}
    io.require(len(blocks) == len(row['blocks']) and set(blocks) == {'CTRL','RERL','DATA','MDAT'},
               'Complete static model/mesh/reference blocks required, without physics')
    model = blocks['DATA']
    model = strip_once(model, r'(?m)^\tm_name = "'+re.escape(logical_path.removesuffix('_c'))+r'"\n')
    if role == 'historical':
        model, count = re.subn(r'm_refMeshes = \n\t\[\n\t\tresource:"",\n\t\]', 'm_refMeshes = [  ]', model)
        io.require(count == 1, 'One old embedded-mesh empty reference required')
    else:
        for line in ('m_animGraph2Refs = [  ]', 'm_vecNmSkeletonRefs = [  ]'):
            model = strip_once(model, r'(?m)^\t'+re.escape(line)+r'\n')
    mesh = blocks['MDAT']
    if role == 'current':
        for line in CURRENT_MESH_ADDITIONS:
            mesh = strip_once(mesh, r'(?m)^\t+'+re.escape(line)+r'\n')
        mesh = strip_once(mesh, r'(?m)^\t{5}m_meshletPackedIVB = \n\t{5}\{\n\t{6}m_hBuffer = 0\n\t{6}m_nBindOffsetBytes = 0\n\t{5}\}\n')
    io.require('m_boneName = [  ]' in model and 'm_refPhysicsData = [  ]' in model
               and 'm_refAnimGroups = [  ]' in model and 'm_bones = [  ]' in mesh,
               'No model skeleton, physics or animation references required')
    return dict(model=model, mesh=mesh, references=blocks['RERL'])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('inputs','out','cli','block-reader','block-library'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    inputs_ref, inputs = io.document(args.inputs)
    io.require(inputs['schema'] == 'nuke-window-compiled-resource-inputs.v1' and len(inputs['models']) == 16,
               'All eight historical-name and eight current windows required')
    tool_paths = [args.block_reader, args.block_library/'ValveResourceFormat.dll',
                  Path(__file__).parent/'resource_block_dump_vrf_v1/Program.cs',
                  Path(__file__).parent/'resource_block_dump_vrf_v1/ResourceBlockDump.csproj']
    tool_refs = [large.pin(path) for path in tool_paths]
    cli_refs = [io.opened(path, roots=(VRF_ROOT,))[0] for path in
                (args.cli, args.cli.with_suffix('.dll'), args.cli.parent/'ValveResourceFormat.dll')]
    archive_refs, by_archive = [], {}
    for declared in inputs['archives']:
        ref = large.pin(declared['vpk']['path'])
        io.require(ref == declared['vpk'], 'Declared archive changed')
        archive_refs.append(ref)
        data = Path(ref['path']).read_bytes()
        entries, start = vpk_entries(data)
        by_archive[declared['role']] = (ref, data, entries, start)
    for item in inputs['models']:
        io.require(item['role'] in ('historical','current') and WINDOW.fullmatch(item['path']), 'Exact window name required')
        ref, data, entries, start = by_archive[item['role']]
        entry = entries[item['path']]
        io.require(item['archive'] == ref and entry['archive'] == 0x7fff, 'Pinned inline archive entry required')
        raw = entry['preload']+data[start+entry['offset']:start+entry['offset']+entry['length']]
        io.require(0 < len(raw) <= 16*1024**2 and digest(raw) == item['extracted']['sha256']
                   and zlib.crc32(raw)&0xffffffff == entry['crc']
                   and io.pin(item['extracted']['path']) == item['extracted'], 'Extracted model differs from archive')
    args.out.mkdir()
    command = ['dotnet',str(args.block_reader),str(args.block_library),
               *[item['extracted']['path'] for item in inputs['models']]]
    process = subprocess.run(command, capture_output=True, text=True, timeout=90)
    io.require(process.returncode == 0 and not process.stderr, 'Complete VRF block decoding required')
    dump = args.out/'blocks.jsonl'
    with dump.open('x',encoding='utf8',newline='') as stream: stream.write(process.stdout)
    blocks = [json.loads(line) for line in process.stdout.splitlines()]
    io.require(len(blocks) == len(inputs['models']), 'Every model must have decoded blocks')
    rows, profiles, signatures, commands = [], [], [], []
    for item, block in zip(inputs['models'], blocks, strict=True):
        io.require({k:block[k] for k in ('path','bytes','sha256')} == item['extracted'], 'Block input identity differs')
        profile = block_profile(block,item['role'],item['path'])
        output = args.out/(Path(item['extracted']['path']).stem+'.glb')
        invocation = [str(args.cli),'-i',item['extracted']['path'],'-o',str(output),'-d','--gltf_export_format','glb']
        process = subprocess.run(invocation,capture_output=True,text=True,timeout=60)
        io.require(process.returncode == 0 and output.is_file(), 'Complete VRF geometry export required')
        signature = glb_signature(output.read_bytes())
        signatures.append(signature); profiles.append(profile)
        rows.append(dict(role=item['role'],path=item['path'],compiled=item['extracted'],gltf=io.pin(output),
                         geometry_sha256=digest(json.dumps(signature,sort_keys=True).encode()),
                         profile_sha256=digest(json.dumps(profile,sort_keys=True).encode())))
        commands.append(dict(command=invocation,exit_code=process.returncode,
                             stdout=process.stdout[-2000:],stderr=process.stderr[-2000:]))
    io.require(all(value == signatures[0] for value in signatures) and all(value == profiles[0] for value in profiles),
               'All decoded window geometry and complete shared model/mesh/material data must agree')
    historical = sorted(row['path'] for row in rows if row['role'] == 'historical')
    current = sorted(row['path'] for row in rows if row['role'] == 'current')
    io.require(len(set(historical)) == len(set(current)) == 8 and not set(historical)&set(current), 'Eight distinct names per role required')
    for ref in archive_refs+tool_refs: io.require(large.pin(ref['path']) == ref, 'Pinned producer/archive changed')
    for ref in cli_refs: io.require(io.opened(ref['path'],roots=(VRF_ROOT,))[0] == ref, 'CLI changed')
    io.require(io.pin(args.inputs) == inputs_ref, 'Input evidence changed')
    report = dict(schema='nuke-window-resource-content-comparison.v1',producer=io.pin(__file__),inputs=inputs_ref,
        archives=archive_refs,block_reader_inputs=tool_refs,cli_inputs=cli_refs,block_command=command,
        blocks=io.pin(dump),models=rows,geometry=signatures[0],common_profile=profiles[0],commands=commands,
        current_additional_mesh_fields=list(CURRENT_MESH_ADDITIONS)+['zero meshletPackedIVB binding'],
        all_decoded_geometry_attributes_indices_transforms_equal=True,all_shared_model_mesh_reference_data_equal=True,
        mapping=dict(zip(historical,current,strict=True)),
        mapping_rule='Sorted one-to-one aliases within a single verified identical-content group; entity transforms are untouched.',
        historical_provider='Existing July 2025 build 2000568/protocol14088; NOT original build14055 assets.',
        original_source14055_assets_qualified=False,current_added_field_semantics_qualified=False,
        native_resolution_qualified=False,renderer_qualified=False,conversion_qualified=False,promoted=False)
    path = args.out/'result.json'
    with path.open('x',encoding='utf8',newline='') as stream: json.dump(report,stream,indent=2,allow_nan=False);stream.write('\n')
    print(json.dumps(dict(report=io.pin(path),models=len(rows),content_group_count=1,
                         original_source14055_assets_qualified=False)))


if __name__ == '__main__': main()
