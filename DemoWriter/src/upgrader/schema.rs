//! Flattened serializer (`DEM_SendTables`) schema unpacker, grafts, discovery, and light-probe validator.

use crate::upgrader::wire::{
    demo_frames, encode_frame, encode_varint, pb_edit_bytes, pb_edit_varint, pb_fields,
    pb_one_bytes, pb_one_varint, pb_opt_varint, pb_pack_bytes, pb_pack_varint, read_varint,
    rewrite_frames, PbValue,
};
use anyhow::{bail, ensure, Context, Result};
use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};

pub const TARGET_BODY: &str = "CBodyComponentBaseAnimGraph";
pub const SLOT_SERIALIZER: &str = "AnimGraph2SerializedPoseRecipeSlot_t";
pub const MOVEMENT_SERIALIZER: &str = "CCSPlayer_MovementServices";
pub const RENDER_GATE_FIELD: &str = "m_bHasEverProcessedCommand";
pub const BODYGROUPS_FIELD: &str = "m_nBodyGroupChoices";

pub const AG2_NAMES: &[&str] = &[
    "m_hModel",
    "m_flRootBoneOffset_x",
    "m_flRootBoneOffset_y",
    "m_flRootBoneOffset_z",
    "m_nRootBoneOffsetResetSerialNumber",
    "m_nAnimStateNoInterpSerialNumber",
    "m_nBodyGroupChoices",
    "m_nAnimationAlgorithm",
    "m_vecSecondarySkeletons",
    "m_nSecondarySkeletonMasterCount",
    "m_hGraphDefinitionAG2",
    "m_SerializePoseRecipeAG2Slots",
    "m_SerializePoseRecipeAG2Dynamic",
    "m_nSerializePoseRecipeAG2ActiveSlot",
    "m_nSerializePoseRecipeVersionAG2",
    "m_nServerGraphInstanceIteration",
    "m_nServerSerializationContextIteration",
    "m_primaryGraphId",
    "m_vecExternalGraphIds",
    "m_vecExternalClipIds",
    "m_vecSecondarySkeletonSlotIDs",
];

pub const WEAPON_STATE_TARGETS: &[&str] = &[
    "m_iWeaponGameplayAnimState",
    "m_flWeaponGameplayAnimStateTimestamp",
    "m_nDeployTick",
];

pub const WEAPON_TIMING_FIELD: &str = "m_networkAnimTiming";
pub const WEAPON_TIMING_TYPE: &str = "CNetworkUtlVectorBase< uint8 >";

pub const WEAPON_FOLLOWER_NAMES: &[&str] = &[
    "m_nAnimationAlgorithm",
    "m_nSecondarySkeletonMasterCount",
];

pub const WEAPON_CLASS_PREFIXES: &[&str] = &[
    "CWeapon",
    "CKnife",
    "CAK",
    "CDEagle",
    "CC4",
    "CFlashbang",
    "CHEGrenade",
    "CSmokeGrenade",
    "CMolotov",
    "CIncendiary",
    "CDecoy",
    "CItem_Healthshot",
];

const SYMBOL_TAGS: &[u32] = &[1, 2, 7, 9, 10, 12];

const LIGHT_PROBE_RENAMES: &[(&str, &str)] = &[
    ("m_Entity_hLightProbeTexture", "m_Entity_hLightProbeTexture_AmbientCube"),
    ("m_hLightProbeTexture", "m_Entity_hLightProbeTexture_AmbientCube"),
    ("m_hLightProbeDirectLightIndicesTexture", "m_Entity_hLightProbeDirectLightIndicesTexture"),
    ("m_hLightProbeDirectLightScalarsTexture", "m_Entity_hLightProbeDirectLightScalarsTexture"),
    ("m_hLightProbeDirectLightShadowsTexture", "m_Entity_hLightProbeDirectLightShadowsTexture"),
    ("m_nLightProbeSizeX", "m_Entity_nLightProbeSizeX"),
    ("m_nLightProbeSizeY", "m_Entity_nLightProbeSizeY"),
    ("m_nLightProbeSizeZ", "m_Entity_nLightProbeSizeZ"),
    ("m_nLightProbeAtlasX", "m_Entity_nLightProbeAtlasX"),
    ("m_nLightProbeAtlasY", "m_Entity_nLightProbeAtlasY"),
    ("m_nLightProbeAtlasZ", "m_Entity_nLightProbeAtlasZ"),
];

pub fn extract_sendtable(demo: &[u8]) -> Result<Vec<u8>> {
    let frames = demo_frames(demo)?;
    let st_frame = frames
        .into_iter()
        .find(|f| f.kind() == 4)
        .context("missing DEM_SendTables")?;
    let outer = st_frame.decoded_payload()?;
    let packed = pb_one_bytes(&outer, 1)?;
    let mut pos = 0usize;
    let n = read_varint(packed, &mut pos)? as usize;
    let flat = &packed[pos..];
    ensure!(flat.len() == n, "invalid flattened serializer length");
    Ok(flat.to_vec())
}

pub fn replace_sendtable_and_protocol(
    demo: &[u8],
    flat: &[u8],
    target_protocol: Option<u32>,
) -> Result<Vec<u8>> {
    let mut framed_flat = encode_varint(flat.len() as u64);
    framed_flat.extend_from_slice(flat);
    let mut seen_sendtable = 0usize;
    let mut seen_header = 0usize;

    let out = rewrite_frames(demo, |frame| {
        let kind = frame.kind();
        if kind == 4 {
            let dec = frame.decoded_payload()?;
            let updated = pb_edit_bytes(&dec, 1, |_| Ok(framed_flat.clone()))?;
            seen_sendtable += 1;
            return Ok(Some(encode_frame(frame.cmd_raw, frame.tick_raw, &updated)?));
        }
        if kind == 1 {
            if let Some(proto) = target_protocol {
                let dec = frame.decoded_payload()?;
                let updated = pb_edit_varint(&dec, 2, |_| Ok(u64::from(proto)))?;
                seen_header += 1;
                return Ok(Some(encode_frame(frame.cmd_raw, frame.tick_raw, &updated)?));
            }
        }
        Ok(None)
    })?;

    ensure!(seen_sendtable == 1, "expected exactly 1 DEM_SendTables frame");
    if target_protocol.is_some() {
        ensure!(seen_header == 1, "expected exactly 1 DEM_FileHeader frame");
    }
    Ok(out)
}

#[derive(Clone, Debug)]
pub struct FlatSchema {
    pub symbols: Vec<String>,
    pub serializers: Vec<Vec<u8>>,
    pub descriptors: Vec<Vec<u8>>,
    pub named: BTreeMap<(String, u32), usize>,
}

impl FlatSchema {
    pub fn unpack(flat: &[u8]) -> Result<Self> {
        let mut symbols = Vec::new();
        let mut serializers = Vec::new();
        let mut descriptors = Vec::new();
        for f in pb_fields(flat)? {
            match (f.number, f.value) {
                (1, PbValue::Bytes(b)) => serializers.push(b.to_vec()),
                (2, PbValue::Bytes(b)) => symbols.push(std::str::from_utf8(b)?.to_owned()),
                (3, PbValue::Bytes(b)) => descriptors.push(b.to_vec()),
                _ => {}
            }
        }
        let mut named = BTreeMap::new();
        for (i, raw) in serializers.iter().enumerate() {
            let sym_idx = pb_one_varint(raw, 1)? as usize;
            let ver = pb_opt_varint(raw, 2)?.unwrap_or(0) as u32;
            let name = symbols.get(sym_idx).context("serializer symbol out of range")?.clone();
            named.insert((name, ver), i);
        }
        Ok(Self {
            symbols,
            serializers,
            descriptors,
            named,
        })
    }

    pub fn desc_name(&self, desc_idx: usize) -> Result<&str> {
        let raw = self.descriptors.get(desc_idx).context("descriptor index out of range")?;
        let sym = pb_one_varint(raw, 2)? as usize;
        self.symbols
            .get(sym)
            .map(String::as_str)
            .context("descriptor name symbol out of range")
    }

    pub fn desc_type(&self, desc_idx: usize) -> Result<&str> {
        let raw = self.descriptors.get(desc_idx).context("descriptor index out of range")?;
        let sym = pb_one_varint(raw, 1)? as usize;
        self.symbols
            .get(sym)
            .map(String::as_str)
            .context("descriptor type symbol out of range")
    }

    fn ser_field_indices(ser_raw: &[u8]) -> Result<Vec<usize>> {
        let mut out = Vec::new();
        for f in pb_fields(ser_raw)? {
            if f.number == 3 {
                if let PbValue::Varint(v) = f.value {
                    out.push(v as usize);
                }
            }
        }
        Ok(out)
    }

    fn copy_descriptor(
        desc_raw: &[u8],
        src_syms: &[String],
        sym_map: &mut HashMap<String, usize>,
        added_syms: &mut Vec<String>,
        base_sym_count: usize,
    ) -> Result<Vec<u8>> {
        let mut out = Vec::with_capacity(desc_raw.len());
        for f in pb_fields(desc_raw)? {
            if SYMBOL_TAGS.contains(&f.number) {
                let old_sym = match f.value {
                    PbValue::Varint(v) => v as usize,
                    _ => bail!("unexpected wire type on descriptor symbol tag {}", f.number),
                };
                let name = &src_syms[old_sym];
                let mapped = if let Some(&idx) = sym_map.get(name) {
                    idx
                } else {
                    let idx = base_sym_count + added_syms.len();
                    added_syms.push(name.clone());
                    sym_map.insert(name.clone(), idx);
                    idx
                };
                out.extend_from_slice(&pb_pack_varint(f.number, mapped as u64));
            } else {
                out.extend_from_slice(f.raw);
            }
        }
        Ok(out)
    }
}

pub fn pawn_body_version(schema: &FlatSchema) -> Result<u32> {
    let &pawn_id = schema
        .named
        .get(&("CCSPlayerPawn".to_owned(), 0))
        .context("missing CCSPlayerPawn@0")?;
    for idx in FlatSchema::ser_field_indices(&schema.serializers[pawn_id])? {
        if schema.desc_name(idx)? == "CBodyComponent" {
            let raw = &schema.descriptors[idx];
            let target_sym = pb_one_varint(raw, 7)? as usize;
            let target_name = &schema.symbols[target_sym];
            ensure!(
                target_name == TARGET_BODY,
                "unsupported CCSPlayerPawn body serializer: {target_name}"
            );
            return Ok(pb_opt_varint(raw, 8)?.unwrap_or(0) as u32);
        }
    }
    bail!("CCSPlayerPawn has no CBodyComponent field")
}

pub fn graft_ag2_body_dynamic(old_flat: &[u8], target_flat: &[u8]) -> Result<Vec<u8>> {
    let old = FlatSchema::unpack(old_flat)?;
    let target = FlatSchema::unpack(target_flat)?;
    let body_ver = pawn_body_version(&old)?;

    ensure!(
        !old.named.contains_key(&(SLOT_SERIALIZER.to_owned(), 0)),
        "slot serializer is already present"
    );
    let &new_body_idx = target
        .named
        .get(&(TARGET_BODY.to_owned(), 3))
        .context("target missing CBodyComponentBaseAnimGraph@3")?;
    let &old_body_idx = old
        .named
        .get(&(TARGET_BODY.to_owned(), body_ver))
        .with_context(|| format!("old missing {TARGET_BODY}@{body_ver}"))?;
    let &slot_idx = target
        .named
        .get(&(SLOT_SERIALIZER.to_owned(), 0))
        .context("target missing slot serializer")?;

    let mut old_names = HashSet::new();
    for fi in FlatSchema::ser_field_indices(&old.serializers[old_body_idx])? {
        old_names.insert(old.desc_name(fi)?.to_owned());
    }

    let mut sym_map: HashMap<String, usize> = old
        .symbols
        .iter()
        .enumerate()
        .map(|(i, s)| (s.clone(), i))
        .collect();
    let mut added_syms = Vec::new();
    let mut added_descs = Vec::new();
    let base_sym_count = old.symbols.len();
    let base_desc_count = old.descriptors.len();

    let intern_sym = |src_idx: usize, sym_map: &mut HashMap<String, usize>, added_syms: &mut Vec<String>| -> usize {
        let name = &target.symbols[src_idx];
        if let Some(&i) = sym_map.get(name) {
            i
        } else {
            let i = base_sym_count + added_syms.len();
            added_syms.push(name.clone());
            sym_map.insert(name.clone(), i);
            i
        }
    };

    let nslot_raw = &target.serializers[slot_idx];
    let slot_fields = FlatSchema::ser_field_indices(nslot_raw)?;
    ensure!(slot_fields.len() == 1, "unexpected slot serializer shape");
    added_descs.push(FlatSchema::copy_descriptor(
        &target.descriptors[slot_fields[0]],
        &target.symbols,
        &mut sym_map,
        &mut added_syms,
        base_sym_count,
    )?);

    let mut slot_ser = Vec::new();
    for f in pb_fields(nslot_raw)? {
        match (f.number, f.value) {
            (1, PbValue::Varint(v)) => {
                let s = intern_sym(v as usize, &mut sym_map, &mut added_syms);
                slot_ser.extend_from_slice(&pb_pack_varint(1, s as u64));
            }
            (3, _) => {
                slot_ser.extend_from_slice(&pb_pack_varint(3, base_desc_count as u64));
            }
            _ => slot_ser.extend_from_slice(f.raw),
        }
    }

    let mut old_body_ser = old.serializers[old_body_idx].clone();
    let mut added_names = HashSet::new();
    let ag2_set: HashSet<&str> = AG2_NAMES.iter().copied().collect();
    for fi in FlatSchema::ser_field_indices(&target.serializers[new_body_idx])? {
        let name = target.desc_name(fi)?;
        if !ag2_set.contains(name) || old_names.contains(name) {
            continue;
        }
        let remapped = FlatSchema::copy_descriptor(
            &target.descriptors[fi],
            &target.symbols,
            &mut sym_map,
            &mut added_syms,
            base_sym_count,
        )?;
        let new_desc_idx = base_desc_count + added_descs.len();
        added_descs.push(remapped);
        added_names.insert(name.to_owned());
        old_body_ser.extend_from_slice(&pb_pack_varint(3, new_desc_idx as u64));
    }

    for &needed in AG2_NAMES {
        ensure!(
            old_names.contains(needed) || added_names.contains(needed),
            "missing requested AG2 field {needed}"
        );
    }

    let mut out = Vec::with_capacity(old_flat.len() + 4096);
    let mut ser_ordinal = 0usize;
    for f in pb_fields(old_flat)? {
        if f.number == 1 {
            if ser_ordinal == old_body_idx {
                out.extend_from_slice(&pb_pack_bytes(1, &slot_ser));
                out.extend_from_slice(&pb_pack_bytes(1, &old_body_ser));
                ser_ordinal += 1;
                continue;
            }
            ser_ordinal += 1;
        }
        out.extend_from_slice(f.raw);
    }
    for sym in added_syms {
        out.extend_from_slice(&pb_pack_bytes(2, sym.as_bytes()));
    }
    for desc in added_descs {
        out.extend_from_slice(&pb_pack_bytes(3, &desc));
    }
    Ok(out)
}

pub fn graft_weapon_state(old_flat: &[u8], current_flat: &[u8]) -> Result<Vec<u8>> {
    let old = FlatSchema::unpack(old_flat)?;
    let cur = FlatSchema::unpack(current_flat)?;

    let mut old_by_name = BTreeMap::<String, Vec<(u32, usize)>>::new();
    for ((name, ver), &idx) in &old.named {
        old_by_name.entry(name.clone()).or_default().push((*ver, idx));
    }
    let mut cur_by_name = BTreeMap::<String, Vec<(u32, usize)>>::new();
    for ((name, ver), &idx) in &cur.named {
        cur_by_name.entry(name.clone()).or_default().push((*ver, idx));
    }

    let mut sym_map: HashMap<String, usize> = old
        .symbols
        .iter()
        .enumerate()
        .map(|(i, s)| (s.clone(), i))
        .collect();
    let mut added_syms = Vec::new();
    let mut added_descs = Vec::new();
    let mut replacements = HashMap::<usize, Vec<u8>>::new();
    let base_sym_count = old.symbols.len();
    let base_desc_count = old.descriptors.len();

    for (cls_name, cur_vars) in &cur_by_name {
        if cur_vars.len() != 1 {
            continue;
        }
        let cur_idx = cur_vars[0].1;
        let mut cur_targets = HashMap::<&str, usize>::new();
        for fi in FlatSchema::ser_field_indices(&cur.serializers[cur_idx])? {
            let name = cur.desc_name(fi)?;
            if WEAPON_STATE_TARGETS.contains(&name) {
                cur_targets.entry(name).or_insert(fi);
            }
        }
        if cur_targets.is_empty() {
            continue;
        }
        let Some(old_vars) = old_by_name.get(cls_name) else {
            continue;
        };
        if old_vars.len() != 1 {
            continue;
        }
        let old_idx = old_vars[0].1;
        let mut old_fields = HashMap::<String, usize>::new();
        for fi in FlatSchema::ser_field_indices(&old.serializers[old_idx])? {
            old_fields.entry(old.desc_name(fi)?.to_owned()).or_insert(fi);
        }

        let mut new_ser = old.serializers[old_idx].clone();
        let mut modified = false;
        for &target_field in WEAPON_STATE_TARGETS {
            let Some(&cur_fi) = cur_targets.get(target_field) else {
                continue;
            };
            if let Some(&old_fi) = old_fields.get(target_field) {
                ensure!(
                    old.desc_type(old_fi)? == cur.desc_type(cur_fi)?,
                    "existing field type differs for {cls_name}.{target_field}"
                );
                continue;
            }
            let copied = FlatSchema::copy_descriptor(
                &cur.descriptors[cur_fi],
                &cur.symbols,
                &mut sym_map,
                &mut added_syms,
                base_sym_count,
            )?;
            let new_di = base_desc_count + added_descs.len();
            added_descs.push(copied);
            new_ser.extend_from_slice(&pb_pack_varint(3, new_di as u64));
            modified = true;
        }
        if modified {
            replacements.insert(old_idx, new_ser);
        }
    }

    let mut out = Vec::with_capacity(old_flat.len() + 2048);
    let mut ser_ord = 0usize;
    for f in pb_fields(old_flat)? {
        if f.number == 1 {
            if let Some(rep) = replacements.get(&ser_ord) {
                out.extend_from_slice(&pb_pack_bytes(1, rep));
            } else {
                out.extend_from_slice(f.raw);
            }
            ser_ord += 1;
            continue;
        }
        out.extend_from_slice(f.raw);
    }
    for s in added_syms {
        out.extend_from_slice(&pb_pack_bytes(2, s.as_bytes()));
    }
    for d in added_descs {
        out.extend_from_slice(&pb_pack_bytes(3, &d));
    }
    Ok(out)
}

pub fn graft_weapon_timing(old_flat: &[u8], current_flat: &[u8]) -> Result<Vec<u8>> {
    let old = FlatSchema::unpack(old_flat)?;
    let cur = FlatSchema::unpack(current_flat)?;
    let key = ("CCSPlayer_WeaponServices".to_owned(), 0u32);
    let &old_id = old.named.get(&key).context("missing old CCSPlayer_WeaponServices")?;
    let &cur_id = cur.named.get(&key).context("missing current CCSPlayer_WeaponServices")?;

    for fi in FlatSchema::ser_field_indices(&old.serializers[old_id])? {
        if old.desc_name(fi)? == WEAPON_TIMING_FIELD {
            return Ok(old_flat.to_vec());
        }
    }

    let cur_indices = FlatSchema::ser_field_indices(&cur.serializers[cur_id])?;
    let mut found_fi = None;
    for fi in cur_indices {
        if cur.desc_name(fi)? == WEAPON_TIMING_FIELD {
            ensure!(found_fi.is_none(), "expected unique {WEAPON_TIMING_FIELD} in reference");
            found_fi = Some(fi);
        }
    }
    let cur_fi = found_fi.context("missing current m_networkAnimTiming")?;
    ensure!(
        cur.desc_type(cur_fi)? == WEAPON_TIMING_TYPE,
        "m_networkAnimTiming type mismatch"
    );

    let mut sym_map: HashMap<String, usize> = old
        .symbols
        .iter()
        .enumerate()
        .map(|(i, s)| (s.clone(), i))
        .collect();
    let mut added_syms = Vec::new();
    let desc = FlatSchema::copy_descriptor(
        &cur.descriptors[cur_fi],
        &cur.symbols,
        &mut sym_map,
        &mut added_syms,
        old.symbols.len(),
    )?;
    let new_di = old.descriptors.len();
    let mut new_ser = old.serializers[old_id].clone();
    new_ser.extend_from_slice(&pb_pack_varint(3, new_di as u64));

    let mut out = Vec::with_capacity(old_flat.len() + 256);
    let mut ser_ord = 0usize;
    for f in pb_fields(old_flat)? {
        if f.number == 1 {
            if ser_ord == old_id {
                out.extend_from_slice(&pb_pack_bytes(1, &new_ser));
            } else {
                out.extend_from_slice(f.raw);
            }
            ser_ord += 1;
            continue;
        }
        out.extend_from_slice(f.raw);
    }
    for s in added_syms {
        out.extend_from_slice(&pb_pack_bytes(2, s.as_bytes()));
    }
    out.extend_from_slice(&pb_pack_bytes(3, &desc));
    Ok(out)
}

pub fn rename_light_probes(flat: &[u8]) -> Result<Vec<u8>> {
    let schema = FlatSchema::unpack(flat)?;
    let mut index_of: HashMap<String, usize> = schema
        .symbols
        .iter()
        .enumerate()
        .map(|(i, s)| (s.clone(), i))
        .collect();
    if index_of.contains_key("m_Entity_hLightProbeTexture_AmbientCube")
        && !index_of.contains_key("m_Entity_hLightProbeTexture")
        && !index_of.contains_key("m_hLightProbeTexture")
    {
        return Ok(flat.to_vec());
    }

    // New symbol indices depend on iteration order and are written into the demo.
    let active: BTreeMap<&str, &str> = LIGHT_PROBE_RENAMES
        .iter()
        .filter(|(old, _)| index_of.contains_key(*old))
        .copied()
        .collect();
    ensure!(!active.is_empty(), "no recognized legacy light-probe field in sendtable");

    let mut added = Vec::new();
    for &new_name in active.values() {
        if !index_of.contains_key(new_name) {
            let idx = schema.symbols.len() + added.len();
            index_of.insert(new_name.to_owned(), idx);
            added.push(new_name.to_owned());
        }
    }

    let mut changed = HashMap::<usize, Vec<u8>>::new();
    for (i, raw) in schema.descriptors.iter().enumerate() {
        let mut rebuilt = Vec::with_capacity(raw.len());
        let mut hit = false;
        for f in pb_fields(raw)? {
            if f.number == 2 {
                if let PbValue::Varint(v) = f.value {
                    let sym = &schema.symbols[v as usize];
                    if let Some(&new_name) = active.get(sym.as_str()) {
                        rebuilt.extend_from_slice(&pb_pack_varint(2, index_of[new_name] as u64));
                        hit = true;
                        continue;
                    }
                }
            }
            rebuilt.extend_from_slice(f.raw);
        }
        if hit {
            changed.insert(i, rebuilt);
        }
    }

    let mut out = Vec::with_capacity(flat.len() + 256);
    let mut desc_ord = 0usize;
    for f in pb_fields(flat)? {
        if f.number == 3 {
            if let Some(rep) = changed.get(&desc_ord) {
                out.extend_from_slice(&pb_pack_bytes(3, rep));
            } else {
                out.extend_from_slice(f.raw);
            }
            desc_ord += 1;
            continue;
        }
        out.extend_from_slice(f.raw);
    }
    for sym in added {
        out.extend_from_slice(&pb_pack_bytes(2, sym.as_bytes()));
    }
    Ok(out)
}

pub fn validate_light_probes(demo: &[u8]) -> Result<()> {
    let flat = extract_sendtable(demo)?;
    validate_light_probes_flat(&flat)
}

pub fn validate_light_probes_flat(flat: &[u8]) -> Result<()> {
    let schema = FlatSchema::unpack(flat)?;
    for vol in ["CEnvLightProbeVolume", "CEnvCombinedLightProbeVolume"] {
        let &id = schema
            .named
            .get(&(vol.to_owned(), 0))
            .with_context(|| format!("missing light-volume serializer {vol}@0"))?;
        let mut ambient = 0usize;
        let mut legacy = 0usize;
        for fi in FlatSchema::ser_field_indices(&schema.serializers[id])? {
            match schema.desc_name(fi)? {
                "m_Entity_hLightProbeTexture_AmbientCube" => ambient += 1,
                "m_Entity_hLightProbeTexture" => legacy += 1,
                _ => {}
            }
        }
        ensure!(
            ambient == 1 && legacy == 0,
            "{vol}@0 light-probe invalid: ambient={ambient}, legacy={legacy}"
        );
    }
    Ok(())
}

fn graft_missing_serializer_fields(
    old_flat: &[u8],
    target_flat: &[u8],
    serializer_name: &str,
    wanted_fields: &[&str],
) -> Result<Vec<u8>> {
    let old = FlatSchema::unpack(old_flat)?;
    let cur = FlatSchema::unpack(target_flat)?;
    let key = (serializer_name.to_owned(), 0u32);
    let &old_id = old
        .named
        .get(&key)
        .with_context(|| format!("missing old {serializer_name}"))?;
    let &cur_id = cur
        .named
        .get(&key)
        .with_context(|| format!("missing current {serializer_name}"))?;

    let mut existing = HashSet::new();
    for fi in FlatSchema::ser_field_indices(&old.serializers[old_id])? {
        existing.insert(old.desc_name(fi)?.to_owned());
    }
    let missing: Vec<&str> = wanted_fields
        .iter()
        .copied()
        .filter(|name| !existing.contains(*name))
        .collect();
    if missing.is_empty() {
        return Ok(old_flat.to_vec());
    }

    let cur_indices = FlatSchema::ser_field_indices(&cur.serializers[cur_id])?;
    let mut sym_map: HashMap<String, usize> = old
        .symbols
        .iter()
        .enumerate()
        .map(|(i, s)| (s.clone(), i))
        .collect();
    let mut added_syms = Vec::new();
    let mut new_descs = Vec::with_capacity(missing.len());
    let mut new_ser = old.serializers[old_id].clone();
    let mut next_di = old.descriptors.len();

    for name in missing {
        let found: Vec<usize> = cur_indices
            .iter()
            .copied()
            .filter(|&fi| cur.desc_name(fi).ok() == Some(name))
            .collect();
        ensure!(found.len() == 1, "expected one {name} in reference {serializer_name}");
        let desc = FlatSchema::copy_descriptor(
            &cur.descriptors[found[0]],
            &cur.symbols,
            &mut sym_map,
            &mut added_syms,
            old.symbols.len(),
        )?;
        new_descs.push(desc);
        new_ser.extend_from_slice(&pb_pack_varint(3, next_di as u64));
        next_di += 1;
    }

    let mut out = Vec::with_capacity(old_flat.len() + 256);
    let mut ser_ord = 0usize;
    for f in pb_fields(old_flat)? {
        if f.number == 1 {
            if ser_ord == old_id {
                out.extend_from_slice(&pb_pack_bytes(1, &new_ser));
            } else {
                out.extend_from_slice(f.raw);
            }
            ser_ord += 1;
            continue;
        }
        out.extend_from_slice(f.raw);
    }
    for s in added_syms {
        out.extend_from_slice(&pb_pack_bytes(2, s.as_bytes()));
    }
    for desc in new_descs {
        out.extend_from_slice(&pb_pack_bytes(3, &desc));
    }
    Ok(out)
}

pub fn graft_movement_fields(old_flat: &[u8], target_flat: &[u8]) -> Result<Vec<u8>> {
    graft_missing_serializer_fields(
        old_flat,
        target_flat,
        MOVEMENT_SERIALIZER,
        &[
            RENDER_GATE_FIELD,
            "m_flDuckRootOffset",
            "m_flDuckViewOffset",
            "m_flBombPlantViewOffset",
        ],
    )
}

pub fn graft_movement_render_gate(old_flat: &[u8], target_flat: &[u8]) -> Result<Vec<u8>> {
    graft_movement_fields(old_flat, target_flat)
}

pub fn graft_pawn_compat_fields(old_flat: &[u8], target_flat: &[u8]) -> Result<Vec<u8>> {
    graft_missing_serializer_fields(
        old_flat,
        target_flat,
        "CCSPlayerPawn",
        &["m_hDefaultController", "m_bRagdollClientSide"],
    )
}

pub fn rename_legacy_schema_symbols(flat: &[u8]) -> Result<Vec<u8>> {
    let schema = FlatSchema::unpack(flat)?;
    let mut sym_idx: HashMap<String, usize> = schema
        .symbols
        .iter()
        .enumerate()
        .map(|(i, s)| (s.clone(), i))
        .collect();

    let rename_sym_src = sym_idx.get("m_nameStringableIndex").copied();
    let rename_sym_dst_existing = sym_idx.get("m_nameStringTableIndex").copied();

    let mut indirect_targets = Vec::new();
    if let Some(&lc_id) = schema.named.get(&("CLightComponent".to_owned(), 0)) {
        for fi in FlatSchema::ser_field_indices(&schema.serializers[lc_id])? {
            if schema.desc_name(fi)? == "m_nIndirectLight" {
                indirect_targets.push((lc_id, fi));
            }
        }
    }

    if rename_sym_src.is_none() && indirect_targets.is_empty() {
        return Ok(flat.to_vec());
    }

    let mut added_syms = Vec::new();
    let bounce_sym_idx = if !indirect_targets.is_empty() {
        if let Some(&idx) = sym_idx.get("m_nBounceLight") {
            Some(idx)
        } else {
            let idx = schema.symbols.len() + added_syms.len();
            sym_idx.insert("m_nBounceLight".to_owned(), idx);
            added_syms.push("m_nBounceLight".to_owned());
            Some(idx)
        }
    } else {
        None
    };

    let mut changed_descs = HashMap::<usize, Vec<u8>>::new();
    let mut cloned_descs = Vec::<Vec<u8>>::new();
    let mut changed_sers = HashMap::<usize, Vec<u8>>::new();

    if let (Some(src), Some(dst)) = (rename_sym_src, rename_sym_dst_existing) {
        for (i, raw) in schema.descriptors.iter().enumerate() {
            if pb_opt_varint(raw, 2)? == Some(src as u64) {
                changed_descs.insert(i, scalar_desc_edit(raw, 2, dst as u64)?);
            }
        }
    }

    if let Some(bounce_idx) = bounce_sym_idx {
        let mut usage = HashMap::<usize, usize>::new();
        for ser_raw in &schema.serializers {
            for fi in FlatSchema::ser_field_indices(ser_raw)? {
                *usage.entry(fi).or_insert(0) += 1;
            }
        }
        for (lc_id, fi) in indirect_targets {
            let base_raw = changed_descs
                .get(&fi)
                .map(Vec::as_slice)
                .unwrap_or(&schema.descriptors[fi]);
            let edited = scalar_desc_edit(base_raw, 2, bounce_idx as u64)?;
            if usage.get(&fi).copied().unwrap_or(0) <= 1 {
                changed_descs.insert(fi, edited);
            } else {
                let new_di = schema.descriptors.len() + cloned_descs.len();
                cloned_descs.push(edited);
                let ser_src = changed_sers
                    .get(&lc_id)
                    .map(Vec::as_slice)
                    .unwrap_or(&schema.serializers[lc_id]);
                let mut rebuilt_ser = Vec::with_capacity(ser_src.len() + 8);
                for sf in pb_fields(ser_src)? {
                    if sf.number == 3 {
                        if let PbValue::Varint(v) = sf.value {
                            if v as usize == fi {
                                rebuilt_ser.extend_from_slice(&pb_pack_varint(3, new_di as u64));
                                continue;
                            }
                        }
                    }
                    rebuilt_ser.extend_from_slice(sf.raw);
                }
                changed_sers.insert(lc_id, rebuilt_ser);
            }
        }
    }

    let direct_rename_sym = rename_sym_src.filter(|_| rename_sym_dst_existing.is_none());
    let mut out = Vec::with_capacity(flat.len() + 128);
    let mut ser_ord = 0usize;
    let mut sym_ord = 0usize;
    let mut desc_ord = 0usize;
    for f in pb_fields(flat)? {
        match f.number {
            1 => {
                if let Some(rep) = changed_sers.get(&ser_ord) {
                    out.extend_from_slice(&pb_pack_bytes(1, rep));
                } else {
                    out.extend_from_slice(f.raw);
                }
                ser_ord += 1;
            }
            2 => {
                if direct_rename_sym == Some(sym_ord) {
                    out.extend_from_slice(&pb_pack_bytes(2, b"m_nameStringTableIndex"));
                } else {
                    out.extend_from_slice(f.raw);
                }
                sym_ord += 1;
            }
            3 => {
                if let Some(rep) = changed_descs.get(&desc_ord) {
                    out.extend_from_slice(&pb_pack_bytes(3, rep));
                } else {
                    out.extend_from_slice(f.raw);
                }
                desc_ord += 1;
            }
            _ => out.extend_from_slice(f.raw),
        }
    }
    for s in added_syms {
        out.extend_from_slice(&pb_pack_bytes(2, s.as_bytes()));
    }
    for d in cloned_descs {
        out.extend_from_slice(&pb_pack_bytes(3, &d));
    }
    Ok(out)
}

pub fn resolve_pawn_velocity_paths(flat: &[u8]) -> Result<Option<[Vec<i32>; 3]>> {
    let schema = FlatSchema::unpack(flat)?;
    let Some(&pawn_id) = schema.named.get(&("CCSPlayerPawn".to_owned(), 0)) else {
        return Ok(None);
    };
    let mut vx = None;
    let mut vy = None;
    let mut vz = None;
    for (pos, fi) in FlatSchema::ser_field_indices(&schema.serializers[pawn_id])?
        .into_iter()
        .enumerate()
    {
        let raw = &schema.descriptors[fi];
        let Some(sn_idx) = pb_opt_varint(raw, 9)? else {
            continue;
        };
        if schema.symbols.get(sn_idx as usize).map(String::as_str) != Some("m_vecVelocity") {
            continue;
        }
        match schema.desc_name(fi)? {
            "m_vecX" => vx = Some(vec![pos as i32]),
            "m_vecY" => vy = Some(vec![pos as i32]),
            "m_vecZ" => vz = Some(vec![pos as i32]),
            _ => {}
        }
    }
    Ok(match (vx, vy, vz) {
        (Some(x), Some(y), Some(z)) => Some([x, y, z]),
        _ => None,
    })
}

fn scalar_desc_edit(raw: &[u8], tag: u32, value: u64) -> Result<Vec<u8>> {
    let mut found = 0usize;
    let mut out = Vec::with_capacity(raw.len() + 8);
    for f in pb_fields(raw)? {
        if f.number == tag {
            found += 1;
            out.extend_from_slice(&pb_pack_varint(tag, value));
        } else {
            out.extend_from_slice(f.raw);
        }
    }
    if found == 0 {
        out.extend_from_slice(&pb_pack_varint(tag, value));
    }
    ensure!(found <= 1, "expected unique scalar descriptor tag {tag}");
    Ok(out)
}

#[derive(Clone, Debug)]
pub struct ExtendedWeaponClassPaths {
    pub animation_algorithm: Vec<i32>,
    pub secondary_skeleton_master_count: Vec<i32>,
    pub bodygroup_choices: Vec<i32>,
}

pub fn extend_weapon_body_schema(
    flat: &[u8],
    weapon_classes: &BTreeSet<String>,
) -> Result<(Vec<u8>, BTreeMap<String, ExtendedWeaponClassPaths>)> {
    let schema = FlatSchema::unpack(flat)?;
    let proto_ver = pawn_body_version(&schema)?;
    let &old_idx = schema
        .named
        .get(&(TARGET_BODY.to_owned(), 0))
        .context("missing old CBodyComponentBaseAnimGraph@0")?;
    let &proto_idx = schema
        .named
        .get(&(TARGET_BODY.to_owned(), proto_ver))
        .context("missing pawn body prototype serializer")?;
    let old_ser = &schema.serializers[old_idx];
    let old_fields = FlatSchema::ser_field_indices(old_ser)?;
    let old_names: HashSet<&str> = old_fields
        .iter()
        .map(|&fi| schema.desc_name(fi))
        .collect::<Result<HashSet<_>>>()?;

    let mut available = HashMap::<String, usize>::new();
    for fi in FlatSchema::ser_field_indices(&schema.serializers[proto_idx])? {
        available.insert(schema.desc_name(fi)?.to_owned(), fi);
    }

    let wanted_names = [
        WEAPON_FOLLOWER_NAMES[0],
        WEAPON_FOLLOWER_NAMES[1],
        BODYGROUPS_FIELD,
    ];
    let new_names: Vec<&str> = wanted_names
        .iter()
        .copied()
        .filter(|n| !old_names.contains(*n))
        .collect();
    ensure!(!new_names.is_empty(), "no new weapon body fields to add");
    for &n in &new_names {
        ensure!(
            available.contains_key(n),
            "missing prototype field {n} in {TARGET_BODY}@{proto_ver}"
        );
    }

    let max_ver = schema
        .named
        .keys()
        .filter(|(n, _)| n == TARGET_BODY)
        .map(|(_, v)| *v)
        .max()
        .unwrap_or(0);
    let version = max_ver + 1;
    let mut new_body = scalar_desc_edit(old_ser, 2, u64::from(version))?;
    for &n in &new_names {
        new_body.extend_from_slice(&pb_pack_varint(3, available[n] as u64));
    }

    let mut all_target_weapons = weapon_classes.clone();
    for ((cname, cver), &cidx) in &schema.named {
        if *cver == 0 && WEAPON_CLASS_PREFIXES.iter().any(|p| cname.starts_with(p)) {
            for fi in FlatSchema::ser_field_indices(&schema.serializers[cidx])? {
                if schema.desc_name(fi)? == "CBodyComponent" {
                    let raw = &schema.descriptors[fi];
                    let ref_sym = pb_one_varint(raw, 7)? as usize;
                    let ref_ver = pb_opt_varint(raw, 8)?.unwrap_or(0) as u32;
                    if schema.symbols[ref_sym] == TARGET_BODY && ref_ver == 0 {
                        all_target_weapons.insert(cname.clone());
                    }
                }
            }
        }
    }

    let mut extra_descs = Vec::<Vec<u8>>::new();
    let mut replacements = BTreeMap::<usize, Vec<u8>>::new();
    let mut descriptor_cache = HashMap::<usize, usize>::new();
    let mut class_paths = BTreeMap::<String, ExtendedWeaponClassPaths>::new();

    for cls in &all_target_weapons {
        let &sidx = schema
            .named
            .get(&(cls.clone(), 0))
            .with_context(|| format!("missing weapon serializer {cls}@0"))?;
        let sraw = &schema.serializers[sidx];
        let sfields = FlatSchema::ser_field_indices(sraw)?;
        let mut body_roots = Vec::new();
        for (pos, &fi) in sfields.iter().enumerate() {
            if schema.desc_name(fi)? == "CBodyComponent" {
                body_roots.push(pos);
            }
        }
        ensure!(body_roots.len() == 1, "unique CBodyComponent required for {cls}");
        let root = body_roots[0];
        let descriptor = sfields[root];
        let changed_di = if let Some(&cached) = descriptor_cache.get(&descriptor) {
            cached
        } else {
            let di = schema.descriptors.len() + extra_descs.len();
            extra_descs.push(scalar_desc_edit(&schema.descriptors[descriptor], 8, u64::from(version))?);
            descriptor_cache.insert(descriptor, di);
            di
        };

        let mut updated = Vec::with_capacity(sraw.len());
        let mut ord = 0usize;
        for f in pb_fields(sraw)? {
            if f.number == 3 {
                if ord == root {
                    updated.extend_from_slice(&pb_pack_varint(3, changed_di as u64));
                    ord += 1;
                    continue;
                }
                ord += 1;
            }
            updated.extend_from_slice(f.raw);
        }
        replacements.insert(sidx, updated);

        if weapon_classes.contains(cls) {
            let mut path_by_name = HashMap::<&str, Vec<i32>>::new();
            for (i, &n) in new_names.iter().enumerate() {
                path_by_name.insert(n, vec![root as i32, (old_fields.len() + i) as i32]);
            }
            class_paths.insert(
                cls.clone(),
                ExtendedWeaponClassPaths {
                    animation_algorithm: path_by_name
                        .remove(WEAPON_FOLLOWER_NAMES[0])
                        .context("missing animation algorithm path")?,
                    secondary_skeleton_master_count: path_by_name
                        .remove(WEAPON_FOLLOWER_NAMES[1])
                        .context("missing master count path")?,
                    bodygroup_choices: path_by_name
                        .remove(BODYGROUPS_FIELD)
                        .context("missing bodygroup choices path")?,
                },
            );
        }
    }

    let first_weapon = *replacements.keys().next().context("no weapon classes to extend")?;
    ensure!(
        old_idx < first_weapon && descriptor_cache.len() == 1,
        "shared old weapon body@0 and later first weapon required"
    );
    for raw in &schema.serializers[old_idx + 1..first_weapon] {
        for fi in FlatSchema::ser_field_indices(raw)? {
            if let Some(ref_sym) = pb_opt_varint(&schema.descriptors[fi], 7)? {
                ensure!(
                    schema.symbols[ref_sym as usize] != TARGET_BODY,
                    "intervening serializer references {TARGET_BODY} before first weapon"
                );
            }
        }
    }

    let mut out = Vec::with_capacity(flat.len() + 512);
    let mut ord = 0usize;
    for f in pb_fields(flat)? {
        if f.number == 1 {
            if ord == old_idx {
                out.extend_from_slice(&pb_pack_bytes(1, &new_body));
                ord += 1;
                continue;
            }
            let restore_old = ord == first_weapon;
            if let Some(rep) = replacements.get(&ord) {
                out.extend_from_slice(&pb_pack_bytes(1, rep));
            } else {
                out.extend_from_slice(f.raw);
            }
            if restore_old {
                out.extend_from_slice(&pb_pack_bytes(1, old_ser));
            }
            ord += 1;
            continue;
        }
        out.extend_from_slice(f.raw);
    }
    for d in extra_descs {
        out.extend_from_slice(&pb_pack_bytes(3, &d));
    }
    Ok((out, class_paths))
}

fn filter_wanted_paths(
    class_name: &str,
    rows: &[(String, Vec<i32>)],
    wanted: &[&str],
) -> Result<BTreeMap<String, Vec<i32>>> {
    let mut result = BTreeMap::new();
    for &name in wanted {
        let mut matched: BTreeSet<Vec<i32>> = BTreeSet::new();
        for (full_name, path) in rows {
            if full_name == name || full_name.ends_with(&format!(".{name}")) {
                matched.insert(path.clone());
            }
        }
        ensure!(matched.len() <= 1, "ambiguous field path {class_name}.{name}");
        if let Some(p) = matched.into_iter().next() {
            result.insert(name.to_owned(), p);
        }
    }
    Ok(result)
}

/// Resolve field paths on `class_name` from an existing `BoundaryBuilder` matching `.<leaf>` (or exact leaf).
pub fn resolve_class_field_paths_from_builder(
    builder: &crate::boundary::BoundaryBuilder,
    class_name: &str,
    wanted: &[&str],
) -> Result<BTreeMap<String, Vec<i32>>> {
    let rows = builder.class_field_paths(class_name)?;
    filter_wanted_paths(class_name, &rows, wanted)
}

/// Batch-resolve field paths across multiple classes from an existing `BoundaryBuilder`.
pub fn resolve_classes_field_paths_batch_from_builder(
    builder: &crate::boundary::BoundaryBuilder,
    class_names: &[&str],
    wanted: &[&str],
) -> Result<BTreeMap<String, BTreeMap<String, Vec<i32>>>> {
    let raw = builder.class_field_paths_batch(class_names)?;
    let mut out = BTreeMap::new();
    for (cls, rows) in raw {
        out.insert(cls.clone(), filter_wanted_paths(&cls, &rows, wanted)?);
    }
    Ok(out)
}

/// Resolve field paths on `class_name` from `BoundaryBuilder` matching `.<leaf>` (or exact leaf).
pub fn resolve_class_field_paths(
    demo: &[u8],
    class_name: &str,
    wanted: &[&str],
) -> Result<BTreeMap<String, Vec<i32>>> {
    let builder = crate::boundary::BoundaryBuilder::new_schema_only(demo)?;
    resolve_class_field_paths_from_builder(&builder, class_name, wanted)
}

/// Batch-resolve field paths across multiple classes constructing `BoundaryBuilder` once.
pub fn resolve_classes_field_paths_batch(
    demo: &[u8],
    class_names: &[&str],
    wanted: &[&str],
) -> Result<BTreeMap<String, BTreeMap<String, Vec<i32>>>> {
    let builder = crate::boundary::BoundaryBuilder::new_schema_only(demo)?;
    resolve_classes_field_paths_batch_from_builder(&builder, class_names, wanted)
}

/// Resolve all serializer paths using `BoundaryBuilder` directly (including `<vector>` for `m_nBodyGroupChoices` on body).
pub fn bodygroup_vector_paths(
    flat: &[u8],
    weapon_classes: &[String],
) -> Result<BTreeMap<String, Vec<i32>>> {
    let schema = FlatSchema::unpack(flat)?;
    let mut out = BTreeMap::new();
    for cls in weapon_classes {
        let &widx = schema
            .named
            .get(&(cls.clone(), 0))
            .with_context(|| format!("missing {cls}@0"))?;
        let wfields = FlatSchema::ser_field_indices(&schema.serializers[widx])?;
        let mut body_refs = Vec::new();
        for (pos, &fi) in wfields.iter().enumerate() {
            if schema.desc_name(fi)? == "CBodyComponent" {
                body_refs.push((pos, fi));
            }
        }
        ensure!(body_refs.len() == 1, "expected 1 CBodyComponent on {cls}");
        let (root, body_fi) = body_refs[0];
        let body_desc = &schema.descriptors[body_fi];
        let body_sym = &schema.symbols[pb_one_varint(body_desc, 7)? as usize];
        ensure!(body_sym == TARGET_BODY, "unsupported body on {cls}: {body_sym}");
        let ver = pb_opt_varint(body_desc, 8)?.unwrap_or(0) as u32;
        let &bidx = schema
            .named
            .get(&(body_sym.clone(), ver))
            .with_context(|| format!("missing {body_sym}@{ver}"))?;
        let bfields = FlatSchema::ser_field_indices(&schema.serializers[bidx])?;
        let choices: Vec<(usize, usize)> = bfields
            .iter()
            .enumerate()
            .filter_map(|(pos, &fi)| {
                (schema.desc_name(fi).ok() == Some(BODYGROUPS_FIELD)).then_some((pos, fi))
            })
            .collect();
        if let Some((cpos, cfi)) = choices.first().copied() {
            ensure!(
                choices.len() == 1 && schema.desc_type(cfi)? == "CNetworkUtlVectorBase< int32 >",
                "unexpected bodygroup field on {cls}"
            );
            out.insert(cls.clone(), vec![root as i32, cpos as i32]);
        }
    }
    Ok(out)
}

fn serializer_collect_leaf_names<'a>(
    schema: &'a FlatSchema,
    ser_idx: usize,
    visited: &mut HashSet<usize>,
    names: &mut HashSet<&'a str>,
) -> Result<()> {
    if !visited.insert(ser_idx) {
        return Ok(());
    }
    for fi in FlatSchema::ser_field_indices(&schema.serializers[ser_idx])? {
        names.insert(schema.desc_name(fi)?);
        let raw = &schema.descriptors[fi];
        if let Some(ref_sym) = pb_opt_varint(raw, 7)? {
            let ref_ver = pb_opt_varint(raw, 8)?.unwrap_or(0) as u32;
            let ref_name = schema
                .symbols
                .get(ref_sym as usize)
                .context("nested serializer symbol out of range")?;
            if let Some(&nested_idx) = schema.named.get(&(ref_name.clone(), ref_ver)) {
                serializer_collect_leaf_names(schema, nested_idx, visited, names)?;
            }
        }
    }
    Ok(())
}

/// Fast weapon class discovery operating directly on flattened schema bytes without
/// constructing a full `DemoIndex` or `BoundaryBuilder`.
pub fn discover_weapon_classes_from_flat(flat: &[u8]) -> Result<Vec<String>> {
    let schema = FlatSchema::unpack(flat)?;
    let asset_fields = [
        "m_iItemDefinitionIndex",
        "m_hModel",
        "m_nFallbackPaintKit",
        "m_MeshGroupMask",
    ];
    let mut valid = Vec::new();
    for ((cls_name, ver), &sidx) in &schema.named {
        if *ver != 0 || !WEAPON_CLASS_PREFIXES.iter().any(|p| cls_name.starts_with(p)) {
            continue;
        }
        let body_refs: Vec<usize> = FlatSchema::ser_field_indices(&schema.serializers[sidx])?
            .into_iter()
            .filter(|&fi| schema.desc_name(fi).ok() == Some("CBodyComponent"))
            .collect();
        if body_refs.len() != 1 {
            continue;
        }
        let ref_sym = pb_one_varint(&schema.descriptors[body_refs[0]], 7)? as usize;
        if schema.symbols[ref_sym] != TARGET_BODY {
            continue;
        }
        let mut visited = HashSet::new();
        let mut names = HashSet::new();
        serializer_collect_leaf_names(&schema, sidx, &mut visited, &mut names)?;
        if asset_fields.iter().all(|f| names.contains(*f)) {
            valid.push(cls_name.clone());
        }
    }
    Ok(valid)
}

pub fn discover_weapon_classes(demo: &[u8]) -> Result<Vec<String>> {
    let flat = extract_sendtable(demo)?;
    discover_weapon_classes_from_flat(&flat)
}

#[cfg(test)]
mod tests {
    use super::*;

    struct TestSchemaBuilder {
        symbols: Vec<String>,
        sym_map: HashMap<String, usize>,
        descriptors: Vec<Vec<u8>>,
        serializers: Vec<Vec<u8>>,
    }

    impl TestSchemaBuilder {
        fn new() -> Self {
            Self {
                symbols: Vec::new(),
                sym_map: HashMap::new(),
                descriptors: Vec::new(),
                serializers: Vec::new(),
            }
        }

        fn sym(&mut self, name: &str) -> usize {
            if let Some(&idx) = self.sym_map.get(name) {
                return idx;
            }
            let idx = self.symbols.len();
            self.symbols.push(name.to_owned());
            self.sym_map.insert(name.to_owned(), idx);
            idx
        }

        fn desc(&mut self, ty: &str, name: &str, send_node: Option<&str>) -> usize {
            let ty_i = self.sym(ty);
            let name_i = self.sym(name);
            let mut raw = Vec::new();
            raw.extend_from_slice(&pb_pack_varint(1, ty_i as u64));
            raw.extend_from_slice(&pb_pack_varint(2, name_i as u64));
            if let Some(sn) = send_node {
                let sn_i = self.sym(sn);
                raw.extend_from_slice(&pb_pack_varint(9, sn_i as u64));
            }
            let idx = self.descriptors.len();
            self.descriptors.push(raw);
            idx
        }

        fn ser(&mut self, name: &str, ver: u32, field_indices: &[usize]) -> usize {
            let name_i = self.sym(name);
            let mut raw = Vec::new();
            raw.extend_from_slice(&pb_pack_varint(1, name_i as u64));
            if ver != 0 {
                raw.extend_from_slice(&pb_pack_varint(2, u64::from(ver)));
            }
            for &fi in field_indices {
                raw.extend_from_slice(&pb_pack_varint(3, fi as u64));
            }
            let idx = self.serializers.len();
            self.serializers.push(raw);
            idx
        }

        fn build(&self) -> Vec<u8> {
            let mut out = Vec::new();
            for s in &self.serializers {
                out.extend_from_slice(&pb_pack_bytes(1, s));
            }
            for s in &self.symbols {
                out.extend_from_slice(&pb_pack_bytes(2, s.as_bytes()));
            }
            for d in &self.descriptors {
                out.extend_from_slice(&pb_pack_bytes(3, d));
            }
            out
        }
    }

    #[test]
    fn pack_and_unpack_roundtrip_varint() {
        for v in [0u64, 1, 127, 128, 16384, u64::from(u32::MAX)] {
            let enc = encode_varint(v);
            let mut pos = 0usize;
            assert_eq!(read_varint(&enc, &mut pos).unwrap(), v);
            assert_eq!(pos, enc.len());
        }
    }

    #[test]
    fn rename_light_probes_assigns_stable_symbol_indices() {
        let mut b = TestSchemaBuilder::new();
        let legacy_atlas = b.desc("int32", "m_nLightProbeAtlasX", None);
        let legacy_size = b.desc("int32", "m_nLightProbeSizeY", None);
        let namespaced = b.desc("int32", "m_Entity_hLightProbeTexture", None);
        let unqualified = b.desc("int32", "m_hLightProbeTexture", None);
        b.ser("CEnvLightProbeVolume", 0, &[legacy_atlas, legacy_size, namespaced, unqualified]);
        let original = b.build();
        let original_symbols = FlatSchema::unpack(&original).unwrap().symbols.len();

        for _ in 0..8 {
            let patched = rename_light_probes(&original).unwrap();
            let schema = FlatSchema::unpack(&patched).unwrap();
            assert_eq!(
                &schema.symbols[original_symbols..],
                [
                    "m_Entity_hLightProbeTexture_AmbientCube",
                    "m_Entity_nLightProbeAtlasX",
                    "m_Entity_nLightProbeSizeY",
                ]
            );
            assert_eq!(schema.desc_name(legacy_atlas).unwrap(), "m_Entity_nLightProbeAtlasX");
            assert_eq!(schema.desc_name(legacy_size).unwrap(), "m_Entity_nLightProbeSizeY");
            assert_eq!(schema.desc_name(namespaced).unwrap(), schema.desc_name(unqualified).unwrap());
        }
    }

    #[test]
    fn rename_legacy_schema_symbols_rewrites_stringable_and_indirect_light() {
        let mut b = TestSchemaBuilder::new();
        let d_indirect = b.desc("int32", "m_nIndirectLight", None);
        let d_str_idx = b.desc("uint32", "m_nameStringableIndex", None);
        b.ser("CLightComponent", 0, &[d_indirect]);
        b.ser("OtherSharedUser", 0, &[d_indirect, d_str_idx]);

        let patched = rename_legacy_schema_symbols(&b.build()).unwrap();
        let schema = FlatSchema::unpack(&patched).unwrap();

        let lc_id = schema.named[&("CLightComponent".to_owned(), 0)];
        let lc_fields = FlatSchema::ser_field_indices(&schema.serializers[lc_id]).unwrap();
        assert_eq!(schema.desc_name(lc_fields[0]).unwrap(), "m_nBounceLight");

        let other_id = schema.named[&("OtherSharedUser".to_owned(), 0)];
        let other_fields = FlatSchema::ser_field_indices(&schema.serializers[other_id]).unwrap();
        assert_eq!(schema.desc_name(other_fields[0]).unwrap(), "m_nIndirectLight");
        assert_eq!(schema.desc_name(other_fields[1]).unwrap(), "m_nameStringTableIndex");
    }

    #[test]
    fn graft_movement_and_pawn_compat_fields_add_missing_fields() {
        let mut old_b = TestSchemaBuilder::new();
        let old_mv_base = old_b.desc("bool", "m_bExistingMove", None);
        let old_pawn_base = old_b.desc("int32", "m_iHealth", None);
        old_b.ser(MOVEMENT_SERIALIZER, 0, &[old_mv_base]);
        old_b.ser("CCSPlayerPawn", 0, &[old_pawn_base]);

        let mut tgt_b = TestSchemaBuilder::new();
        let t_mv0 = tgt_b.desc("bool", "m_bExistingMove", None);
        let t_rg = tgt_b.desc("bool", RENDER_GATE_FIELD, None);
        let t_dr = tgt_b.desc("float32", "m_flDuckRootOffset", None);
        let t_dv = tgt_b.desc("float32", "m_flDuckViewOffset", None);
        let t_bp = tgt_b.desc("float32", "m_flBombPlantViewOffset", None);
        tgt_b.ser(MOVEMENT_SERIALIZER, 0, &[t_mv0, t_rg, t_dr, t_dv, t_bp]);

        let t_p0 = tgt_b.desc("int32", "m_iHealth", None);
        let t_dc = tgt_b.desc("CHandle< CCSPlayerController >", "m_hDefaultController", None);
        let t_rcs = tgt_b.desc("bool", "m_bRagdollClientSide", None);
        tgt_b.ser("CCSPlayerPawn", 0, &[t_p0, t_dc, t_rcs]);

        let tgt_flat = tgt_b.build();
        let flat = graft_movement_fields(&old_b.build(), &tgt_flat).unwrap();
        let flat = graft_pawn_compat_fields(&flat, &tgt_flat).unwrap();
        let schema = FlatSchema::unpack(&flat).unwrap();

        let mv_names: Vec<&str> =
            FlatSchema::ser_field_indices(&schema.serializers[schema.named[&(MOVEMENT_SERIALIZER.to_owned(), 0)]])
                .unwrap()
                .into_iter()
                .map(|fi| schema.desc_name(fi).unwrap())
                .collect();
        assert_eq!(
            mv_names,
            vec![
                "m_bExistingMove",
                RENDER_GATE_FIELD,
                "m_flDuckRootOffset",
                "m_flDuckViewOffset",
                "m_flBombPlantViewOffset",
            ]
        );

        let pawn_names: Vec<&str> =
            FlatSchema::ser_field_indices(&schema.serializers[schema.named[&("CCSPlayerPawn".to_owned(), 0)]])
                .unwrap()
                .into_iter()
                .map(|fi| schema.desc_name(fi).unwrap())
                .collect();
        assert_eq!(
            pawn_names,
            vec!["m_iHealth", "m_hDefaultController", "m_bRagdollClientSide"]
        );
    }

    #[test]
    fn graft_weapon_timing_returns_unchanged_when_already_present() {
        let mut old_b = TestSchemaBuilder::new();
        let d_wt = old_b.desc(WEAPON_TIMING_TYPE, WEAPON_TIMING_FIELD, None);
        old_b.ser("CCSPlayer_WeaponServices", 0, &[d_wt]);
        let old_flat = old_b.build();

        let mut cur_b = TestSchemaBuilder::new();
        let cur_other = cur_b.desc("int32", "m_otherField", None);
        cur_b.ser("CCSPlayer_WeaponServices", 0, &[cur_other]);
        let cur_flat = cur_b.build();

        assert_eq!(graft_weapon_timing(&old_flat, &cur_flat).unwrap(), old_flat);
    }

    #[test]
    fn resolve_pawn_velocity_paths_finds_send_node_axes() {
        let mut b = TestSchemaBuilder::new();
        let d_origin_x = b.desc("CNetworkedQuantizedFloat", "m_vecX", Some("CBodyComponent"));
        let d_vx = b.desc("CNetworkedQuantizedFloat", "m_vecX", Some("m_vecVelocity"));
        let d_vy = b.desc("CNetworkedQuantizedFloat", "m_vecY", Some("m_vecVelocity"));
        let d_vz = b.desc("CNetworkedQuantizedFloat", "m_vecZ", Some("m_vecVelocity"));
        b.ser("CCSPlayerPawn", 0, &[d_origin_x, d_vx, d_vy, d_vz]);

        assert_eq!(
            resolve_pawn_velocity_paths(&b.build()).unwrap(),
            Some([vec![1], vec![2], vec![3]])
        );
    }
}
