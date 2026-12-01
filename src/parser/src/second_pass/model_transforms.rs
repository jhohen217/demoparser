//! Captures the networked model-root placement inputs for each player-pawn lifetime.
//!
//! This remains separate from AG2 recipe bytes: root placement is applied to the rendered
//! model node and is required even when a pawn has no successful animation recipe.

use crate::first_pass::sendtables::Field;
use crate::second_pass::path_ops::FieldPath;
use crate::second_pass::variants::Variant;
use std::collections::BTreeMap;

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct ModelTransformSnapshot {
    pub tick: i32,
    pub entity_id: u32,
    pub entity_serial: u32,
    pub reset_serial: u32,
    pub root_offset: [f32; 3],
    /// Source pitch, yaw, roll in degrees from CBodyComponentBaseAnimGraph.m_angRotation.
    pub body_angles: [f32; 3],
}

#[derive(Debug, Default, Clone)]
struct TransformState {
    entity_serial: u32,
    root_offset: [Option<f32>; 3],
    body_angles: Option<[f32; 3]>,
    reset_serial: Option<u32>,
}

#[derive(Debug, Default)]
pub struct ModelTransformCapture {
    disabled: bool,
    active: BTreeMap<u32, TransformState>,
    rows: BTreeMap<(i32, u32, u32), ModelTransformSnapshot>,
}

impl ModelTransformCapture {
    pub fn new(enabled: bool) -> Self {
        Self {
            disabled: !enabled,
            ..Self::default()
        }
    }

    pub fn is_enabled(&self) -> bool {
        !self.disabled
    }

    pub fn tracks_class(class_name: &str) -> bool {
        is_player_pawn(class_name)
    }

    pub fn tracks_field(field: &Field) -> bool {
        let Some(name) = field_name(field) else {
            return false;
        };
        let Some(short) = model_component_property(name) else {
            return false;
        };
        matches!(
            short,
            "m_flRootBoneOffset_x"
                | "m_flRootBoneOffset_y"
                | "m_flRootBoneOffset_z"
                | "m_nRootBoneOffsetResetSerialNumber"
                | "m_angRotation"
        )
    }

    pub fn begin(&mut self, entity_id: i32, serial: u32, class_name: &str) {
        if self.disabled {
            return;
        }
        let Some(id) = u32::try_from(entity_id).ok() else { return };
        if !is_player_pawn(class_name) {
            return;
        }
        self.active.insert(
            id,
            TransformState {
                entity_serial: serial,
                ..TransformState::default()
            },
        );
    }

    pub fn end(&mut self, entity_id: i32, serial: u32, tick: i32) {
        let Some(id) = u32::try_from(entity_id).ok() else {
            return;
        };
        if self.active.get(&id).is_some_and(|state| state.entity_serial == serial) {
            self.capture_snapshot(id, tick);
            self.active.remove(&id);
        }
    }

    pub fn observe(&mut self, entity_id: i32, serial: u32, class_name: &str, tick: i32, field: &Field, _path: &FieldPath, value: &Variant) {
        if !is_player_pawn(class_name) {
            return;
        }
        let Some(id) = u32::try_from(entity_id).ok() else {
            return;
        };
        let Some(state) = self.active.get_mut(&id) else {
            return;
        };
        if state.entity_serial != serial {
            return;
        }
        let Some(name) = field_name(field) else {
            return;
        };
        let Some(short) = model_component_property(name) else {
            return;
        };
        match short {
            "m_flRootBoneOffset_x" => state.root_offset[0] = as_f32(value),
            "m_flRootBoneOffset_y" => state.root_offset[1] = as_f32(value),
            "m_flRootBoneOffset_z" => state.root_offset[2] = as_f32(value),
            "m_nRootBoneOffsetResetSerialNumber" => state.reset_serial = as_u32(value),
            "m_angRotation" => state.body_angles = as_vecxyz(value),
            _ => return,
        }
        self.capture_snapshot(id, tick);
    }

    /// Emit the latest complete network state at each source tick. Omitted delta fields carry
    /// forward; this preserves exact state while giving the viewer smooth fractional samples.
    pub fn flush_tick(&mut self, tick: i32) {
        let ids: Vec<u32> = self.active.keys().copied().collect();
        for id in ids {
            self.capture_snapshot(id, tick);
        }
    }

    pub fn finish(mut self, tick: i32) -> Vec<ModelTransformSnapshot> {
        self.flush_tick(tick);
        self.rows.into_values().collect()
    }

    fn capture_snapshot(&mut self, id: u32, tick: i32) {
        let Some(state) = self.active.get(&id) else {
            return;
        };
        let serial = state.entity_serial;
        let row = match (
            state.root_offset[0],
            state.root_offset[1],
            state.root_offset[2],
            state.body_angles,
            state.reset_serial,
        ) {
            (Some(x), Some(y), Some(z), Some(body_angles), Some(reset_serial)) if [x, y, z].into_iter().chain(body_angles).all(f32::is_finite) => {
                Some(ModelTransformSnapshot {
                    tick,
                    entity_id: id,
                    entity_serial: serial,
                    reset_serial,
                    root_offset: [x, y, z],
                    body_angles,
                })
            }
            _ => None,
        };
        if let Some(row) = row {
            self.rows.insert((tick, id, serial), row);
        } else {
            // If a later partial update invalidates a complete same-tick sample, do not leave
            // the earlier row as though it represented the final state at this tick.
            self.rows.remove(&(tick, id, serial));
        }
    }
}

fn is_player_pawn(class_name: &str) -> bool {
    class_name.contains("PlayerPawn") || class_name.contains("Player pawn")
}

fn model_component_property(full_name: &str) -> Option<&str> {
    let (component, property) = full_name.rsplit_once('.')?;
    (component.rsplit('.').next()? == "CBodyComponentBaseAnimGraph").then_some(property)
}

fn field_name(field: &Field) -> Option<&str> {
    match field {
        Field::Value(value) => Some(&value.full_name),
        Field::Vector(_) => match field.get_inner(0).ok()? {
            Field::Value(value) => Some(&value.full_name),
            _ => None,
        },
        _ => None,
    }
}

fn as_u32(value: &Variant) -> Option<u32> {
    match value {
        Variant::U32(value) => Some(*value),
        Variant::I32(value) => u32::try_from(*value).ok(),
        Variant::U64(value) => u32::try_from(*value).ok(),
        _ => None,
    }
}

fn as_f32(value: &Variant) -> Option<f32> {
    match value {
        Variant::F32(value) if value.is_finite() => Some(*value),
        _ => None,
    }
}

fn as_vecxyz(value: &Variant) -> Option<[f32; 3]> {
    match value {
        Variant::VecXYZ(value) if value.iter().all(|v| v.is_finite()) => Some(*value),
        _ => None,
    }
}

#[cfg(test)]
mod tests {
    use super::model_component_property;

    #[test]
    fn model_transform_fields_must_belong_to_the_body_component() {
        assert_eq!(
            model_component_property("CCSPlayerPawn.CBodyComponentBaseAnimGraph.m_angRotation"),
            Some("m_angRotation")
        );
        assert_eq!(
            model_component_property("CCSPlayerPawn.CBodyComponentBaseAnimGraph.m_flRootBoneOffset_z"),
            Some("m_flRootBoneOffset_z")
        );
        assert_eq!(model_component_property("CCSPlayerPawn.m_angRotation"), None);
        assert_eq!(
            model_component_property("CCSPlayerPawn.CBodyComponentBaseAnimGraph.CNested.m_angRotation"),
            None
        );
    }
}
