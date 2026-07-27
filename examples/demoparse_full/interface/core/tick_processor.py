import os
import shutil
import concurrent.futures
import multiprocessing
from typing import List, Tuple, Optional, Union, Dict

from TickByTickWriter.main import process_collection
from ..utils.logger import get_logger

logger = get_logger(__file__)

def get_csv_info(csv_path: str) -> Tuple[str, str]:
    month = "Unknown"
    collection_type = "Unknown"
    try:
        with open(csv_path, 'r') as f:
            current_section = None
            for line in f:
                line = line.strip()
                if not line:
                    continue
                
                # Check for section headers
                if line.startswith('[') and line.endswith(']'):
                    current_section = line[1:-1]
                    continue
                
                # Look for Type in KILL_COLLECTIONS section
                if current_section == "KILL_COLLECTIONS" and line.startswith("Type,"):
                    parts = line.split(',', 1)
                    if len(parts) > 1:
                        collection_type = parts[1]
                
                # Look for Month in DEMO_INFO section
                if current_section == "DEMO_INFO" and line.startswith("Month,"):
                    parts = line.split(',', 1)
                    if len(parts) > 1:
                        month = parts[1]
                
                # Also check for Month in individual collection sections
                if current_section and current_section.startswith("COLLECTION ") and line.startswith("Month,"):
                    parts = line.split(',', 1)
                    if len(parts) > 1:
                        month = parts[1]
                
                # If we found both month and collection type, we can stop
                if month != "Unknown" and collection_type != "Unknown":
                    break
        
        # If we still don't have a month, try to extract it from the filename
        if month == "Unknown":
            filename = os.path.basename(csv_path)
            # Check if the filename contains a month name
            months = ["January", "February", "March", "April", "May", "June", 
                      "July", "August", "September", "October", "November", "December"]
            for m in months:
                if m in filename:
                    month = m
                    logger.info(f"Extracted month '{month}' from filename: {filename}")
                    break
        
        logger.info(f"CSV info for {csv_path}: Month={month}, Type={collection_type}")
        return month, collection_type
    except Exception as e:
        logger.error(f"Error reading CSV info from {csv_path}: {e}")
        return "Unknown", "Unknown"

def process_single_tick_csv(
    csv_path: str,
    config: dict,
    cli_args: dict
) -> Tuple[str, bool]:
    try:
        logger.info(f"Processing tick data for: {csv_path}")
        
        padding_arg = cli_args.get("padding")
        track_all_players = cli_args.get("track_all_players") if cli_args.get("track_all_players") is not None else config.get("tick_track_all_players")
        output_dir_arg = cli_args.get("output_dir")
        collection_nums = cli_args.get("collection_nums")
        
        # Get enabled_collections from config
        enabled_collections = config.get("enabled_collections", {})

        if padding_arg and isinstance(padding_arg, str) and padding_arg.lower() == "all":
            padding = "all"
        else:
            padding = int(padding_arg) if padding_arg is not None else config.get("tick_padding")

        month, _ = get_csv_info(csv_path)
        
        base_tick_data_dir = ""
        if output_dir_arg:
            base_tick_data_dir = output_dir_arg
        else:
            parser_output_base = config.get("parser_output", "")
            if not parser_output_base:
                logger.warning("ParserOutput path not found in config. TickByTick data will be relative to the input CSV's directory.")
                base_tick_data_dir = os.path.join(os.path.dirname(csv_path), "TickByTick")
            else:
                base_tick_data_dir = os.path.join(parser_output_base, "TickByTick")
        
        os.makedirs(base_tick_data_dir, exist_ok=True)
        
        import tempfile
        with tempfile.TemporaryDirectory() as temp_dir:
            process_collection(
                kill_collection_csv=csv_path,
                padding=padding,
                track_all_players=track_all_players,
                output_dir=temp_dir,
                collection_nums=collection_nums,
                enabled_collections=enabled_collections
            )
            
            for filename in os.listdir(temp_dir):
                if not filename.endswith('.csv'):
                    continue
                
                parts = filename.split('_')
                collection_type = parts[0] if len(parts) > 1 else "General"
                
                month_dir = os.path.join(base_tick_data_dir, month)
                type_dir = os.path.join(month_dir, collection_type)
                os.makedirs(type_dir, exist_ok=True)
                
                src_path = os.path.join(temp_dir, filename)
                dst_path = os.path.join(type_dir, filename)
                
                if os.path.exists(dst_path):
                    os.remove(dst_path)
                shutil.move(src_path, dst_path)
                logger.info(f"Moved tick data file to: {dst_path}")
        
        logger.info(f"Successfully processed tick data for: {csv_path}")
        return csv_path, True
    except Exception as e:
        logger.error(f"Error processing tick data for {csv_path}: {e}")
        return csv_path, False

def process_csvs_for_ticks(
    csv_files: List[str],
    config: dict,
    cli_args: dict
) -> List[Tuple[str, bool]]:
    if not csv_files:
        logger.warning("No CSV files found to process for tick data.")
        return []
    
    logger.info(f"Found {len(csv_files)} CSV file(s) to process for tick data.")
    
    max_workers = min(multiprocessing.cpu_count(), len(csv_files))
    logger.info(f"Processing {len(csv_files)} files with {max_workers} workers")
    
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_file = {
            executor.submit(process_single_tick_csv, csv_path, config, cli_args): csv_path 
            for csv_path in csv_files
        }
        
        for future in concurrent.futures.as_completed(future_to_file):
            csv_path = future_to_file[future]
            try:
                result = future.result()
                results.append(result)
            except Exception as e:
                logger.error(f"Future result error for tick processing of {csv_path}: {e}")
                results.append((csv_path, False))
    
    return results
