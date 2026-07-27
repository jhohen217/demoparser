#!/usr/bin/env python3
"""
Discover available properties that might contain team information.
This will help us identify the right properties to parse for tick-specific team data.
"""

import sys
import os

# Add the Python library to path
sys.path.append(r'C:\demoparser\src\python\target\release')

try:
    from demoparser2 import DemoParser
    import pandas as pd
    
    def discover_team_properties():
        demo_path = r"D:\test4\1-1b284e17-e8de-4644-bf3d-19c705f5a08b.dem"
        
        print("=== Discovering Available Properties ===")
        print(f"Demo: {demo_path}")
        print()
        
        parser = DemoParser(demo_path)
        
        # Get all available properties
        fields = parser.list_updated_fields()
        print(f"Total available properties: {len(fields)}")
        print()
        
        # Filter for team-related properties
        team_props = []
        player_props = []
        
        for field in fields:
            field_lower = field.lower()
            if any(keyword in field_lower for keyword in ['team', 'side', 'terrorist', 'counter']):
                team_props.append(field)
            if any(keyword in field_lower for keyword in ['player', 'pawn', 'controller']):
                player_props.append(field)
        
        print("=== Team-Related Properties ===")
        for prop in sorted(team_props):
            print(f"  {prop}")
        print()
        
        print("=== Player-Related Properties (first 20) ===")
        for prop in sorted(player_props)[:20]:
            print(f"  {prop}")
        print()
        
        # Test parsing some basic properties at specific ticks
        print("=== Testing Basic Properties at Different Ticks ===")
        
        basic_props = [
            "steamid",
            "name", 
            "team_number",
            "m_iTeamNum",
            "CCSPlayerController.m_iTeamNum",
            "CCSPlayerPawn.m_iTeamNum"
        ]
        
        # Filter to only existing properties
        test_props = [prop for prop in basic_props if prop in fields]
        print(f"Testing properties: {test_props}")
        print()
        
        if test_props:
            # Test two different ticks
            test_ticks = [14268, 112760]
            
            for tick in test_ticks:
                print(f"--- Tick {tick} ---")
                try:
                    df = parser.parse_ticks(test_props, ticks=[tick])
                    print(f"Data shape: {df.shape}")
                    
                    if not df.empty:
                        print("Sample data:")
                        print(df.head())
                        print()
                        
                        # Check for team changes
                        if 'team_number' in df.columns:
                            print("Team distribution:")
                            print(df['team_number'].value_counts())
                            print()
                        elif 'm_iTeamNum' in df.columns:
                            print("Team distribution:")
                            print(df['m_iTeamNum'].value_counts())
                            print()
                
                except Exception as e:
                    print(f"Error parsing tick {tick}: {e}")
                    print()
        
        # List some specific property patterns
        print("=== Searching for Specific Patterns ===")
        patterns = ['TeamNum', 'Team', 'Side', 'terrorist', 'counter']
        
        for pattern in patterns:
            matching = [f for f in fields if pattern.lower() in f.lower()]
            if matching:
                print(f"Properties containing '{pattern}':")
                for prop in sorted(matching)[:10]:  # Show first 10
                    print(f"  {prop}")
                if len(matching) > 10:
                    print(f"  ... and {len(matching) - 10} more")
                print()

    if __name__ == "__main__":
        discover_team_properties()
        
except ImportError as e:
    print(f"Error importing demoparser2: {e}")
    print("Make sure the Python library is built and accessible.")
except Exception as e:
    print(f"Error: {e}")
