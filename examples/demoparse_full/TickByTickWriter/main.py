import pandas as pd
import os
import gzip
import shutil
import sys
try:
    import zstandard as zstd
except ImportError:
    zstd = None
    print("Warning: zstandard library not found. .zst decompression will not be available.")
    print("Install it using: pip install zstandard")
from typing import Optional, Dict, List, Union # Added Union
import json
from .writers.tick_writer import TickWriter
from .writers.csv_writer import CSVWriter
from .writers.collection_updater import update_tick_parsed_status
from interface.utils.logger import get_logger
from interface.utils.config_cache import get_config

# Set up logger
logger = get_logger(__file__)

# Get config cache
config = get_config()

def extract_gz(gz_path: str) -> str:
    """
    Extract a .dem.gz file to a temporary .dem file.
    
    Args:
        gz_path (str): Path to the .dem.gz file
        
    Returns:
        str: Path to the extracted .dem file
    """
    dem_path = gz_path[:-3]  # Remove .gz extension
    with gzip.open(gz_path, 'rb') as f_in:
        with open(dem_path, 'wb') as f_out:
            shutil.copyfileobj(f_in, f_out)
    return dem_path

def extract_zst(zst_path: str) -> str:
    """
    Extract a .dem.zst file to a temporary .dem file.
    
    Args:
        zst_path (str): Path to the .dem.zst file
        
    Returns:
        str: Path to the extracted .dem file
    """
    if zstd is None:
        raise ImportError("zstandard library is required for .zst decompression but not found.")
        
    dem_path = zst_path[:-4]  # Remove .zst extension
    dctx = zstd.ZstdDecompressor()
    with open(zst_path, 'rb') as f_in:
        with open(dem_path, 'wb') as f_out:
            dctx.copy_stream(f_in, f_out)
    return dem_path

def read_kill_collection_csv(csv_path: str, collection_nums: List[int] = None) -> Dict:
    """
    Read and parse a kill collection CSV file.
    
    Args:
        csv_path (str): Path to the kill collection CSV file
        collection_nums (List[int], optional): List of collection numbers to filter by.
            If provided, only collections with these numbers will be included.
        
    Returns:
        Dict: Dictionary containing demo info, rounds, players, and collections
    """
    data = {
        "demo_info": {},
        "rounds": [],
        "players": [],
        "collections": []
    }
    current_section = None
    current_collection = None
    
    with open(csv_path, 'r') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
                
            if line.startswith('[') and line.endswith(']'):
                section = line[1:-1]
                if section == "DEMO_INFO":
                    data["demo_info"] = {}
                    current_section = "demo_info"
                elif section == "ROUNDS":
                    data["rounds"] = []
                    current_section = "rounds"
                elif section == "PLAYERS":
                    data["players"] = []
                    current_section = "players"
                elif section == "KILL_COLLECTIONS":
                    data["collections"] = []
                    current_section = "collections"
                elif section.startswith("COLLECTION "):
                    # Skip individual collection sections as we already have the data
                    current_section = None
                continue
                
            if ',' not in line:
                continue
                
            # For [KILL_COLLECTIONS] section, parse header and data lines
            if current_section == "collections":
                values = line.split(',')
                if values[0] == "Type":  # Header line
                    headers = values
                elif len(values) == len(headers):  # Data line
                    collection = {}
                    for i, header in enumerate(headers):
                        value = values[i].strip()  # Remove any whitespace
                        # Handle special cases for list values
                        if header in ["Weapons", "WeaponsID", "KillTicks", "VictimsIndex", "WeaponSwitchTicks"] and value.startswith("[") and value.endswith("]"):
                            value = value[1:-1].split(";") if value != "[]" else []
                        # Convert numeric values
                        elif header in ["StartKillTick", "EndKillTick", "CollectionNum", "KillerIndex", "Round", "RoundStartTick", "RoundEndTick", "RoundFreezeEnd"]:
                            try:
                                value = int(value)
                            except (ValueError, TypeError):
                                value = 0  # Default to 0 for invalid values
                        # Convert float values
                        elif header in ["KillerRadius", "VictimsRadius", "KillerMoveDistance"]:
                            try:
                                value = float(value)
                            except (ValueError, TypeError):
                                value = 0.0  # Default to 0.0 for invalid values
                        collection[header] = value
                    if collection and "Type" in collection and "StartKillTick" in collection and "EndKillTick" in collection:  # Only append if we have required data
                        data["collections"].append(collection)
                continue

            # For other sections, split by first comma
            key, value = line.split(',', 1)
            
            if current_section == "demo_info":
                # Convert GameStartOffset to float if possible
                if key == "GameStartOffset": # Renamed key
                    try:
                        data["demo_info"][key] = float(value)
                    except (ValueError, TypeError):
                        logger.warning(f"Could not parse GameStartOffset '{value}' as float. Storing as string.")
                        data["demo_info"][key] = value
                else:
                    data["demo_info"][key] = value
            elif current_section == "rounds":
                if key == "Round":
                    data["rounds"].append({})
                if data["rounds"]:
                    try:
                        data["rounds"][-1][key] = int(value) if value.isdigit() else value
                    except ValueError:
                        data["rounds"][-1][key] = value
            elif current_section == "players":
                if key == "PlayerName":  # Header line
                    continue
                else:  # Data line
                    data["players"].append(f"{key},{value}")
    
    if current_collection:
        data["collections"].append(current_collection)
        
    # Filter collections by collection number if specified
    if collection_nums is not None and len(collection_nums) > 0:
        logger.info(f"Filtering collections by collection numbers: {collection_nums}")
        filtered_collections = [c for c in data["collections"] if c.get("CollectionNum") in collection_nums]
        logger.info(f"Filtered {len(data['collections'])} collections to {len(filtered_collections)} collections")
        data["collections"] = filtered_collections
        
    return data

def process_collection(
    kill_collection_csv: str,
    padding: Union[int, str] = 256, # Changed type hint
    track_all_players: Optional[int] = None,
    output_dir: Optional[str] = None,
    collection_nums: List[int] = None,
    enabled_collections: Dict[str, bool] = None
) -> None:
    """
    Process a kill collection CSV and generate tick-by-tick data files.
    
    Args:
        kill_collection_csv (str): Path to the kill collection CSV file
        mode (int): Processing mode (0=all, 1=aces only, 2=aces+quads)
        padding (int): Number of ticks to pad before/after collection
        track_all_players (Optional[int]): Whether to track all players (0=killer only, 1=all players).
                                          If None, reads from config.
        output_dir (Optional[str]): Directory to write output files. If None,
                                  uses the same directory as the input file.
        collection_nums (List[int], optional): List of collection numbers to filter by.
                                               If provided, only collections with these numbers will be processed.
    """
    logger.info(f"process_collection received track_all_players={track_all_players} (type: {type(track_all_players).__name__})")
    temp_files = []  # Track temporary files for cleanup
    
    try:
        # Read kill collection CSV
        data = read_kill_collection_csv(kill_collection_csv, collection_nums)
        
        # Get demo path from CSV, and check if it exists
        if not data.get("demo_info") or not data["demo_info"].get("DemoPath"):
            logger.error(f"CSV file {kill_collection_csv} is missing the [DEMO_INFO] section or the DemoPath field. Cannot process for tick data.")
            return  # Stop processing this file
            
        demo_path = data["demo_info"]["DemoPath"]
        
        # Check if demo file exists, try decompressing if necessary
        if not os.path.exists(demo_path):
            gz_path = f"{demo_path}.gz"
            zst_path = f"{demo_path}.zst"
            
            if os.path.exists(gz_path):
                logger.info(f"Demo file not found, extracting compressed version: {gz_path}")
                try:
                    demo_path = extract_gz(gz_path)
                    temp_files.append(demo_path)
                except Exception as e:
                    logger.error(f"Error extracting {gz_path}: {e}")
                    raise FileNotFoundError(f"Could not extract {gz_path}. Original demo not found: {demo_path}") from e
            elif os.path.exists(zst_path):
                if zstd:
                    logger.info(f"Demo file not found, extracting compressed version: {zst_path}")
                    try:
                        demo_path = extract_zst(zst_path)
                        temp_files.append(demo_path)
                    except Exception as e:
                        logger.error(f"Error extracting {zst_path}: {e}")
                        raise FileNotFoundError(f"Could not extract {zst_path}. Original demo not found: {demo_path}") from e
                else:
                    logger.error(f"Found {zst_path} but zstandard library is not installed. Cannot decompress.")
                    raise FileNotFoundError(f"Cannot decompress {zst_path} (zstandard missing). Original demo not found: {demo_path}")
            else:
                # If neither .dem, .dem.gz, nor .dem.zst exists
                raise FileNotFoundError(f"Demo file or compressed versions (.gz, .zst) not found: {demo_path}")
        
        # Set output directory
        if output_dir is None:
            output_dir = os.path.dirname(kill_collection_csv)
        
        # Initialize writers
        logger.info(f"Creating TickWriter with padding={padding}, track_all_players={track_all_players}")
        tick_writer = TickWriter(demo_path, padding=padding, track_all_players=track_all_players) # Pass padding (int or str)
        logger.info(f"TickWriter created with padding={tick_writer.padding}, track_all_players={tick_writer.track_all_players}")
        csv_writer = CSVWriter()
        
        # Get GameStartOffset from demo_info, default to 0.0 if not found or invalid
        game_start_offset = data.get("demo_info", {}).get("GameStartOffset", 0.0) # Renamed key and variable
        if not isinstance(game_start_offset, (int, float)):
            logger.warning(f"Invalid GameStartOffset found: {game_start_offset}. Defaulting to 0.0")
            game_start_offset = 0.0
    
        # Get enabled_collections from config if not provided
        if enabled_collections is None:
            # Get config settings for enabled collections
            config_obj = get_config()
            enabled_collections = {
                "Aces": config_obj.get("Parser", "Aces", fallback="true").lower() == "true",
                "Quads": config_obj.get("Parser", "Quads", fallback="true").lower() == "true",
                "Triples": config_obj.get("Parser", "Triples", fallback="true").lower() == "true",
                "Multi": config_obj.get("Parser", "Multi", fallback="true").lower() == "true",
                "Singles": config_obj.get("Parser", "Singles", fallback="true").lower() == "true",
                "Doubles": config_obj.get("Parser", "Doubles", fallback="true").lower() == "true"
            }
            logger.info(f"Using config settings for enabled collections: {enabled_collections}")
        
        # Filter collections by enabled_collections
        collections = tick_writer.filter_collections(data["collections"], enabled_collections)
        
        # Process each collection
        for collection in collections:
            # Add players data to collection
            collection["players"] = data["players"]
            
            # Get tick data for collection, including ticks_tracked and padding_for_header
            tick_data_grouped, ticks_tracked, padding_for_header = tick_writer.process_collection(collection)
            
            # Generate output path
            output_path = csv_writer.get_output_path(collection, output_dir)
            
            # Write collection to CSV, passing new values including game_start_offset
            csv_writer.write_collection(collection, tick_data_grouped, output_path, ticks_tracked, padding_for_header, game_start_offset) # Pass game_start_offset
            
            # Update TickParsed status in both kill collection CSV and master CSV
            # If the collection is not found in the master CSV, it will be added
            success = update_tick_parsed_status(collection)
            if success:
                logger.info(f"Successfully updated TickParsed status for collection: {collection['Type']}, {collection['SteamID']}, Round {collection['Round']}")
            else:
                logger.error(f"Failed to update TickParsed status for collection: {collection['Type']}, {collection['SteamID']}, Round {collection['Round']}")
                
                # Try to add the collection to the master CSV directly
                try:
                    # Import the process_kill_collection_csv function from collection_master_writer
                    import importlib.util
                    import sys
                    
                    # Get the path to the collection_master_writer.py file
                    script_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
                    master_writer_path = os.path.join(script_dir, "KillCollectionWriter", "writers", "collection_master_writer.py")
                    
                    # Load the module
                    spec = importlib.util.spec_from_file_location("collection_master_writer", master_writer_path)
                    master_writer = importlib.util.module_from_spec(spec)
                    sys.modules["collection_master_writer"] = master_writer
                    spec.loader.exec_module(master_writer)
                    
                    # Find the kill collection CSV file using ParserOutput
                    config_obj = get_config() # Renamed to avoid conflict with global config
                    parser_output_path = config_obj.get("Paths", "ParserOutput", fallback="")
                    if parser_output_path:
                        # Construct the path to the individual demo's kill collection CSV
                        # It should be under ParserOutput/KillCollections/Month/DemoName_col.csv
                        kill_collections_base_dir = os.path.join(parser_output_path, "KillCollections")
                        month_dir = os.path.join(kill_collections_base_dir, collection['Month'])
                        collection_csv_name = f"{collection['DemoName']}_col.csv"
                        collection_csv_path = os.path.join(month_dir, collection_csv_name)
                        
                        if os.path.exists(collection_csv_path):
                            # Call the process_kill_collection_csv function from collection_master_writer
                            # This function will update the *master* CSV (e.g., ACE_March_Master.csv)
                            master_success = master_writer.process_kill_collection_csv(collection_csv_path, max_retries=3, retry_delay=1.0)
                            
                            if master_success:
                                logger.info(f"Successfully processed/updated master CSV for {collection_csv_path} as a fallback.")
                                
                                # Try to update the TickParsed status again using the primary method
                                # This assumes update_tick_parsed_status itself will correctly find the master file
                                retry_success = update_tick_parsed_status(collection)
                                if retry_success:
                                    logger.info(f"Successfully updated TickParsed status on retry for collection: {collection['Type']}, {collection['SteamID']}, Round {collection['Round']}")
                                else:
                                    logger.warning(f"Failed to update TickParsed status on retry for collection: {collection['Type']}, {collection['SteamID']}, Round {collection['Round']}")
                            else:
                                logger.warning(f"Failed to process/update master CSV for {collection_csv_path} as a fallback.")
                        else:
                            logger.warning(f"Kill collection CSV file for the specific demo not found at: {collection_csv_path}")
                    else:
                        logger.warning("ParserOutput path not found in config for fallback.")
                except Exception as e:
                    logger.error(f"Error in fallback process: {e}")
    finally:
        # Clean up any temporary files
        for temp_file in temp_files:
            try:
                if os.path.exists(temp_file):
                    os.remove(temp_file)
                    logger.debug(f"Cleaned up temporary file: {temp_file}")
            except Exception as e:
                logger.error(f"Error cleaning up {temp_file}: {e}")

if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="Process kill collections into tick-by-tick data")
    parser.add_argument("kill_collection_csv", help="Path to kill collection CSV file")
    parser.add_argument("--padding", type=str, default="256", # Changed type to str, default is string "256"
                       help="Number of ticks to pad before/after collection, or 'all'")
    parser.add_argument("--track-all-players", type=int, choices=[0, 1],
                       help="Whether to track all players (0=killer only, 1=all players)")
    parser.add_argument("--output-dir", help="Directory to write output files")
    parser.add_argument("--collection-nums", help="Comma-separated list of collection numbers to process (e.g., 1,3,5)")
    
    args = parser.parse_args()
    
    # Parse collection numbers if provided
    collection_nums = None
    if args.collection_nums:
        try:
            collection_nums = [int(num.strip()) for num in args.collection_nums.split(',')]
            logger.info(f"Processing collection numbers: {collection_nums}")
        except ValueError as e:
            logger.error(f"Error parsing collection numbers: {e}")
            logger.error("Collection numbers should be comma-separated integers (e.g., 1,3,5)")
            sys.exit(1)

    # Determine final padding value (int or "all")
    final_padding: Union[int, str]
    if args.padding.lower() == "all":
        final_padding = "all"
    else:
        try:
            final_padding = int(args.padding)
        except ValueError:
            logger.error(f"Invalid padding value '{args.padding}'. Must be an integer or 'all'. Using default 256.")
            final_padding = 256
            
    process_collection(
        args.kill_collection_csv,
        padding=final_padding, # Pass final_padding (int or str)
        track_all_players=args.track_all_players,
        output_dir=args.output_dir,
        collection_nums=collection_nums
    )
