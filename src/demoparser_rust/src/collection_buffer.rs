//! Collection buffer for RAM-based batch processing
//!
//! This module provides a thread-safe in-memory buffer for storing KillCollections
//! during batch processing. Collections are stored in RAM, updated with tickbytick
//! data, and then written to DuckDB in a single transaction at batch completion.

use dashmap::DashMap;
use interface::models::collection::KillCollection;
use std::collections::HashMap;

/// Type alias for collection key: (collection_type, folder, demo_name, collection_num)
///
/// Keyed on `collection_num`, not `round`. Collections are grouped per (killer, round),
/// so two players can each produce a collection of the same type in the same round - under
/// a round-based key those collide and one is silently dropped on insert. `collection_num`
/// is assigned sequentially across a demo and is unique within it.
///
/// `demo_name` is normalised (see [`normalize_demo_name`]) so callers holding either
/// "foo.dem" or "foo" build the same key.
pub type CollectionKey = (String, String, String, u32);

/// Strip demo extensions so a key is stable regardless of which form the caller holds.
fn normalize_demo_name(demo_name: &str) -> String {
    demo_name
        .trim_end_matches(".gz")
        .trim_end_matches(".zst")
        .trim_end_matches(".dem")
        .to_string()
}

/// Thread-safe buffer for storing collections during batch processing
pub struct CollectionBuffer {
    /// Key: (collection_type, folder, demo_name, collection_num)
    /// Value: BufferedCollection with tickbytick completion status
    collections: DashMap<CollectionKey, BufferedCollection>,
}

/// A buffered collection with metadata about tickbytick processing
#[derive(Clone)]
pub struct BufferedCollection {
    /// The actual kill collection data
    pub collection: KillCollection,
    /// Whether tickbytick data has been successfully added
    pub tickbytick_complete: bool,
}

impl CollectionBuffer {
    /// Create a new empty collection buffer
    pub fn new() -> Self {
        Self {
            collections: DashMap::new(),
        }
    }

    /// Add a collection to the buffer
    /// If a collection with the same key exists, it will be replaced
    pub fn add_collection(&self, collection: KillCollection) {
        let key = Self::make_key(&collection);
        let buffered = BufferedCollection {
            collection,
            tickbytick_complete: false,
        };
        self.collections.insert(key, buffered);
    }

    /// Add multiple collections to the buffer
    pub fn add_collections(&self, collections: Vec<KillCollection>) {
        for collection in collections {
            self.add_collection(collection);
        }
    }

    /// Update a collection with tickbytick data
    /// Returns true if the collection was found and updated, false otherwise
    #[allow(clippy::too_many_arguments)]
    pub fn update_with_tickbytick(
        &self,
        collection_type: &str,
        folder: &str,
        demo_name: &str,
        collection_num: u32,
        util_thrown: &str,
        traj_mode: u8,
        hits: u32,
        misses: u32,
        hit_rate: f32,
        weapons_formatted: &str,
    ) -> bool {
        let key = (
            collection_type.to_string(),
            folder.to_string(),
            normalize_demo_name(demo_name),
            collection_num,
        );

        match self.collections.get_mut(&key) {
            Some(mut entry) => {
                let buffered = entry.value_mut();
                buffered.collection.parsed = 1; // TickData
                buffered.collection.util_thrown = util_thrown.to_string();
                buffered.collection.hits = hits;
                buffered.collection.misses = misses;
                buffered.collection.hit_rate = hit_rate;
                buffered.collection.grenade_traj = traj_mode as u32;
                buffered.collection.weapons_damaged_hits_formatted = weapons_formatted.to_string();
                buffered.tickbytick_complete = true;
                true
            }
            None => false,
        }
    }

    /// Get all collections grouped by (collection_type, folder)
    /// Returns a HashMap mapping (type, folder) to a vector of collections
    pub fn get_grouped_collections(&self) -> HashMap<(String, String), Vec<KillCollection>> {
        let mut grouped: HashMap<(String, String), Vec<KillCollection>> = HashMap::new();

        for entry in self.collections.iter() {
            let (collection_type, folder, _demo_name, _collection_num) = entry.key();
            let buffered = entry.value();

            let key = (collection_type.clone(), folder.clone());
            grouped
                .entry(key)
                .or_insert_with(Vec::new)
                .push(buffered.collection.clone());
        }

        grouped
    }

    /// Get the total number of collections in the buffer
    pub fn len(&self) -> usize {
        self.collections.len()
    }

    /// Check if the buffer is empty
    pub fn is_empty(&self) -> bool {
        self.collections.is_empty()
    }

    /// Clear all collections from the buffer
    pub fn clear(&self) {
        self.collections.clear();
    }

    /// Get statistics about tickbytick completion
    pub fn get_completion_stats(&self) -> (usize, usize) {
        let total = self.collections.len();
        let completed = self
            .collections
            .iter()
            .filter(|entry| entry.value().tickbytick_complete)
            .count();
        (completed, total)
    }

    /// Helper function to create a collection key
    fn make_key(collection: &KillCollection) -> CollectionKey {
        (
            collection.collection_type.clone(),
            collection.folder.clone(),
            normalize_demo_name(&collection.demo_name),
            collection.collection_num as u32,
        )
    }
}

impl Default for CollectionBuffer {
    fn default() -> Self {
        Self::new()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn create_test_collection(demo_name: &str, round: i32, collection_num: i32) -> KillCollection {
        KillCollection {
            collection_type: "ACE".to_string(),
            folder: "test".to_string(),
            demo_name: demo_name.to_string(),
            round,
            collection_num,
            parsed: 0,
            util_thrown: String::new(),
            hits: 0,
            misses: 0,
            hit_rate: 0.0,
            ..Default::default()
        }
    }

    #[test]
    fn test_add_and_retrieve() {
        let buffer = CollectionBuffer::new();
        let collection = create_test_collection("demo1.dem", 5, 1);

        buffer.add_collection(collection.clone());
        assert_eq!(buffer.len(), 1);

        let grouped = buffer.get_grouped_collections();
        assert_eq!(grouped.len(), 1);
    }

    #[test]
    fn test_update_with_tickbytick() {
        let buffer = CollectionBuffer::new();
        let collection = create_test_collection("demo1.dem", 5, 1);

        buffer.add_collection(collection);

        let updated = buffer.update_with_tickbytick(
            "ACE",
            "test",
            "demo1",
            1,
            "[util]",
            1,
            10,
            2,
            0.833,
            "[ak47(5)]",
        );

        assert!(updated);

        let (completed, total) = buffer.get_completion_stats();
        assert_eq!(completed, 1);
        assert_eq!(total, 1);
    }

    /// `traj_mode` and `weapons_formatted` were accepted and then thrown away, which is why
    /// every row in the database reported GrenadeTraj = 0 regardless of configuration.
    #[test]
    fn tickbytick_update_persists_traj_mode_and_weapons() {
        let buffer = CollectionBuffer::new();
        buffer.add_collection(create_test_collection("demo1.dem", 5, 1));

        assert!(buffer.update_with_tickbytick(
            "ACE",
            "test",
            "demo1",
            1,
            "[util]",
            2,
            10,
            2,
            0.833,
            "[ak47(5) - glock(2)]",
        ));

        let stored = buffer
            .get_grouped_collections()
            .remove(&("ACE".to_string(), "test".to_string()))
            .unwrap()
            .remove(0);

        assert_eq!(stored.grenade_traj, 2);
        assert_eq!(stored.weapons_damaged_hits_formatted, "[ak47(5) - glock(2)]");
        assert_eq!(stored.util_thrown, "[util]");
        assert_eq!(stored.parsed, 1);
    }

    /// Two players can each produce a collection of the same type in the same round.
    /// The key used to be (type, folder, demo, round), so the second insert evicted the
    /// first and one collection vanished from the batch.
    #[test]
    fn same_type_and_round_for_different_killers_do_not_collide() {
        let buffer = CollectionBuffer::new();

        let mut first = create_test_collection("demo1.dem", 5, 1);
        first.killer_steamid = "76561198000000001".to_string();
        let mut second = create_test_collection("demo1.dem", 5, 2);
        second.killer_steamid = "76561198000000002".to_string();

        buffer.add_collection(first);
        buffer.add_collection(second);

        assert_eq!(buffer.len(), 2, "both collections must survive");
    }

    /// The key normalises the demo name, so callers holding "foo.dem" and callers holding
    /// "foo" address the same entry.
    #[test]
    fn demo_name_extension_does_not_affect_lookup() {
        let buffer = CollectionBuffer::new();
        buffer.add_collection(create_test_collection("demo1.dem", 5, 1));

        assert!(buffer.update_with_tickbytick(
            "ACE", "test", "demo1.dem", 1, "", 0, 0, 0, 0.0, "",
        ));
    }

    #[test]
    fn test_clear() {
        let buffer = CollectionBuffer::new();
        buffer.add_collection(create_test_collection("demo1.dem", 5, 1));
        buffer.add_collection(create_test_collection("demo2.dem", 3, 2));

        assert_eq!(buffer.len(), 2);
        buffer.clear();
        assert_eq!(buffer.len(), 0);
    }
}
