//! Targeted repair of inspection animations in earlier 14201 conversions.
use super::{pipeline::verify_candidate_inproc, wire::*};
use crate::ag2_synth::{plan_ag2_body_writes, SynthProfiles, WeaponActionKind};
use crate::boundary::{field_writes_matching, CompactVal};
use crate::{index::DemoIndex, ScheduledFieldWrite, ScheduledScalar, SmallPath};
use anyhow::{ensure, Result};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Default)]
struct Track {
	state: BTreeMap<i32, u32>,
	state_path: Vec<i32>,
	time_path: Vec<i32>,
	class: u32,
}

/// Preserve all existing actions. Only the old deploy-to-idle timer can be
/// superseded. A repeated state carries the original timestamp, not a new press.
pub fn repair_inspects(demo: &[u8]) -> Result<(Vec<u8>, usize)> {
	let header = read_demo_header(demo)?;
	ensure!(
		header.network_protocol == 14201 && header.build_number != Some(10955),
		"expected a legacy demo previously converted by the 14201 fork"
	);
	let origin = derive_clock_origin(demo)?;
	let index = DemoIndex::build(demo)?;
	let ordinary: BTreeSet<_> = index
		.frames
		.iter()
		.filter(|f| f.cmd == crate::frame::CMD_PACKET)
		.map(|f| f.tick())
		.collect();
	let mut tracks = BTreeMap::<(u32, u32), Track>::new();
	for w in field_writes_matching(
		demo,
		&index,
		-1,
		0,
		i32::MAX,
		&["m_iWeaponGameplayAnimState", "m_flWeaponGameplayAnimStateTimestamp"],
	)? {
		let track = tracks.entry((w.entity as u32, w.serial)).or_default();
		track.class = w.class_id;
		if w.name.ends_with(".m_iWeaponGameplayAnimState") {
			track.state_path = w.path;
			if let Some(v) = CompactVal::from_debug_str(&w.value).as_u32() {
				track.state.insert(w.tick, v);
			}
		} else if w.name.ends_with(".m_flWeaponGameplayAnimStateTimestamp") {
			track.time_path = w.path;
		}
	}
	let (_, _, holds, _) = plan_ag2_body_writes(demo, &SynthProfiles::load_embedded()?, None, None)?;
	let windows = holds
		.active_holds
		.iter()
		.map(|h| ((h.entity, h.serial), &h.intervals))
		.collect::<BTreeMap<_, _>>();
	let mut writes = Vec::new();
	let mut repaired = 0;
	let mut presses: Vec<_> = holds
		.weapon_actions
		.iter()
		.filter(|e| matches!(e.kind, WeaponActionKind::InspectStart))
		.collect();
	presses.sort_by_key(|e| e.tick);
	for e in presses {
		let key = (e.entity, e.serial);
		let Some(track) = tracks.get_mut(&key) else { continue };
		let Some(&[start, end]) = windows
			.get(&key)
			.and_then(|ranges| ranges.iter().find(|&&[a, b]| a <= e.tick && e.tick <= b))
		else {
			continue;
		};
		if track.state_path.is_empty()
			|| track.time_path.is_empty()
			|| !ordinary.contains(&e.tick)
			|| track.state.contains_key(&e.tick)
			|| e.tick <= start
		{
			continue;
		}
		let Some((&previous, &state)) = track.state.range(start..e.tick).next_back() else {
			continue;
		};
		// Never displace a reload, shot, holster, existing inspection or other action.
		if !matches!(state, 11 | 50) {
			continue;
		}
		let until = e.tick.saturating_add(320);
		let mut changes = vec![(e.tick, 1000, e.tick)];
		let mut interrupted = false;
		for (&t, &value) in track.state.range(e.tick..=end) {
			if t >= until {
				break;
			}
			if state == 11 && value == 50 && t - previous <= 128 && changes.len() == 1 {
				changes.push((t, 1000, e.tick));
			} else {
				interrupted = true;
				break;
			}
		}
		if !interrupted && until <= end {
			if let Some(&t) = ordinary.range(until..=end).next() {
				if track.state.range(until..=t).next().is_none() {
					changes.push((t, 50, t));
				}
			}
		}
		for (tick, value, started) in changes {
			track.state.insert(tick, value);
			for (path, scalar) in [
				(&track.state_path, ScheduledScalar::U32(value)),
				(&track.time_path, ScheduledScalar::F32((origin + started) as f32 / 64.0)),
			] {
				writes.push(ScheduledFieldWrite {
					tick,
					entity_id: e.entity as i32,
					class_id: track.class,
					serial: e.serial,
					field_path: SmallPath::from_slice(path),
					value: scalar,
				});
			}
		}
		repaired += 1;
	}
	ensure!(repaired > 0, "no missing inspections with sufficient evidence");
	let (out, _) = crate::replace_scheduled_entity_writes_with_create(demo, writes, false)?;
	verify_candidate_inproc(&out, &event_rows(demo)?)?;
	Ok((out, repaired))
}
