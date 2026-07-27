#!/usr/bin/env python3
"""
Debug script to test specific properties and show exact data
"""

import sys
import os

# Add the Python library to path
sys.path.append(r'C:\demoparser\src\python\target\release')

try:
    from demoparser2 import DemoParser
    import pandas as pd
    
    def debug_properties():
        demo_path = r"D:\test4\1-1b284e17-e8de-4644-bf3d-19c705f5a08b.dem"
        
        print("=== Debugging Tick-Specific Team Properties ===")
        print(f"Demo: {demo_path}")
        print()
        
        parser = DemoParser(demo_path)
        
        # Test the exact properties that showed team changes
        test_props = [
            "CCSPlayerController.m_iTeamNum",
            "CCSPlayerPawn.m_iTeamNum",
            "steamid",
            "name"
        ]
        
        # Test both ticks
        test_ticks = [14268, 112760]
        
        for tick in test_ticks:
            print(f"=== Tick {tick} ===")
            try:
                df = parser.parse_ticks(test_props, ticks=[tick])
                print(f"Dataframe shape: {df.shape}")
                print(f"Columns: {list(df.columns)}")
                
                if not df.empty:
                    print("\nFirst 5 rows:")
                    print(df.head())
                    
                    print(f"\nUnique values in CCSPlayerController.m_iTeamNum:")
                    if 'CCSPlayerController.m_iTeamNum' in df.columns:
                        print(df['CCSPlayerController.m_iTeamNum'].value_counts())
                    
                    print(f"\nUnique values in CCSPlayerPawn.m_iTeamNum:")
                    if 'CCSPlayerPawn.m_iTeamNum' in df.columns:
                        print(df['CCSPlayerPawn.m_iTeamNum'].value_counts())
                        
                    print(f"\nSample team assignments:")
                    for i, row in df.head().iterrows():
                        steamid = row.get('steamid', 'N/A')
                        name = row.get('name', 'N/A')
                        team_ctrl = row.get('CCSPlayerController.m_iTeamNum', 'N/A')
                        team_pawn = row.get('CCSPlayerPawn.m_iTeamNum', 'N/A')
                        print(f"  {name} ({steamid}): Controller={team_ctrl}, Pawn={team_pawn}")
                        
                else:
                    print("No data returned!")
                    
            except Exception as e:
                print(f"Error: {e}")
            
            print()
        
        # Also test what happens if we request a broader range of ticks
        print("=== Testing Tick Range ===")
        try:
            df = parser.parse_ticks(test_props, ticks=[14268, 14269, 14270])
            print(f"Multiple ticks dataframe shape: {df.shape}")
            if not df.empty:
                print("Tick distribution:")
                print(df['tick'].value_counts())
        except Exception as e:
            print(f"Error with multiple ticks: {e}")

    if __name__ == "__main__":
        debug_properties()
        
except ImportError as e:
    print(f"Error importing demoparser2: {e}")
    print("Make sure the Python library is built and accessible.")
except Exception as e:
    print(f"Error: {e}")
