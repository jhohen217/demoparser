import sys
import os
import json
import time
from datetime import timedelta

# Add the parent directory of 'interface' to the Python path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from interface.utils.logger import get_logger
from interface.cli import parse_arguments
from interface.config_handler import load_app_config
from interface.core.file_handler import discover_files
from interface.core.demo_processor import process_demos
from interface.core.tick_processor import process_csvs_for_ticks

logger = get_logger("demofetch_interface")

def process_batch(demo_batch, config, cli_args):
    """
    Process a batch of demos through the full pipeline:
    1. Process demos to create KillCollections
    2. Process the generated CSVs for TickByTick data
    3. Clean up temporary files
    
    Args:
        demo_batch (List[str]): List of demo file paths to process
        config (dict): Application configuration
        cli_args (dict): Command line arguments for tick processor
        
    Returns:
        Tuple[List[str], int]: List of generated CSV files and count of successfully processed demos
    """
    # Process demos to get Kill Collections
    logger.info(f"Processing batch of {len(demo_batch)} demos...")
    demo_results, generated_csvs, temp_files = process_demos(demo_batch, config)
    
    success_count = sum(1 for _, success, _ in demo_results if success)
    logger.info(f"Batch demo processing complete. Successfully processed {success_count}/{len(demo_results)} demos.")
    
    # Process the generated CSVs for TickByTick data
    if generated_csvs:
        logger.info(f"Processing {len(generated_csvs)} generated CSVs for tick-by-tick data...")
        tick_results = process_csvs_for_ticks(generated_csvs, config, cli_args)
        
        tick_success_count = sum(1 for _, success in tick_results if success)
        logger.info(f"Batch tick-by-tick processing complete. Successfully processed {tick_success_count}/{len(tick_results)} CSVs.")
    
    # Clean up temporary files for this batch
    if temp_files:
        logger.info(f"Cleaning up {len(temp_files)} temporary files for this batch...")
        for temp_file in temp_files:
            try:
                if os.path.exists(temp_file):
                    os.remove(temp_file)
                    logger.debug(f"Cleaned up temporary file: {temp_file}")
            except Exception as e:
                logger.error(f"Error cleaning up {temp_file}: {e}")
    
    return generated_csvs, success_count

def main():
    """
    Main entry point for the unified processing application.
    """
    # Record start time
    start_time = time.time()
    
    # 1. Parse Arguments and Load Config
    args = parse_arguments()
    config = load_app_config()

    # 2. Discover Input Files
    input_paths = args.input_paths
    if args.file_list:
        input_paths.append(args.file_list)
    
    if not input_paths:
        logger.error("No input files or directories provided. Use 'input_paths' or --file-list.")
        if not args.autoclose:
            input("Press Enter to exit...")
        return

    demo_files, csv_files, detected_type = discover_files(input_paths)
    logger.info(f"Discovered {len(demo_files)} demo files and {len(csv_files)} CSV files.")

    # 3. Determine CSV Mode
    csv_mode = config.get("csv_mode", 1)
    logger.info(f"Running in CSV Mode: {csv_mode}")

    # Prepare CLI args for the tick processor
    cli_args = {
        "padding": args.padding,
        "track_all_players": args.track_all_players,
        "output_dir": args.output_dir,
        "collection_nums": [int(n.strip()) for n in args.collection_nums.split(',')] if args.collection_nums else None
    }

    # 4. Process demos in batches with the sequence:
    # - Process a batch of demos to create KillCollections
    # - Process those CSVs for TickByTick data
    # - Clean up temporary files
    # - Move to the next batch
    newly_generated_csvs = []
    total_success_count = 0
    
    if demo_files:
        batch_size = config.get("batch_size", 30)  # Default batch size of 30
        logger.info(f"Processing demos in batches of {batch_size}...")
        
        # Split demo files into batches
        batches = [demo_files[i:i + batch_size] for i in range(0, len(demo_files), batch_size)]
        logger.info(f"Split {len(demo_files)} demos into {len(batches)} batches")
        
        # Process each batch
        for i, batch in enumerate(batches):
            logger.info(f"Processing batch {i+1}/{len(batches)} ({len(batch)} demos)...")
            
            batch_csvs, batch_success_count = process_batch(batch, config, cli_args)
            newly_generated_csvs.extend(batch_csvs)
            total_success_count += batch_success_count
            
            logger.info(f"Completed batch {i+1}/{len(batches)}")
        
        logger.info(f"All batches complete. Successfully processed {total_success_count}/{len(demo_files)} demos total.")
    
    # 5. Process any remaining CSV files that weren't generated from demos in this run
    remaining_csvs = [csv for csv in csv_files if csv not in newly_generated_csvs]
    
    if remaining_csvs and csv_mode == 1:
        logger.info(f"Processing {len(remaining_csvs)} additional CSV files for tick-by-tick data...")
        tick_results = process_csvs_for_ticks(remaining_csvs, config, cli_args)
        
        success_count = sum(1 for _, success in tick_results if success)
        logger.info(f"Additional CSV processing complete. Successfully processed {success_count}/{len(tick_results)} CSVs.")
    
    # Calculate and display the elapsed time
    end_time = time.time()
    elapsed_seconds = end_time - start_time
    elapsed_time = timedelta(seconds=int(elapsed_seconds))
    logger.info(f"Total processing time: {elapsed_time}")
    
    logger.info("All processing complete.")
    if not args.autoclose:
        input("Press Enter to exit...")

if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        logger.error(f"Unhandled exception in main: {e}")
        logger.error("This is likely due to a ShapeError in the Rust code when processing demos.")
        logger.error("The program will now exit. Try processing demos individually or in smaller batches.")
        if 'args' in locals() and hasattr(args, 'autoclose') and not args.autoclose:
            input("Press Enter to exit...")
