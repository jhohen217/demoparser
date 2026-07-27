import struct
path = r'C:\demoparser\src\demoparser_rust\release\ACE_1-00a32bce-552b-40d9-8a56-8b69f3218381_1.s2r'
data = open(path,'rb').read()
FMT = '<4sHBBIiIIIIIHII18s'
f = struct.unpack_from(FMT, data, 0)
labels = ['magic','version','player_count','pad','tick_count','min_tick',
          'players_offset','meta_offset','frames_offset','kills_offset',
          'util_offset','frame_stride','traj_offset','wf_offset','reserved']
for l,v in zip(labels, f):
    print(f'{l:20s} = {v if l not in ("magic","reserved") else repr(v)}')
print(f'file_size            = {len(data)}')
print()
for name, idx in [('kills_offset',9),('util_offset',10),('traj_offset',12),('wf_offset',13),('meta_offset',7),('frames_offset',8)]:
    off = f[idx]
    if 0 < off < len(data):
        chunk = data[off:off+16]
        print(f'bytes at {name}={off}: {list(chunk)}')
    else:
        print(f'bytes at {name}={off}: OUT OF RANGE or ZERO')
