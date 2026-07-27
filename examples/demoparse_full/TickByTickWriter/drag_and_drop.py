"""
Backward compatibility wrapper for Tick_DragDrop.py.
This file imports and re-exports all functionality from the new location.
"""

import sys
import os

# Add parent directory to path to allow importing from one level up
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Import all functionality from the new location
from Tick_DragDrop import (
    get_month_from_csv,
    process_single_file,
    process_files,
    main
)

# If this file is run directly, call the main function
if __name__ == "__main__":
    main()
