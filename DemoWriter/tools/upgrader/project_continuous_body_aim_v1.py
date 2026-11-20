"""Reproduce admitted source-derived Aim fields for the continuous r22 rebuild."""
import csv
import hashlib
from pathlib import Path
import struct
import subprocess

from .aim_weapon_context_2000947_v1 import AimWeaponContexts
from .animtask_context_codec_2000943_v1 import decode
from .body_aim_event_inputs_v1 import AimEventInputs
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .numeric_report_io_v1 import document
from .qualify_opening_body_history_v1 import metadata
from .source_body_aim_values_v1 import SourceBodyAimValues
from .source_body_history_admission_v2 import HistoryAdmission
from .task_resource_index_map_v2 import ResourceIndexMap


COMMON_FIELDS = ('member80.raw8', 'member84.raw8', 'member97.raw3', 'member98.raw5')


def pinned_document(ref):
    actual, data = document(Path(ref['path']))
    io.require(actual == ref, 'Exact input document required')
    return data


class Projection:
    def __init__(self, role_audit, action_trace, history_plan):
        self.audit_ref, self.audit = document(role_audit)
        self.demo = self.audit['demo']
        io.require(self.audit['all_living_recipes_byte_exact'] and pin_demo(self.demo['path']) == self.demo,
                   'Whole-file recipe audit and exact playback base required')
        rebuild = pinned_document(self.audit['rebuild'])
        original = pinned_document(self.audit['original'])
        source = original['source']
        io.require(pin_demo(source['path']) == source, 'Exact original r22 input required')
        self.clock = {item['label']: item['server_tick'] for item in original['clock']}
        self.last = max(self.clock)
        self.actors = {row['actor']['pawn']: row for row in self.audit['actors']}
        act_ref, actions = document(action_trace)
        plan_ref, plan = document(history_plan)
        io.require(actions['source'] == source and act_ref in self.audit['history_inputs']
                   and plan_ref in self.audit['history_inputs'], 'Exact independently audited source-phase inputs required')
        self.actions = {row['actor']['pawn_wire']: row['body_action_intents'] for row in actions['actors']}
        base, qual, clips, rules, dependencies = metadata(plan)
        self.contexts = AimWeaponContexts.current()
        self.mapping = ResourceIndexMap.current()
        self.context = dict(self.mapping.context(2), recipe_version=2)
        io.require(rebuild['context'] == self.context and rebuild['resource_map'] == self.mapping.reference,
                   'Exact installed low2 resource map required')
        self.events = AimEventInputs(clips, rules)
        self.interval = base['interval']
        self.settings = qual['settings']
        self.tools = Toolset()
        self.dependencies = [self.audit_ref, act_ref, plan_ref, source, self.audit['rebuild'],
                             self.audit['original'], self.mapping.reference] + dependencies

    def actor_rows(self, pawn, raw, *, observe=None):
        """Replay the admitted projection and optionally report every living input."""
        actor = self.actors[pawn]['actor']
        handle = actor['pawn_wire']
        action_ref = self.actions[handle]
        actions = pinned_document(action_ref)
        io.require(action_ref in self.audit['history_inputs'] and actions['actor'] == actor,
                   'Exact audited source action generation required')
        self.dependencies.append(action_ref)
        subprocess.run([str(self.tools.tool('demo-writer')), 'pose', self.demo['path'], '--entity', str(pawn),
                        '--from', '1', '--to', str(self.last), '--output', str(raw)],
                       check=True, capture_output=True, timeout=180)
        digest = hashlib.sha256()
        admitted = {}
        model = certificate = None
        last_label = last_header = None
        change = 0
        with raw.open(newline='') as stream:
            for row in csv.DictReader(stream):
                if row['life_state'] != '0':
                    model = certificate = None
                    last_label = last_header = None
                    continue
                label = int(row['tick'])
                topology = bytes.fromhex(row['topology_hex'])
                payload = bytes(int(row['b' + str(i)]) for i in range(int(row['payload_len'])))
                digest.update(struct.pack('<iI', label, len(payload)) + topology + payload)
                decoded = decode(topology, payload, self.context)
                fields = {field['name']: field['raw'] for field in decoded['payload']['fields']}
                header = fields['header']
                io.require(header == self.clock[label], 'Pose publication must be bound to the source server tick')
                if last_label is not None and (label != last_label + 1 or header < last_header):
                    model = certificate = None
                starts_run = model is None
                updated = header != last_header
                last_label, last_header = label, header
                changes = actions['changes']
                while change + 1 < len(changes) and changes[change + 1]['tick'] <= label:
                    change += 1
                action = changes[change]
                aims = [task for task in decoded['tasks'] if task['type_id'] == 14]
                if len(aims) != 1 or not action['current_phase_available'] or action['tick'] > label:
                    model = certificate = None
                    if observe is not None:
                        observe(label, action=action, reason='action_or_aim_unavailable')
                    continue
                if updated:
                    if model is None:
                        model = SourceBodyAimValues(
                            self.contexts, self.events, pawn_wire=handle, interval=self.interval,
                            settings=self.settings, initial_context=self.contexts.cold_context(),
                            initial_hand_enabled=False, initial_action_active=False, initial_recovery_active=False,
                        )
                        certificate = HistoryAdmission(self.contexts, interval=self.interval, settings=self.settings)
                    samples = []
                    for task in decoded['tasks']:
                        if task['type_id'] == 1:
                            prefix = f"task{task['index']}.sample."
                            samples.append((self.mapping.resource_name(fields[prefix + 'resource_index'], 2),
                                            fields[prefix + 'normalized_time_raw16']))
                    try:
                        values = model.advance(label, pawn_wire=handle, weapon=action['weapon'], kind=action['kind'],
                                               phase=action['phase'], samples=samples)
                    except ValueError:
                        model = certificate = None
                        if observe is not None:
                            observe(label, action=action, reason='source_model_refusal')
                        continue
                    flags = {key: values['event_inputs'][key]
                             for key in ('hand_enabled', 'action_active', 'action_ending')}
                    certificate.advance(label, weapon=action['weapon'], **flags)
                if certificate is None:
                    continue
                proposed = model.last['fields']
                prefix = f"task{aims[0]['index']}.aim."
                original = {key: fields[prefix + key] for key in COMMON_FIELDS}
                record = dict(tick=label, header=header, slot=int(row['slot']), fields=proposed,
                              original_common=original, weapon=action['weapon'], handle=action['handle'],
                              topology=topology, payload=payload)
                if observe is not None:
                    observe(label, action=action, reason=None, known=tuple(sorted(certificate.known_at)),
                            flags=model.last['event_inputs'], proposed=proposed, original=original,
                            categories=frozenset(c for c, _ in certificate.contexts),
                            pitch=fields[prefix + 'member78.raw16'], header=header, starts_run=starts_run,
                            record=record)
                if not certificate.ready:
                    continue
                io.require(original['member97.raw3'] == proposed['member97.raw3'],
                           'Category mismatch must be resolved before cache testing')
                admitted[label] = record
        audited = self.actors[pawn]
        io.require(digest.hexdigest().upper() == audited['living_recipe_digest']
                   and len(admitted) == audited['history_counts']['forced_grip_history_admitted'],
                   'The complete actor digest and source-convergence count must replay exactly')
        return admitted

    def check_unchanged(self):
        self.tools.check_unchanged()
        self.contexts.check_unchanged()
        io.require(pin_demo(self.demo['path']) == self.demo
                   and all(io.pin(ref['path']) == ref for ref in self.dependencies), 'Aim projection inputs changed')
