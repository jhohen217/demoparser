#!/usr/bin/env python3
"""
Demo Header Viewer Script

This script extracts and displays all header information from a CS:GO/CS2 demo file,
including game version details. Perfect for examining what version information is available.

Usage: python demo_header_viewer.py <demo_file_path>
"""

import sys
import json
from pathlib import Path

try:
    from demoparser2 import DemoParser
except ImportError:
    print("Error: demoparser2 not installed. Install with: pip install demoparser2")
    sys.exit(1)


def print_header_info(demo_path):
    """Extract and print all header information from a demo file."""
    
    print(f"\n{'='*60}")
    print(f"DEMO HEADER ANALYSIS")
    print(f"{'='*60}")
    print(f"Demo File: {demo_path}")
    
    try:
        # Create parser instance
        print("\nCreating parser...")
        parser = DemoParser(demo_path)
        
        # Get header information using the correct API method
        print("Extracting header...")
        header = parser.parse_header()
        
        if not header:
            print("❌ No header information found in demo file")
            return
        
        # Print all header fields
        print(f"\n{'='*40}")
        print("COMPLETE HEADER INFORMATION")
        print(f"{'='*40}")
        
        # Sort keys for consistent output
        sorted_keys = sorted(header.keys())
        
        for key in sorted_keys:
            value = header[key]
            print(f"{key:25}: {value}")
        
        # Highlight version-specific information
        print(f"\n{'='*40}")
        print("VERSION-SPECIFIC FIELDS")
        print(f"{'='*40}")
        
        version_fields = [
            "demo_version_name",
            "demo_version_guid", 
            "network_protocol",
            "demo_file_stamp",
            "game_directory",
            "fullpackets_version"
        ]
        
        found_version_fields = False
        for field in version_fields:
            if field in header:
                print(f"{field:25}: {header[field]}")
                found_version_fields = True
                
        if not found_version_fields:
            print("No version-specific fields found in header")
            
        # Pretty print the entire header as JSON
        print(f"\n{'='*40}")
        print("HEADER AS JSON")
        print(f"{'='*40}")
        print(json.dumps(header, indent=2, ensure_ascii=False))
        
        print(f"\n{'='*60}")
        print("✅ Header extraction complete!")
        print(f"{'='*60}")
        
    except Exception as e:
        print(f"❌ Error parsing demo: {e}")
        print(f"Make sure the file exists and is a valid demo file.")


def main():
    """Main function to handle command line arguments."""
    
    if len(sys.argv) != 2:
        print("Usage: python demo_header_viewer.py <demo_file_path>")
        print("\nExample:")
        print("  python demo_header_viewer.py demo.dem")
        print("  python demo_header_viewer.py 'd:/December/1-000c7846-8d63-4884-9805-223186f7018d.dem'")
        sys.exit(1)
    
    demo_path = sys.argv[1]
    
    # Check if file exists
    if not Path(demo_path).exists():
        print(f"❌ Error: Demo file not found: {demo_path}")
        sys.exit(1)
        
    print_header_info(demo_path)


if __name__ == "__main__":
    main()
