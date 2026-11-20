"""Admit exact armored secondary contacts into the source weapon builder."""

from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo
from .knife_attack_timing_v1 import INTENT_STATES, attack_profile, idle_limit
from .knife_idle_timing_v1 import KnifeIdleClock
from .numeric_report_io_v1 import document
from .source_knife_intents_v1 import knife_intent
from .viewmodel_timing_sequence_v1 import DrawIdleClock


ITEMS = {500:'weapon_bayonet', 516:'weapon_knife_push', 518:'weapon_knife_canis'}


def measured_contacts(paths, bank):
    profiles, refs = {}, []
    for path in paths:
        ref, proof = document(path)
        variant = proof['variant']
        item = variant['item']
        io.require(proof['schema'] == 'economy-knife-armored-contact-clock.2000948.v1' and
                   ITEMS.get(item) == proof['weapon'] and item not in profiles and
                   proof['attack_id'] == 'attack_knife_heavyhit' and proof['frames_saved'] == 0 and
                   proof['resource_bank']['environment'] == bank.environment and
                   pin_demo(proof['source']['path']) == proof['source'],
                   'Exact source and installed armored knife contact clock required')
        rows = proof['rows']
        io.require(len(rows) >= 3 and len({r['tick'] for r in rows}) == len(rows) and
                   all(r['scored'] == r['vector_matches'] == r['state_matches'] ==
                       r['timestamp_matches'] == 96 and not r['first_differences'] for r in rows),
                   'Three dense armored contacts must match every timing field')
        reference_ref, reference = document(proof['reference']['path'])
        io.require(reference_ref == proof['reference'] and reference['source'] == proof['source'],
                   'Pinned native knife reference required')
        root, graph, clips = bank.weapon(proof['weapon'])
        profile = attack_profile(graph,clips,attack_id=proof['attack_id'])
        io.require(profile['timing_equivalent_resources'] == proof['resources'] and
                   profile['attack']['m_flDuration'] == proof['attack_seconds'],
                   'Installed heavy-hit clock differs from native evidence')
        profiles[item] = (root,graph,clips,profile)
        refs.append(ref)
    io.require(set(profiles) == set(ITEMS),'Exact Bayonet, Shadow Daggers and Survival Knife controls required')
    return refs, profiles


def contact_intent(previous, current, *, damage, primary_fire, server_tick, interval, profiles):
    """Distinguish calibrated armored contacts without treating them as misses."""
    health, armor = damage if damage is not None else (None,None)
    item = current.get('m_iItemDefinitionIndex')
    if not primary_fire and (health,armor) == (55,4) and item in profiles:
        action = knife_intent(previous,current,primary_fire=False,server_tick=server_tick,interval=interval)
        io.require(action == 'secondary_hit','Armored knife contact requires an accepted secondary-hit cooldown')
        return action, item
    return knife_intent(previous,current,primary_fire=primary_fire,server_tick=server_tick,
                        interval=interval,damage=health), None


def armored_sequence_type(base):
    """Add a measured attack clock to the selected source recipe sequence."""
    class ArmoredContacts(base):
        def __init__(self, *args, armored_profiles, **kwargs):
            super().__init__(*args, **kwargs)
            self.armored_profiles = armored_profiles
            self.armored_contact = None

        def _measured_attack(self, weapon, tick, action, handle):
            item = self.armored_contact
            io.require(ITEMS[item] == weapon and action == 'secondary_hit','Exact measured secondary contact required')
            root, graph, clips, profile = self.armored_profiles[item]
            clock = DrawIdleClock(root,graph,profile['attack'],profile['idle'],profile['state'],profile['transition'],
                                  weapon,first_held_tick=tick,interval=self.interval,action_scale=self.scale)
            clock.source_idle_limit = idle_limit(graph,profile['idle'],clock.completion,self.interval,self.scale)
            return KnifeIdleClock(clock,graph,clips,weapon_index=handle&16383,interval=self.interval,
                                  action_scale=self.scale,active_state=INTENT_STATES[action],attack=True)

        def _new(self, weapon, kind, tick, seed, ammo, seed_start_tick, action, weapon_handle):
            if self.armored_contact is not None and seed == 'knife_attack':
                return self._measured_attack(weapon,tick,action,weapon_handle)
            return super()._new(weapon,kind,tick,seed,ammo,seed_start_tick,action,weapon_handle)

        def _advance(self, tick, action, ammo, server_tick, weapon_handle, throw_strength):
            if self.armored_contact is not None and action is not None:
                self.clock = self._measured_attack(self.weapon,tick,action,weapon_handle)
                action = None
            return super()._advance(tick,action,ammo,server_tick,weapon_handle,throw_strength)
    return ArmoredContacts
