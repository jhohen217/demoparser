import os
import sys
import csv
import configparser
import threading
import tempfile
import time
from datetime import timedelta
from collections import defaultdict
from typing import Dict, List, Set, Tuple

# Create a dictionary of locks for each master CSV file
# This ensures only one thread can update a specific master CSV at a time
master_csv_locks = {}
master_csv_locks_lock = threading.Lock()

def get_master_csv_lock(master_csv_path: str) -> threading.Lock:
    """
    Get a lock for a specific master CSV file.
    Creates a new lock if one doesn't exist.
    
    Args:
        master_csv_path (str): Path to the master CSV file
        
    Returns:
        threading.Lock: Lock for the master CSV file
    """
    with master_csv_locks_lock:
        if master_csv_path not in master_csv_locks:
            master_csv_locks[master_csv_path] = threading.Lock()
        return master_csv_locks[master_csv_path]

def load_config() -> configparser.ConfigParser:
    """
    Load configuration using the config_cache.
    
    Returns:
        configparser.ConfigParser: Configuration object
    """
    try:
        from interface.utils.config_cache import get_config
        return get_config()
    except ImportError:
        # Fallback if config_cache can't be imported
        config = configparser.ConfigParser()
        config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "config.ini")
        if os.path.exists(config_path):
            config.read(config_path)
        return config

def get_logger(name):
    """
    Simple logger function for when the regular logger can't be imported
    """
    import logging
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter('%(asctime)s [%(levelname)s] %(message)s')
        handler.setFormatter(formatter)
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
    return logger

# Create a logger
logger = get_logger("collection_master_writer")

def read_kill_collections(csv_path: str) -> Tuple[str, Dict[str, List[Dict[str, str]]]]:
    collections_by_type = defaultdict(list)
    month = None

    with open(csv_path, 'r', newline='', encoding='utf-8') as f:
        reader = csv.reader(f)
        in_kill_collections_section = False
        header = None

        for row in reader:
            if not row:
                continue

            if row[0] == '[KILL_COLLECTIONS]':
                in_kill_collections_section = True
                continue

            if in_kill_collections_section:
                if header is None:
                    header = row
                    continue

                if row[0].startswith('['):  # Next section encountered
                    break

                collection = dict(zip(header, row))
                if month is None and 'Month' in collection:
                    month = collection['Month']
                # Assuming there's a 'Type' field in each collection
                collection_type = collection.get('Type', 'Unknown')
                collections_by_type[collection_type].append(collection)

    return month, collections_by_type

def get_existing_entries(master_csv_path: str) -> Dict[Tuple[str, str, str], Dict[str, str]]:
    """
    Get existing entries from the master CSV file.
    
    Returns a dictionary mapping (SteamID, DemoName, Round) tuples to their full row data.
    """
    existing_entries = {}

    if not os.path.exists(master_csv_path):
        return existing_entries

    with open(master_csv_path, 'r', newline='', encoding='utf-8') as f:
        reader = csv.reader(f)
        in_kill_collections_section = False
        header = None

        for row in reader:
            if not row:
                continue

            if row[0] == '[KILL_COLLECTIONS]':
                in_kill_collections_section = True
                continue

            if in_kill_collections_section:
                if header is None:
                    header = row
                    continue

                if len(row) >= 3:
                    try:
                        steamid_idx = header.index('SteamID')
                        demoname_idx = header.index('DemoName')
                        round_idx = header.index('Round')
                        if len(row) > max(steamid_idx, demoname_idx, round_idx):
                            # Create a key tuple
                            key = (row[steamid_idx], row[demoname_idx], row[round_idx])
                            # Store the full row data as a dictionary
                            row_data = dict(zip(header, row))
                            existing_entries[key] = row_data
                    except ValueError:
                        pass

    return existing_entries

def csv_row_to_string(row):
    return ','.join(str(item) for item in row)

def update_manifest_info(master_csv_path: str, month: str, collection_type: str, new_demo: str, new_collections: int, 
                         new_collections_data: List[Dict[str, str]]) -> None:
    # Get the lock for this master CSV file
    lock = get_master_csv_lock(master_csv_path)
    
    # Acquire the lock before updating the file
    with lock:
        logger.debug(f"Acquired lock for updating manifest info in {master_csv_path}")
        
        # Ensure the directory exists
        os.makedirs(os.path.dirname(master_csv_path), exist_ok=True)
        new_steamids = set()
        new_maps = defaultdict(int)
        new_weapons = defaultdict(int)
        new_exclusive_weapons = defaultdict(int)

        for collection in new_collections_data:
            new_steamids.add(collection['SteamID'])
            new_maps[collection['MapName']] += 1

            weapons_str = collection['Weapons'].strip('[]')
            if weapons_str:
                weapons = weapons_str.split(';')
                for weapon in weapons:
                    new_weapons[weapon] += 1

                # Check if all weapons are the same for exclusive counts
                if len(set(weapons)) == 1 and collection.get('Type', 'Unknown') == collection_type:
                    new_exclusive_weapons[weapons[0]] += 1

        # If the master file does not exist, create it with just the manifest info
        if not os.path.exists(master_csv_path):
            with open(master_csv_path, 'w', encoding='utf-8') as f:
                f.write('[MANIFEST_INFO]\n')
                f.write(f'Type,{collection_type}\n')
                f.write(f'Month,{month}\n')
                f.write(f'TotalDemos,1\n')
                f.write(f'TotalCollections,{new_collections}\n')
                f.write(f'UniqueSteamIDs,{len(new_steamids)}\n')
                f.write('\n')
                f.write('[MAP_TOTALS]\n')
                for map_name, count in sorted(new_maps.items()):
                    f.write(f'{map_name},{count}\n')
                f.write('\n')
                f.write('[WEAPON_TOTALS]\n')
                f.write('Weapon,Count,ExclusiveCount\n')
                all_weapons = set(new_weapons.keys()) | set(new_exclusive_weapons.keys())
                for weapon in sorted(all_weapons):
                    count = new_weapons.get(weapon, 0)
                    exclusive_count = new_exclusive_weapons.get(weapon, 0)
                    f.write(f'{weapon},{count},{exclusive_count}\n')
                f.write('\n')
            return

        # Otherwise, read current manifest info
        demos_set = set()
        steamids_set = set()
        total_collections = 0
        map_totals = defaultdict(int)
        weapon_totals = defaultdict(int)
        exclusive_weapon_totals = defaultdict(int)

        with open(master_csv_path, 'r', newline='', encoding='utf-8') as f:
            reader = csv.reader(f)
            rows = list(reader)

            current_section = None
            header = None
            demoname_idx = -1
            steamid_idx = -1

            for row in rows:
                if not row:
                    continue

                if row[0].startswith('['):
                    current_section = row[0]
                    continue

                if current_section == '[MANIFEST_INFO]':
                    if len(row) >= 2 and row[0] == 'TotalCollections':
                        try:
                            total_collections = int(row[1])
                        except (IndexError, ValueError):
                            pass
                elif current_section == '[MAP_TOTALS]':
                    if len(row) >= 2:
                        try:
                            map_totals[row[0]] = int(row[1])
                        except (IndexError, ValueError):
                            pass
                elif current_section == '[WEAPON_TOTALS]':
                    if len(row) >= 3 and row[0] != 'Weapon':
                        try:
                            weapon_totals[row[0]] = int(row[1])
                            exclusive_weapon_totals[row[0]] = int(row[2])
                        except (IndexError, ValueError):
                            pass

                elif current_section == '[KILL_COLLECTIONS]':
                    if header is None:
                        header = row
                        try:
                            demoname_idx = header.index('DemoName')
                            steamid_idx = header.index('SteamID')
                        except ValueError:
                            continue
                    else:
                        if len(row) > max(demoname_idx, steamid_idx):
                            demos_set.add(row[demoname_idx])
                            steamids_set.add(row[steamid_idx])

        demos_set.add(new_demo)
        steamids_set.update(new_steamids)
        total_collections += new_collections

        for map_name, count in new_maps.items():
            map_totals[map_name] += count

        for weapon, count in new_weapons.items():
            weapon_totals[weapon] += count

        for weapon, count in new_exclusive_weapons.items():
            exclusive_weapon_totals[weapon] += count

        # Rewrite the file with updated info
        temp_file_path = master_csv_path + '.temp'
        kill_collections_section_content = []
        in_kc_section_read = False
        kc_section_found_and_copied = False # Flag to ensure only the first KC section is copied

        with open(master_csv_path, 'r', newline='', encoding='utf-8') as f_read_for_rewrite:
            reader_rewrite = csv.reader(f_read_for_rewrite)
            for row_rewrite in reader_rewrite:
                if row_rewrite and row_rewrite[0] == '[KILL_COLLECTIONS]':
                    if not kc_section_found_and_copied: # If this is the first KC marker encountered
                        in_kc_section_read = True
                        kc_section_found_and_copied = True # Mark that we've started copying the first section
                        kill_collections_section_content.append(row_rewrite)
                    # else: it's a subsequent [KILL_COLLECTIONS] marker, ignore it and its content
                elif in_kc_section_read: # Actively copying the first KC section
                    # Check if we've hit another major section marker (e.g., [FOO_BAR])
                    if row_rewrite and row_rewrite[0].startswith('[') and row_rewrite[0] != '[KILL_COLLECTIONS]':
                        in_kc_section_read = False # Stop copying KC content as we've hit a new section
                    else:
                        kill_collections_section_content.append(row_rewrite) # Append header or data rows of the first KC section
        
        with open(temp_file_path, 'w', encoding='utf-8') as f:
            f.write('[MANIFEST_INFO]\n')
            f.write(f'Type,{collection_type}\n')
            f.write(f'Month,{month}\n')
            f.write(f'TotalDemos,{len(demos_set)}\n')
            f.write(f'TotalCollections,{total_collections}\n')
            f.write(f'UniqueSteamIDs,{len(steamids_set)}\n')
            f.write('\n')
            f.write('[MAP_TOTALS]\n')
            for map_name, count in sorted(map_totals.items()):
                f.write(f'{map_name},{count}\n')
            f.write('\n')
            f.write('[WEAPON_TOTALS]\n')
            f.write('Weapon,Count,ExclusiveCount\n')
            all_weapons = set(weapon_totals.keys()) | set(exclusive_weapon_totals.keys())
            for weapon in sorted(all_weapons):
                count = weapon_totals.get(weapon, 0)
                exclusive_count = exclusive_weapon_totals.get(weapon, 0)
                f.write(f'{weapon},{count},{exclusive_count}\n')
            f.write('\n')
            for row_content in kill_collections_section_content: # Use the potentially filtered list
                f.write(csv_row_to_string(row_content) + '\n')

        os.replace(temp_file_path, master_csv_path)

def collections_differ(old_collection: Dict[str, str], new_collection: Dict[str, str]) -> bool:
    """
    Compare two collections to see if they differ, excluding the TickParsed field.
    
    Args:
        old_collection: The existing collection data
        new_collection: The new collection data
        
    Returns:
        bool: True if collections differ, False if they are the same
    """
    # Get all keys from both collections
    all_keys = set(old_collection.keys()) | set(new_collection.keys())
    
    # Exclude TickParsed and any keys not in both collections
    for key in all_keys:
        if key == 'TickParsed':
            continue
            
        # If a key is missing in either collection, they differ
        if key not in old_collection or key not in new_collection:
            return True
            
        # If values differ, collections differ
        if old_collection[key] != new_collection[key]:
            return True
            
    return False

def update_master_csv_with_new_entry(master_csv_path: str, entry_key: Tuple[str, str, str], 
                                    new_collection: Dict[str, str], header: List[str]) -> bool:
    """
    Update the master CSV by replacing an existing entry with a new one.
    
    Args:
        master_csv_path: Path to the master CSV file
        entry_key: The key tuple (SteamID, DemoName, Round) of the entry to replace
        new_collection: The new collection data to write
        header: The CSV header
        
    Returns:
        bool: True if successful, False otherwise
    """
    # Get the lock for this master CSV file
    lock = get_master_csv_lock(master_csv_path)
    
    # Acquire the lock before updating the file
    with lock:
        logger.debug(f"Acquired lock for updating entry in {master_csv_path}")
        temp_file_path = master_csv_path + '.temp'
    
        try:
            with open(master_csv_path, 'r', newline='', encoding='utf-8') as infile, \
                 open(temp_file_path, 'w', newline='', encoding='utf-8') as outfile:
                
                reader = csv.reader(infile)
                writer = csv.writer(outfile)
                
                in_kill_collections_section = False
                header_written = False
                
                for row in reader:
                    if not row:
                        writer.writerow(row)
                        continue
                        
                    if row[0] == '[KILL_COLLECTIONS]':
                        in_kill_collections_section = True
                        writer.writerow(row)
                        continue
                        
                    if in_kill_collections_section:
                        if not header_written:
                            writer.writerow(row)  # Write header
                            header_written = True
                            continue
                            
                        if len(row) >= 3:
                            try:
                                steamid_idx = header.index('SteamID')
                                demoname_idx = header.index('DemoName')
                                round_idx = header.index('Round')
                                
                                if len(row) > max(steamid_idx, demoname_idx, round_idx):
                                    current_key = (row[steamid_idx], row[demoname_idx], row[round_idx])
                                    
                                    # Skip the old entry (we'll add the new one later)
                                    if current_key == entry_key:
                                        continue
                            except ValueError:
                                pass
                                
                    writer.writerow(row)
                    
                # Add the new entry at the end of the file
                # Get all fields except Month and Type
                new_row = [new_collection[key] for key in header]
                
                # Ensure TickParsed is set to 0
                if 'TickParsed' in header:
                    tickparsed_idx = header.index('TickParsed')
                    new_row[tickparsed_idx] = '0'
                    
                writer.writerow(new_row)
                
            # Replace the original file with the temp file
            os.replace(temp_file_path, master_csv_path)
            return True
            
        except Exception as e:
            logger.error(f"Error updating master CSV: {e}")
            if os.path.exists(temp_file_path):
                os.remove(temp_file_path)
            return False

def write_collections_to_master(master_csv_path: str, collections: List[Dict[str, str]], 
                                existing_entries: Dict[Tuple[str, str, str], Dict[str, str]]) -> Tuple[List[Dict[str, str]], int]:
    # Get the lock for this master CSV file
    lock = get_master_csv_lock(master_csv_path)
    
    # Acquire the lock before updating the file
    with lock:
        logger.debug(f"Acquired lock for writing collections to {master_csv_path}")
        new_collections_count = 0
        new_collections_list = []
        updated_collections_count = 0

        if not os.path.exists(master_csv_path):
            with open(master_csv_path, 'w', encoding='utf-8') as f:
                f.write('\n')
                f.write('[KILL_COLLECTIONS]\n')
                if collections:
                    # Add TickParsed to the header
                    header = [key for key in collections[0].keys() if key not in ('Month', 'Type')]
                    header.append('TickParsed')
                    f.write(csv_row_to_string(header) + '\n')

        has_kill_collections_header = False
        header = None

        if os.path.exists(master_csv_path):
            with open(master_csv_path, 'r', newline='', encoding='utf-8') as f:
                reader = csv.reader(f)
                in_kill_collections_section = False
                for row in reader:
                    if not row:
                        continue
                    if row[0] == '[KILL_COLLECTIONS]':
                        in_kill_collections_section = True
                        has_kill_collections_header = True
                        continue
                    if in_kill_collections_section and header is None:
                        header = row
                        break

        # Prepare header for new entries
        if not header and collections:
            header = [key for key in collections[0].keys() if key not in ('Month', 'Type')]
            if 'TickParsed' not in header:
                header.append('TickParsed')

        # Process collections
        for collection in collections:
            entry_key = (collection['SteamID'], collection['DemoName'], collection['Round'])
            
            # Check if entry already exists
            if entry_key in existing_entries:
                # Compare data (excluding TickParsed)
                existing_data = existing_entries[entry_key]
                
                # Create a comparable version of the new collection
                new_collection_comparable = {key: collection[key] for key in collection if key not in ('Month', 'Type')}
                
                if collections_differ(existing_data, new_collection_comparable):
                    logger.info(f"Updating existing entry: {entry_key} (data differs)")
                    
                    # Update the entry in the master CSV
                    if update_master_csv_with_new_entry(master_csv_path, entry_key, new_collection_comparable, header):
                        updated_collections_count += 1
                        new_collections_list.append(collection)
            else:
                # Entry doesn't exist, append it
                with open(master_csv_path, 'a', encoding='utf-8') as f:
                    if not has_kill_collections_header:
                        f.write('\n')
                        f.write('[KILL_COLLECTIONS]\n')
                        f.write(csv_row_to_string(header) + '\n')
                        has_kill_collections_header = True

                    # Get all fields except Month and Type
                    row = [collection[key] for key in collection.keys() if key not in ('Month', 'Type')]
                    
                    # Check if TickParsed is already in the header
                    if 'TickParsed' in header:
                        # If TickParsed is already in the header, ensure the row has the right number of fields
                        while len(row) < len(header):
                            row.append('')
                        # Set the TickParsed field to 0
                        tickparsed_idx = header.index('TickParsed')
                        row[tickparsed_idx] = '0'
                    else:
                        # If TickParsed is not in the header, append it to the row
                        row.append('0')
                    
                    f.write(csv_row_to_string(row) + '\n')
                    new_collections_count += 1
                    new_collections_list.append(collection)

        logger.info(f"Added {new_collections_count} new collections, updated {updated_collections_count} existing collections")
        return new_collections_list, new_collections_count

def validate_collections_in_master(master_csv_path: str, collections: List[Dict[str, str]]) -> bool:
    """
    Validate that all collections are present in the master CSV.
    
    Args:
        master_csv_path (str): Path to the master CSV file
        collections (List[Dict[str, str]]): List of collections to validate
        
    Returns:
        bool: True if all collections are present, False otherwise
    """
    if not os.path.exists(master_csv_path):
        logger.error(f"Error: Master CSV file not found: {master_csv_path}")
        return False
        
    # Get all entries in the master CSV
    existing_entries = get_existing_entries(master_csv_path)
    
    # Check if all collections are in the master CSV
    missing_collections = []
    for collection in collections:
        entry_key = (collection['SteamID'], collection['DemoName'], collection['Round'])
        if entry_key not in existing_entries:
            missing_collections.append(collection)
    
    if missing_collections:
        logger.warning(f"Warning: {len(missing_collections)} collections are missing from the master CSV")
        for collection in missing_collections:
            logger.warning(f"  - {collection.get('Type', 'Unknown')}, {collection.get('SteamID', 'Unknown')}, {collection.get('DemoName', 'Unknown')}, Round {collection.get('Round', 'Unknown')}")
        return False
    
    return True

def process_kill_collection_csv(csv_path: str, max_retries: int = 3, retry_delay: float = 1.0) -> bool:
    """
    Process a kill collection CSV file and update the master CSVs.
    
    Args:
        csv_path (str): Path to the kill collection CSV file
        max_retries (int): Maximum number of retry attempts
        retry_delay (float): Delay between retries in seconds
        
    Returns:
        bool: True if successful, False otherwise
    """
    # Import time module locally to avoid issues with the global time variable
    import time as time_module
    
    # Record start time
    start_time = time_module.time()
    
    logger.info(f"Processing kill collection CSV: {csv_path}")
    config = load_config()
    parser_output_base = config.get("Paths", "ParserOutput", fallback="")

    if not parser_output_base:
        logger.error("Error: ParserOutput not found in config")
        return False
    
    master_path = os.path.join(parser_output_base, "KillCollectionMaster") # Use "KillCollectionMaster" as the subfolder
    os.makedirs(master_path, exist_ok=True) # Ensure this subdirectory exists
    
    try:
        month, collections_by_type = read_kill_collections(csv_path)
    except Exception as e:
        logger.error(f"Error reading kill collection CSV: {e}")
        return False

    if not month:
        logger.error("Error: Month not found in kill collection CSV")
        return False

    demo_name = os.path.basename(csv_path).split('_col.csv')[0]
    all_success = True

    for collection_type, collections in collections_by_type.items():
        if not collections:
            continue

        master_csv_name = f"{collection_type}_{month}_Master.csv"
        master_csv_path = os.path.join(master_path, master_csv_name)
        logger.info(f"Updating master CSV: {master_csv_path}")

        # Use retry mechanism for each operation
        for attempt in range(max_retries):
            try:
                existing_entries = get_existing_entries(master_csv_path)

                # Create the file with manifest info header if it doesn't exist
                if not os.path.exists(master_csv_path) or os.path.getsize(master_csv_path) == 0:
                    update_manifest_info(master_csv_path, month, collection_type, demo_name, 0, [])

                new_collections, new_collections_count = write_collections_to_master(master_csv_path, collections, existing_entries)

                if new_collections_count > 0:
                    update_manifest_info(master_csv_path, month, collection_type, demo_name, new_collections_count, new_collections)

                # Validate that all collections were added to the master CSV
                validation_success = validate_collections_in_master(master_csv_path, collections)
                if not validation_success:
                    logger.warning(f"Warning: Validation failed for {collection_type} collections in {master_csv_name}")
                    all_success = False

                logger.info(f"Added {new_collections_count} new {collection_type} collections to {master_csv_name}")
                break  # Success, exit retry loop
            except Exception as e:
                if attempt < max_retries - 1:
                    logger.warning(f"Error updating master CSV (attempt {attempt+1}/{max_retries}): {e}")
                    logger.warning(f"Retrying in {retry_delay} seconds...")
                    time_module.sleep(retry_delay)
                    # Increase delay for next attempt (exponential backoff)
                    retry_delay *= 2
                else:
                    logger.error(f"Failed to update master CSV after {max_retries} attempts: {e}")
                    all_success = False
                    break

    # Calculate and display the elapsed time
    end_time = time_module.time()
    elapsed_seconds = end_time - start_time
    elapsed_time = timedelta(seconds=int(elapsed_seconds))
    logger.info(f"Total processing time: {elapsed_time}")

    return all_success

def main():
    # Import time module locally to avoid issues with the global time variable
    import time as time_module
    
    # Record start time
    start_time = time_module.time()
    
    if len(sys.argv) != 2:
        logger.error("Usage: python collection_master_writer.py <kill_collection_csv_path>")
        logger.error("Example: python collection_master_writer.py path/to/demo_col.csv")
        sys.exit(1)

    csv_path = sys.argv[1]

    if not os.path.exists(csv_path):
        logger.error(f"Error: Kill collection CSV file not found: {csv_path}")
        sys.exit(1)

    process_kill_collection_csv(csv_path)
    
    # Calculate and display the total elapsed time
    end_time = time_module.time()
    elapsed_seconds = end_time - start_time
    elapsed_time = timedelta(seconds=int(elapsed_seconds))
    logger.info(f"Total script execution time: {elapsed_time}")
    logger.info("Done!")

if __name__ == "__main__":
    main()
