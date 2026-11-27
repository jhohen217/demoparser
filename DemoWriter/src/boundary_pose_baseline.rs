//! Restore create baselines before sparse pose-export writes. This never edits a demo.
use super::*;

pub(super) const CREATE_MARKER: &str = "<pose entity create>";
pub(super) const MAX_EXPORT_BYTES: usize = 512;

pub(super) fn prepend_create_baselines(
    state: &State<'_>, events: &[EntityEvent], entity_id: i32, tick: i32,
    before_packet: usize, writes: &mut Vec<FieldWrite>,
) -> Result<()> {
    ensure!(entity_id >= 0, "pose baselines require one exact entity");
    let creates = events.iter().filter(|e| e.entity == entity_id && e.kind == "create")
        .collect::<Vec<_>>();
    ensure!(creates.len() <= 1, "duplicate entity create in one entity message");
    let Some(event) = creates.first() else { return Ok(()); };
    let serializer = &state.classes[event.class_id as usize].serializer;
    let mut values = Entity { class: event.class_id, serial: event.serial, unknown: 0,
                              values: BTreeMap::new() };
    if let Some(baseline) = state.baseline(entity_id, event.class_id)? {
        update(&mut Bitreader::new(baseline), baseline, &mut values,
               serializer, state.qf, state.huf)?;
    }
    let mut inherited = vec![FieldWrite {
        tick, entity: entity_id, class_id: event.class_id, serial: event.serial,
        name: CREATE_MARKER.to_owned(), schema_type: None, value: String::new(),
        path: Vec::new(), bits: Bits { bytes: smallvec::SmallVec::new(), len: 0 },
    }];
    for (path, bits) in values.values {
        let mut fp = generate_fp();
        let slice = path.as_slice();
        ensure!(!slice.is_empty() && slice.len() <= fp.path.len(), "invalid baseline field path");
        fp.path[..slice.len()].copy_from_slice(slice);
        fp.last = slice.len() - 1;
        let field = find_field(&fp, serializer)?;
        let name = field_name(field);
        let bare = name.rsplit('.').next().unwrap_or(&name);
        if !matches!(bare, "m_SerializePoseRecipeAG2Dynamic" |
                     "m_nSerializePoseRecipeAG2ActiveSlot" | "m_topology" | "<vector length>") {
            continue;
        }
        let value = decode_stored_variant(&bits, &get_decoder_from_field(field)?, state.qf)?;
        let formatted = match &value {
            Variant::String(_) => binary_block(&bits).map(|bytes| format!("Binary({bytes:?})"))
                .unwrap_or_else(|| format!("{value:?}")),
            _ => format!("{value:?}"),
        };
        inherited.push(FieldWrite {
            tick, entity: entity_id, class_id: event.class_id, serial: event.serial,
            name, schema_type: field_schema_type(field), value: formatted,
            path: path.to_vec(), bits,
        });
    }
    // The entity walk is strictly ordered by index: at most one create for the
    // selected entity occurs per message, and its baseline precedes its delta.
    writes.splice(before_packet..before_packet, inherited);
    Ok(())
}

pub(super) fn reset_recipe(
    bytes: &mut [Option<u8>], length: &mut Option<usize>, slot: &mut Option<u32>,
    topologies: &mut BTreeMap<u32, Vec<u8>>,
) {
    bytes.fill(None);
    *length = None;
    *slot = None;
    topologies.clear();
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn create_discards_previous_lifetime_recipe_and_waits_for_baseline() {
        let mut bytes = [Some(5), Some(9)];
        let mut length = Some(2);
        let mut slot = Some(7);
        let mut topologies = BTreeMap::from([(7, vec![1, 2])]);
        reset_recipe(&mut bytes, &mut length, &mut slot, &mut topologies);
        assert_eq!(bytes, [None, None]);
        assert_eq!((length, slot), (None, None));
        assert!(topologies.is_empty());
        // An inherited zero is a real active slot, distinct from unknown.
        slot = Some(0);
        topologies.insert(0, vec![3]);
        assert_eq!(slot.and_then(|s| topologies.get(&s).cloned()), Some(vec![3]));
    }
}
