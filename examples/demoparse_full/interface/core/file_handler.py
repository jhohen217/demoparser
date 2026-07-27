import os
import re
from typing import List, Tuple, Optional
from ..utils.logger import get_logger

logger = get_logger(__file__)

def discover_files(paths: List[str]) -> Tuple[List[str], List[str], Optional[str]]:
    """
    Get all demo files and CSV files from the provided paths.
    Also processes .txt files as lists of file paths.
    
    Args:
        paths (List[str]): List of file or directory paths
        
    Returns:
        Tuple[List[str], List[str], Optional[str]]: Lists of demo files, CSV files, and detected collection type
    """
    demo_files = []
    csv_files = []
    detected_collection_type = None
    
    for path in paths:
        if os.path.isfile(path):
            if path.endswith(('.dem', '.dem.gz', '.dem.zst')):
                demo_files.append(path)
            elif path.endswith('.csv'):
                csv_files.append(path)
            elif path.endswith('.txt'):
                logger.info(f"Processing text file as file list: {path}")
                
                filename = os.path.basename(path)
                if "_" in filename:
                    potential_type = filename.split("_")[0]
                    valid_types = ["MULTI", "ACE", "QUAD", "TRIPLE", "DOUBLE", "SINGLE"]
                    if potential_type in valid_types:
                        detected_collection_type = potential_type
                        logger.info(f"Detected collection type from filename: {detected_collection_type}")
                
                try:
                    with open(path, 'r') as f:
                        content = f.read()
                    
                    content = content.replace('\r\n', '\n')
                    raw_paths = re.split(r'(\.csv)(?=C:\\)', content)
                    
                    file_paths = []
                    current_path = ""
                    for i, part in enumerate(raw_paths):
                        if part == ".csv":
                            current_path += part
                            if i + 1 < len(raw_paths) and raw_paths[i + 1].startswith("C:\\"):
                                if current_path.strip():
                                    file_paths.append(current_path.strip())
                                current_path = ""
                        elif part.startswith("C:\\"):
                            if current_path.strip():
                                file_paths.append(current_path.strip())
                            current_path = part
                        else:
                            current_path += part
                    
                    if current_path.strip():
                        file_paths.append(current_path.strip())
                    
                    with open(path, 'r') as f:
                        for line in f:
                            line = line.strip()
                            if line and line.startswith("C:\\") and line.endswith(".csv") and line not in file_paths:
                                file_paths.append(line)
                    
                    file_paths = list(set([p for p in file_paths if p.strip()]))
                    logger.info(f"Found {len(file_paths)} file paths in the text file")
                    
                    for file_path in file_paths:
                        if file_path.endswith(('.dem', '.dem.gz', '.dem.zst')):
                            demo_files.append(file_path)
                        elif file_path.endswith('.csv'):
                            csv_files.append(file_path)
                
                except Exception as e:
                    logger.error(f"Error processing text file {path}: {e}")
            else:
                logger.debug(f"Skipping unsupported file: {path}")
        elif os.path.isdir(path):
            logger.debug(f"Scanning directory: {path}")
            for root, _, filenames in os.walk(path):
                for filename in filenames:
                    full_path = os.path.join(root, filename)
                    if filename.endswith(('.dem', '.dem.gz', '.dem.zst')):
                        demo_files.append(full_path)
                    elif filename.endswith('.csv'):
                        csv_files.append(full_path)
        else:
            logger.warning(f"Path not found: {path}")
    
    return list(set(demo_files)), list(set(csv_files)), detected_collection_type
