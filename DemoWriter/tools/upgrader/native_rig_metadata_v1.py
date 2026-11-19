"""Match static bone names/parents to the hash observed in each native row."""
import hashlib

from .current_capture_2000938 import destination_dockcase_v1 as io


def check(model):
    names, parents = model['names'], model['parents']
    io.require(1 <= len(names) == len(parents) <= 256 and len(set(names)) == len(names) and
               all(type(n) is str and n and '\t' not in n and '\n' not in n for n in names) and
               all(type(p) is int and -1 <= p < len(names) for p in parents), 'Whole bounded native rig metadata required')
    raw = ''.join(f'{i}\t{name}\t{parents[i]}\n' for i,name in enumerate(names))
    io.require(hashlib.sha256(raw.encode()).hexdigest().upper() == model['bone_order_sha256'],
               'Native bone names/parent checksum differs')
    return model


def load(path):
    ref, data = io.document(path)
    io.require(data['schema'] == 'observed-native-rig-metadata.v1', 'Explicit native rig metadata required')
    models = {}
    for model in data['models']:
        check(model)
        io.require(model['bone_order_sha256'] not in models, 'Unique native bone order required')
        models[model['bone_order_sha256']] = model
    io.require(models, 'Nonempty native rig metadata required')
    return ref, models
