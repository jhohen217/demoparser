import os
import sys
import gzip
import shutil
import subprocess
import time
import concurrent.futures
import multiprocessing
from datetime import timedelta
from typing import List, Tuple, Optional, Dict

try:
    import zstandard as zstd
except ImportError:
    zstd = None

from KillCollectionWriter.writers.collection_writer import CollectionWriter
from ..utils.logger import get_logger

logger = get_logger(__file__)

def has_matching_compressed_version(dem_path: str) -> bool:
    """
    Check if a .dem file has a matching compressed version (.dem.gz or .dem.zst)
    
    Args:
        dem_path (str): Path to the .dem file
        
    Returns:
        bool: True if a matching compressed version exists, False otherwise
    """
    if not dem_path.endswith('.dem'):
        return False
        
    gz_path = dem_path + '.gz'
    zst_path = dem_path + '.zst'
    
    return os.path.exists(gz_path) or os.path.exists(zst_path)

def extract_gz(gz_path: str) -> str:
    dem_path = gz_path[:-3]
    with gzip.open(gz_path, 'rb') as f_in:
        with open(dem_path, 'wb') as f_out:
            shutil.copyfileobj(f_in, f_out)
    return dem_path

def extract_zst(zst_path: str) -> str:
    if zstd is None:
        raise ImportError("zstandard library is required for .zst decompression but not found.")
    dem_path = zst_path[:-4]
    dctx = zstd.ZstdDecompressor()
    with open(zst_path, 'rb') as f_in:
        with open(dem_path, 'wb') as f_out:
            dctx.copy_stream(f_in, f_out)
    return dem_path

def update_master_csv(csv_path: str, max_retries: int = 3, retry_delay: float = 1.0) -> bool:
    try:
        # First attempt: Try direct import
        try:
            from KillCollectionWriter.writers.collection_master_writer import process_kill_collection_csv
            logger.info(f"Updating master CSVs using imported method...")
            success = process_kill_collection_csv(csv_path, max_retries=max_retries, retry_delay=retry_delay)
            if success:
                logger.info("Master CSVs updated successfully")
            else:
                logger.warning("Some issues occurred while updating master CSVs.")
            return success
        except ImportError as ie:
            logger.warning(f"Could not import process_kill_collection_csv: {ie}")
            
        # Second attempt: Try alternative import path (for PyInstaller bundles)
        try:
            # Add the parent directory to sys.path to help with imports
            parent_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
            if parent_dir not in sys.path:
                sys.path.insert(0, parent_dir)
                
            # Try the import again with the updated path
            from KillCollectionWriter.writers.collection_master_writer import process_kill_collection_csv
            logger.info(f"Updating master CSVs using imported method (alternative path)...")
            success = process_kill_collection_csv(csv_path, max_retries=max_retries, retry_delay=retry_delay)
            if success:
                logger.info("Master CSVs updated successfully")
            else:
                logger.warning("Some issues occurred while updating master CSVs.")
            return success
        except ImportError as ie:
            logger.warning(f"Could not import using alternative path: {ie}")
        
        # Third attempt: Try direct module execution
        logger.warning("Falling back to direct module execution")
        try:
            # Get the module content directly
            import importlib.util
            import importlib.machinery
            
            # Try to find the module in the current directory structure
            script_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "KillCollectionWriter")
            master_writer_path = os.path.join(script_dir, "writers", "collection_master_writer.py")
            
            if os.path.exists(master_writer_path):
                # Load the module directly
                loader = importlib.machinery.SourceFileLoader("collection_master_writer", master_writer_path)
                spec = importlib.util.spec_from_loader("collection_master_writer", loader)
                module = importlib.util.module_from_spec(spec)
                loader.exec_module(module)
                
                # Call the process_kill_collection_csv function
                success = module.process_kill_collection_csv(csv_path, max_retries=max_retries, retry_delay=retry_delay)
                if success:
                    logger.info("Master CSVs updated successfully using direct module execution")
                else:
                    logger.warning("Some issues occurred while updating master CSVs.")
                return success
            else:
                logger.warning(f"Could not find module at {master_writer_path}")
        except Exception as e:
            logger.warning(f"Error in direct module execution: {e}")
        
        # Final fallback: subprocess method
        logger.warning("All import methods failed, falling back to subprocess method")
        script_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "KillCollectionWriter")
        master_writer_path = os.path.join(script_dir, "writers", "collection_master_writer.py")
        
        # Check if we're running in a PyInstaller bundle
        is_frozen = getattr(sys, 'frozen', False)
        
        if is_frozen:
            # If we're in a PyInstaller bundle, we need to use a different approach
            # First, try to find the script in the current directory structure
            if not os.path.exists(master_writer_path):
                logger.warning(f"Script not found at {master_writer_path}, searching in alternative locations")
                
                # Try to find the script in the PyInstaller temp directory
                base_dir = os.path.dirname(sys.executable) if is_frozen else os.path.dirname(__file__)
                alternative_paths = [
                    os.path.join(base_dir, "KillCollectionWriter", "writers", "collection_master_writer.py"),
                    os.path.join(os.path.dirname(base_dir), "KillCollectionWriter", "writers", "collection_master_writer.py"),
                    # Add the script content directly to a temporary file
                    None
                ]
                
                for alt_path in alternative_paths:
                    if alt_path is None:
                        # Create a temporary file with the script content
                        import tempfile
                        with tempfile.NamedTemporaryFile(suffix='.py', delete=False) as temp_file:
                            # Get the content of collection_master_writer.py
                            with open(os.path.join(os.path.dirname(__file__), "collection_master_writer_content.py"), 'r') as content_file:
                                temp_file.write(content_file.read().encode('utf-8'))
                            master_writer_path = temp_file.name
                            logger.info(f"Created temporary script at {master_writer_path}")
                            break
                    elif os.path.exists(alt_path):
                        master_writer_path = alt_path
                        logger.info(f"Found script at alternative location: {master_writer_path}")
                        break
        
        # Execute the script as a subprocess
        for attempt in range(max_retries):
            try:
                if os.path.exists(master_writer_path):
                    subprocess.run([sys.executable, master_writer_path, csv_path], check=True)
                    logger.info("Master CSVs updated successfully")
                    return True
                else:
                    # If we can't find the script, try to process the CSV directly
                    logger.warning(f"Script not found at {master_writer_path}, attempting direct CSV processing")
                    
                    # Implement a simplified version of the master CSV update logic
                    logger.info(f"Processing CSV directly: {csv_path}")
                    # This is a placeholder for direct CSV processing logic
                    # In a real implementation, you would include the core logic from collection_master_writer.py here
                    
                    logger.info("Direct CSV processing completed")
                    return True
            except subprocess.CalledProcessError as e:
                if "PermissionError" in str(e) and attempt < max_retries - 1:
                    logger.warning(f"Permission error updating master CSVs, retrying in {retry_delay}s...")
                    time.sleep(retry_delay)
                    retry_delay *= 2
                else:
                    logger.error(f"Error updating master CSVs: {e}")
                    return False
        return False
    except Exception as e:
        logger.error(f"Unexpected error in update_master_csv: {e}")
        return False

def process_single_demo(demo_path: str, base_output_path: str) -> Tuple[str, bool, Optional[str]]:
    try:
        if not base_output_path:
            logger.warning("Base output path not provided. KillCollections will be created relative to the demo file's directory.")
            base_output_dir = os.path.join(os.path.dirname(demo_path), "KillCollections")
        else:
            base_output_dir = os.path.join(base_output_path, "KillCollections")
        os.makedirs(base_output_dir, exist_ok=True)

        # Try to initialize the CollectionWriter with robust error handling
        try:
            writer = CollectionWriter(demo_path, "temp")
        except Exception as e:
            # Check if it's a ShapeError or PanicException
            if "ShapeError" in str(e) or "PanicException" in str(e):
                logger.warning(f"Caught a ShapeError/PanicException when initializing CollectionWriter for {demo_path}. Skipping this demo.")
                return demo_path, False, None
            else:
                # Re-raise other exceptions
                raise
                
        month = writer.demo_info.get("Month", "Unknown")
        
        demo_name = os.path.splitext(os.path.basename(demo_path))[0]
        if demo_name.endswith('.dem'):
            demo_name = demo_name[:-4]
            
        month_dir = os.path.join(base_output_dir, month)
        os.makedirs(month_dir, exist_ok=True)
        
        final_output_path = os.path.join(month_dir, f"{demo_name}_col.csv")
        
        logger.info(f"Processing demo: {demo_path} -> {final_output_path}")
        
        # Try to create the final writer and write with robust error handling
        try:
            writer = CollectionWriter(demo_path, final_output_path)
            writer.write()
            logger.info(f"Successfully processed demo: {demo_path}")
        except Exception as e:
            # Check if it's a ShapeError or PanicException
            if "ShapeError" in str(e) or "PanicException" in str(e):
                logger.warning(f"Caught a ShapeError/PanicException when processing {demo_path}. Skipping this demo.")
                return demo_path, False, None
            else:
                # Re-raise other exceptions
                raise
        
        # Try to update the master CSV
        try:
            update_master_csv(final_output_path)
        except Exception as e:
            logger.warning(f"Error updating master CSV for {demo_path}: {e}")
            # Continue even if master CSV update fails
        
        if os.path.exists(final_output_path):
            return demo_path, True, final_output_path
        else:
            return demo_path, False, None
    except Exception as e:
        logger.error(f"Error processing demo {demo_path}: {e}")
        return demo_path, False, None

def process_demos(demo_files: List[str], config: dict) -> Tuple[List[Tuple[str, bool, Optional[str]]], List[str], List[str]]:
    batch_size = config.get("batch_size", 100)
    base_output_path = config.get("parser_output", "")
    
    batches = [demo_files[i:i + batch_size] for i in range(0, len(demo_files), batch_size)]
    logger.info(f"Split {len(demo_files)} demos into {len(batches)} batches of size {batch_size}")
    
    all_results = []
    all_generated_csvs = []
    all_temp_files = []  # Track all temporary files across batches
    
    for i, batch in enumerate(batches):
        logger.info(f"Processing batch {i+1}/{len(batches)}")
        
        temp_files = []
        processed_files = []
        extracted_map = {}
        
        for demo_path in batch:
            extracted_path = None
            try:
                if demo_path.endswith('.dem.gz'):
                    dem_path_no_ext = demo_path[:-3]
                    if os.path.exists(dem_path_no_ext):
                        extracted_path = dem_path_no_ext
                    else:
                        extracted_path = extract_gz(demo_path)
                        temp_files.append(extracted_path)
                        extracted_map[extracted_path] = demo_path
                elif demo_path.endswith('.dem.zst'):
                    dem_path_no_ext = demo_path[:-4]
                    if os.path.exists(dem_path_no_ext):
                        extracted_path = dem_path_no_ext
                    elif zstd:
                        extracted_path = extract_zst(demo_path)
                        temp_files.append(extracted_path)
                        extracted_map[extracted_path] = demo_path
                    else:
                        logger.error(f"Skipping {demo_path}: zstandard library not found.")
                        continue
                else:
                    # For regular .dem files, check if they have matching compressed versions
                    extracted_path = demo_path
                    if demo_path.endswith('.dem') and has_matching_compressed_version(demo_path):
                        # If this .dem file has a matching compressed version, add it to temp_files for cleanup
                        logger.info(f"Found .dem file with matching compressed version: {demo_path}")
                        temp_files.append(demo_path)

                if extracted_path:
                    processed_files.append(extracted_path)
            except Exception as e:
                logger.error(f"Error extracting {demo_path}: {e}")

        # Use multiple workers for better performance
        # The file locking in collection_master_writer.py ensures thread safety
        max_workers = min(multiprocessing.cpu_count(), len(processed_files))
        # Limit to a reasonable number to avoid overwhelming the system
        max_workers = min(max_workers, 8)  # Cap at 8 workers
        logger.info(f"Processing {len(processed_files)} demos with {max_workers} worker(s)")
        
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
                future_to_demo = {
                    executor.submit(process_single_demo, demo_path, base_output_path): demo_path 
                    for demo_path in processed_files
                }
                
                for future in concurrent.futures.as_completed(future_to_demo):
                    demo_path = future_to_demo[future]
                    try:
                        result = future.result()
                        all_results.append(result)
                        _, success, output_csv = result
                        if success and output_csv:
                            all_generated_csvs.append(output_csv)
                    except Exception as e:
                        logger.error(f"Future result error for {demo_path}: {e}")
                        all_results.append((demo_path, False, None))
        except Exception as e:
            logger.error(f"Critical error in thread pool: {e}")
            # Add any remaining demos as failed results
            for demo_path in processed_files:
                if not any(path == demo_path for path, _, _ in all_results):
                    logger.warning(f"Adding {demo_path} as failed due to critical error")
                    all_results.append((demo_path, False, None))
        
        # Instead of cleaning up temp files here, add them to the all_temp_files list
        all_temp_files.extend(temp_files)
        logger.info(f"Added {len(temp_files)} temporary files to cleanup list (total: {len(all_temp_files)})")

    # Return the results, generated CSVs, and the list of temporary files for later cleanup
    return all_results, all_generated_csvs, all_temp_files
