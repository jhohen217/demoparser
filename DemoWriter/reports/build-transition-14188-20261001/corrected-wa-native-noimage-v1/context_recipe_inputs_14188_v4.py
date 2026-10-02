"""Additive resident active-slot proof; original absence and wire14 stay strict."""
import context_recipe_inputs_14188_v3 as previous_v3
import active_slot_csv_crosscheck_14188_v1 as active
previous=previous_v3.previous;wire=previous_v3.wire;matcher=previous_v3.matcher;require=previous_v3.require
def admit(path,candidate,candidate_sha):
    r,indexes,pins=previous_v3.admit(path,candidate,candidate_sha)
    require(r.get('resident_active_slot_verified') is True,'Current resident active-slot provenance absent')
    for key,labels in r['actors'].items():pins.update(active.admit_proof(labels['candidate_source_graft'],candidate,candidate_sha))
    for p in [previous_v3.__file__,active.__file__]:pins[str(p)]=matcher.sha(p).upper()
    return r,indexes,pins
