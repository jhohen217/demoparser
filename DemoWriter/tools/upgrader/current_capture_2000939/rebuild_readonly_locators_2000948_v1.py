"""Rebuild the pinned entity and runtime locator inputs for the 2000948 reader."""

from pathlib import Path

from ..current_capture_2000938 import destination_dockcase_v1 as io
from .readonly_pose_2000948_v1 import CLIENT_SHA, ENGINE_SHA, REPORT_SHA, RUNTIME_REPORT_SHA


def main():
    source_dir = Path(__file__).parent
    prepared = io.SCRATCH/'readonly-locator-port-2000948-v1'
    if not prepared.exists():
        prepared.mkdir()
    io.ordinary_path(prepared, (io.SCRATCH,))
    io.require(io.pin(io.GAME/'csgo/bin/win64/client.dll')['sha256'] == CLIENT_SHA
               and io.pin(io.GAME/'bin/win64/engine2.dll')['sha256'] == ENGINE_SHA,
               'Installed 2000948 binaries required')
    configurations = (
        ('pose', REPORT_SHA, [('1.41.9.9', '1.42.0.0')]),
        ('runtime', RUNTIME_REPORT_SHA, [
            ('9E0FD6AA19A8CB491C45AE5E9CE3D13716892A42C578E0C4911CF9C3FFAA67EE', CLIENT_SHA),
            ('604E3D5420023826991C7C0AC575229B39E505912F7AE0D5EA5B82900970F79E', ENGINE_SHA),
        ]),
    )
    for name, expected, replacements in configurations:
        prior = source_dir/f'locate_readonly_{name}_2000947_v1.py'
        generated = prepared/f'locate_readonly_{name}_2000948_v1.py'
        text = prior.read_text(encoding='utf8')
        for old, new in [('2000947', '2000948'), *replacements]:
            io.require(old in text, 'Pinned locator operand missing: '+old)
            text = text.replace(old, new)
        if not generated.exists():
            with generated.open('x', encoding='utf8', newline='\n') as stream:
                stream.write(text)
        io.ordinary_path(generated, (prepared,))
        io.require(generated.read_bytes() == text.encode('utf8'), 'Recorded locator source differs')
        output = io.SCRATCH/f'readonly-{name}-candidates-2000948-v1.json'
        if not output.exists():
            scope = dict(__file__=str(generated), __name__='__main__', __package__=__package__)
            exec(compile(text, str(generated), 'exec'), scope)
        verified = io.pin(output)
        io.require(verified['sha256'] == expected, 'Rebuilt locator report differs')
        print(verified)


if __name__ == '__main__':
    main()
