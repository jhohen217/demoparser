//! Collection buffer for RAM-based batch processing
//!
//! This module provides a thread-safe in-memory buffer for storing KillCollections
//! during batch processing. Collections are stored in RAM, updated with tickbytick
//! data, and then written to DuckDB in a single transaction at batch completion.

use dashmap::DashMap;
use interface::models::collection::KillCollection;
use std::collections::HashMap;

/// Type alias for collection key: (collection_type, folder, demo_name, round)
pub type CollectionKey = (String, String, String, u32);

/// Thread-safe buffer for storing collections during batch processing
pub struct CollectionBuffer {
    /// Key: (collection_type, folder, demo_name, round)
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
        // Try to find the collection by collection_num
        // We need to search because we don't have the round number in the update call
        let mut found = false;

        for mut entry in self.collections.iter_mut() {
            let (key_type, key_folder, key_demo, _key_round) = &entry.key();

            if key_type == collection_type
                && key_folder == folder
                && key_demo.trim_end_matches(".dem") == demo_name.trim_end_matches(".dem")
                && entry.value().collection.collection_num == collection_num as i32
            {
                // Update the collection with tickbytick data
                let buffered = entry.value_mut();
                buffered.collection.parsed = 1; // TickData
                buffered.collection.util_thrown = util_thrown.to_string();
                buffered.collection.hits = hits;
                buffered.collection.misses = misses;
                buffered.collection.hit_rate = hit_rate;

                // Store traj_mode and weapons_formatted if needed
                // These might need to be added to KillCollection struct if not present

                buffered.tickbytick_complete = true;
                found = true;
                break;
            }
        }

        found
    }

    /// Get all collections grouped by (collection_type, folder)
    /// Returns a HashMap mapping (type, folder) to a vector of collections
    pub fn get_grouped_collections(&self) -> HashMap<(String, String), Vec<KillCollection>> {
        let mut grouped: HashMap<(String, String), Vec<KillCollection>> = HashMap::new();

        for entry in self.collections.iter() {
            let (collection_type, folder, _demo_name, _round) = entry.key();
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
            collection.demo_name.clone(),
            collection.round as u32,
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

    fn create_test_collection(demo_name: &str, round: u32, collection_num: u32) -> KillCollection {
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
