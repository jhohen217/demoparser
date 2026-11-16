"""Check that converted demo sendtables retain both ambient-probe bindings.

This is a structural gate, not evidence of shader sampling or visual lighting.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))
if sys.version_info[:2] == (3, 12):
    dockcase_deps = TOOLS.parent.parent / '.scratch/demo-upgrader/python-deps-py312-v1'
    if dockcase_deps.is_dir():
        sys.path.insert(0, str(dockcase_deps))
try:
    import cramjam  # noqa: F401 -- required by the sendtable reader
except ModuleNotFoundError:
    migrated_deps = Path('C:/Users/Public/demo-upgrader/python-deps-20261030')
    if migrated_deps.is_dir():
        sys.path.insert(0, str(migrated_deps))
from augment_ag2_schema import sendtable
from schema_census_14055_14183 import schema

OLD = 'm_Entity_hLightProbeTexture'
NEW = OLD + '_AmbientCube'
VOLUMES = ('CEnvLightProbeVolume@0', 'CEnvCombinedLightProbeVolume@0')


def validate(data):
    table = schema(sendtable(data)[0])
    checked = []
    for name in VOLUMES:
        if name not in table:
            raise ValueError('Missing light-volume serializer: ' + name)
        fields = table[name]
        ambient = [i for i, field in enumerate(fields) if field['name'] == NEW]
        legacy = [i for i, field in enumerate(fields) if field['name'] == OLD]
        if len(ambient) != 1 or legacy:
            raise ValueError(f'{name}: expected one ambient-cube field and no legacy field; '
                             f'found ambient={ambient}, legacy={legacy}')
        checked.append(dict(serializer=name, field=NEW, index=ambient[0]))
    return checked


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('demo',type=Path)
    parser.add_argument('--sha256',help='Expected SHA-256 of the candidate demo')
    parser.add_argument('--out',type=Path,help='Create a JSON report at this fresh path')
    args=parser.parse_args(argv)
    data=args.demo.read_bytes()
    digest=hashlib.sha256(data).hexdigest().upper()
    if args.sha256 is not None and (len(args.sha256)!=64 or digest!=args.sha256.upper()):
        raise ValueError('Candidate demo hash does not match the expected SHA-256')
    fields=validate(data)
    report=dict(schema='light-probe-binding-check.v1',demo=str(args.demo),
                          bytes=len(data),sha256=digest,
                          serializers=fields,structural_binding_verified=True,
                          renderer_lighting_qualified=False,conversion_qualified=False)
    if args.out is not None:
        with args.out.open('x',encoding='utf8') as stream:
            json.dump(report,stream,indent=2)
            stream.write('\n')
    print(json.dumps(report))
    return 0


if __name__=='__main__':
    raise SystemExit(main())
