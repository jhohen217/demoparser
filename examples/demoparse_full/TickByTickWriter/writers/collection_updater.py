import os
import csv
import configparser
from typing import Dict, List, Optional, Tuple
from interface.utils.logger import get_logger
from interface.utils.config_cache import get_config

# Set up logger
logger = get_logger(__file__)

def update_tick_parsed_status(collection: Dict) -> bool:
    """
    Update the TickParsed field in both the kill collection CSV file and the master CSV file.
    If the collection is not found in the master CSV, it will be added.
    
    Args:
        collection (Dict): Kill collection data containing Month, SteamID, DemoName, and Round
        
    Returns:
        bool: True if at least one update was successful, False otherwise
    """
    # Get required fields from collection
    try:
        month = collection["Month"]
        steamid = collection["SteamID"]
        demoname = collection["DemoName"]
        round_num = collection["Round"]
        collection_type = collection["Type"]
    except KeyError as e:
        logger.error(f"Missing required field in collection: {e}")
        return False
    
    # Get config for paths
    config_data = get_config()
    parser_output_base = config_data.get("Paths", "ParserOutput", fallback="")
    
    if not parser_output_base:
        logger.error("ParserOutput path not found in config")
        return False
        
    kill_collection_path = os.path.join(parser_output_base, "KillCollections")
    master_path = os.path.join(parser_output_base, "KillCollectionMaster")
    
    # Ensure these base directories exist (optional, but good practice)
    os.makedirs(kill_collection_path, exist_ok=True)
    os.makedirs(master_path, exist_ok=True)
    
    # Track success of updates
    kill_collection_updated = False
    master_updated = False
    
    # 1. Update the kill collection CSV
    month_dir = os.path.join(kill_collection_path, month)
    collection_csv_name = f"{demoname}_col.csv"
    collection_csv_path = os.path.join(month_dir, collection_csv_name)
    
    if os.path.exists(collection_csv_path):
        # Read the kill collection CSV file
        rows = []
        header = None
        steamid_idx = -1
        round_idx = -1
        tickparsed_idx = -1
        updated = False
        
        with open(collection_csv_path, 'r', newline='', encoding='utf-8') as f:
            reader = csv.reader(f)
            in_kill_collections_section = False
            
            for row in reader:
                if not row:
                    rows.append(row)
                    continue
                    
                if row and len(row) > 0 and row[0] == '[KILL_COLLECTIONS]':
                    in_kill_collections_section = True
                    rows.append(row)
                    continue
                    
                if in_kill_collections_section:
                    if header is None:
                        header = row
                        try:
                            steamid_idx = header.index('SteamID')
                            round_idx = header.index('Round')
                            tickparsed_idx = header.index('TickParsed')
                        except ValueError as e:
                            logger.error(f"Required column not found in header: {e}")
                            # If TickParsed is missing, add it to the header
                            if 'TickParsed' not in header:
                                header.append('TickParsed')
                                tickparsed_idx = len(header) - 1
                                logger.info("Added TickParsed column to header")
                        rows.append(header)
                        continue
                    
                    # Check if this is the row we want to update
                    if (len(row) > max(steamid_idx, round_idx) and
                        row[steamid_idx] == steamid and
                        str(row[round_idx]) == str(round_num)):
                        
                        # Create a new row with exactly the right number of fields
                        new_row = [''] * len(header)
                        
                        # Copy the existing fields from the original row
                        for i in range(min(len(row), len(header))):
                            new_row[i] = row[i]
                        
                        # Update the TickParsed field
                        new_row[tickparsed_idx] = '1'
                        
                        # Replace the original row with the new row
                        row = new_row
                        updated = True
                        logger.info(f"Updated TickParsed status in kill collection CSV for: {collection_type}, {steamid}, Round {round_num}")
                    
                    rows.append(row)
                    continue
                
                # Add any other rows
                rows.append(row)
        
        if updated:
            # Write the updated CSV back to disk
            with open(collection_csv_path, 'w', newline='', encoding='utf-8') as f:
                for row in rows:
                    f.write(','.join(str(item) for item in row) + '\n')
            kill_collection_updated = True
        else:
            logger.warning(f"No matching collection found in kill collection CSV: {collection_type}, {steamid}, Round {round_num}")
    else:
        logger.warning(f"Kill collection CSV file not found: {collection_csv_path}")
    
    # 2. Update the master CSV
    master_csv_name = f"{collection_type}_{month}_Master.csv"
    master_csv_path = os.path.join(master_path, master_csv_name)
    
    if os.path.exists(master_csv_path):
        # Read the master CSV file
        rows = []
        header = None
        steamid_idx = -1
        demoname_idx = -1
        round_idx = -1
        tickparsed_idx = -1
        updated = False
        
        with open(master_csv_path, 'r', newline='', encoding='utf-8') as f:
            reader = csv.reader(f)
            in_kill_collections_section = False
            
            for row in reader:
                if not row:
                    rows.append(row)
                    continue
                    
                if row and len(row) > 0 and row[0] == '[KILL_COLLECTIONS]':
                    in_kill_collections_section = True
                    rows.append(row)
                    continue
                    
                if in_kill_collections_section:
                    if header is None:
                        header = row
                        try:
                            steamid_idx = header.index('SteamID')
                            demoname_idx = header.index('DemoName')
                            round_idx = header.index('Round')
                            tickparsed_idx = header.index('TickParsed')
                        except ValueError as e:
                            logger.error(f"Required column not found in master CSV header: {e}")
                            # If TickParsed is missing, add it to the header
                            if 'TickParsed' not in header:
                                header.append('TickParsed')
                                tickparsed_idx = len(header) - 1
                                logger.info("Added TickParsed column to master CSV header")
                        rows.append(header)
                        continue
                    
                    # Check if this is the row we want to update
                    if (len(row) > max(steamid_idx, demoname_idx, round_idx) and
                        row[steamid_idx] == steamid and
                        row[demoname_idx] == demoname and
                        str(row[round_idx]) == str(round_num)):
                        
                        # Create a new row with exactly the right number of fields
                        new_row = [''] * len(header)
                        
                        # Copy the existing fields from the original row
                        for i in range(min(len(row), len(header))):
                            new_row[i] = row[i]
                        
                        # Update the TickParsed field
                        new_row[tickparsed_idx] = '1'
                        
                        # Replace the original row with the new row
                        row = new_row
                        updated = True
                        logger.info(f"Updated TickParsed status in master CSV for: {collection_type}, {steamid}, {demoname}, Round {round_num}")
                    
                    rows.append(row)
                    continue
                
                # Add any other rows
                rows.append(row)
        
        if updated:
            # Write the updated CSV back to disk
            with open(master_csv_path, 'w', newline='', encoding='utf-8') as f:
                for row in rows:
                    f.write(','.join(str(item) for item in row) + '\n')
            master_updated = True
        else:
            logger.warning(f"No matching collection found in master CSV: {collection_type}, {steamid}, {demoname}, Round {round_num}")
            
            # Add the collection to the master CSV
            logger.info(f"Adding missing collection to master CSV: {collection_type}, {steamid}, {demoname}, Round {round_num}")
            
            # Import the process_kill_collection_csv function from collection_master_writer
            try:
                # First, try to find the kill collection CSV file
                month_dir = os.path.join(kill_collection_path, month)
                collection_csv_name = f"{demoname}_col.csv"
                collection_csv_path = os.path.join(month_dir, collection_csv_name)
                
                if os.path.exists(collection_csv_path):
                    # Import the function dynamically to avoid circular imports
                    import importlib.util
                    import sys
                    
                    # Get the path to the collection_master_writer.py file
                    script_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
                    master_writer_path = os.path.join(script_dir, "KillCollectionWriter", "writers", "collection_master_writer.py")
                    
                    # Load the module
                    spec = importlib.util.spec_from_file_location("collection_master_writer", master_writer_path)
                    master_writer = importlib.util.module_from_spec(spec)
                    sys.modules["collection_master_writer"] = master_writer
                    spec.loader.exec_module(master_writer)
                    
                    # Call the process_kill_collection_csv function
                    success = master_writer.process_kill_collection_csv(collection_csv_path, max_retries=3, retry_delay=1.0)
                    
                    if success:
                        logger.info(f"Successfully added missing collection to master CSV")
                        master_updated = True
                    else:
                        logger.warning(f"Failed to add missing collection to master CSV")
                else:
                    logger.warning(f"Kill collection CSV file not found: {collection_csv_path}")
            except Exception as e:
                logger.error(f"Error adding missing collection to master CSV: {e}")
    else:
        logger.warning(f"Master CSV file not found: {master_csv_path}")
        
        # Try to create the master CSV file
        try:
            # Import the process_kill_collection_csv function from collection_master_writer
            import importlib.util
            import sys
            
            # Get the path to the collection_master_writer.py file
            script_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            master_writer_path = os.path.join(script_dir, "KillCollectionWriter", "writers", "collection_master_writer.py")
            
            # Load the module
            spec = importlib.util.spec_from_file_location("collection_master_writer", master_writer_path)
            master_writer = importlib.util.module_from_spec(spec)
            sys.modules["collection_master_writer"] = master_writer
            spec.loader.exec_module(master_writer)
            
            # Find the kill collection CSV file
            month_dir = os.path.join(kill_collection_path, month)
            collection_csv_name = f"{demoname}_col.csv"
            collection_csv_path = os.path.join(month_dir, collection_csv_name)
            
            if os.path.exists(collection_csv_path):
                # Call the process_kill_collection_csv function
                success = master_writer.process_kill_collection_csv(collection_csv_path, max_retries=3, retry_delay=1.0)
                
                if success:
                    logger.info(f"Successfully created master CSV and added collection")
                    master_updated = True
                else:
                    logger.warning(f"Failed to create master CSV")
            else:
                logger.warning(f"Kill collection CSV file not found: {collection_csv_path}")
        except Exception as e:
            logger.error(f"Error creating master CSV: {e}")
    
    # Return true if at least one update was successful
    return kill_collection_updated or master_updated
