"""
Backward compatibility wrapper for Collection_DragDrop.py.
This file imports and re-exports all functionality from the new location.
"""

import sys
import os

# Add parent directory to path to allow importing from one level up
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Import all functionality from the new location
from Collection_DragDrop import (
    process_demo,
    extract_gz,
    get_demo_files,
    process_demos_in_parallel,
    main
)

# If this file is run directly, call the main function
if __name__ == "__main__":
    main()
