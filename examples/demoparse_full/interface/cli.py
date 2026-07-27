import argparse

def parse_arguments():
    """
    Parses command-line arguments for the processing application.
    
    Returns:
        argparse.Namespace: An object containing the parsed arguments.
    """
    parser = argparse.ArgumentParser(
        description="Process CS:GO demo files and kill collections into tick-by-tick data.",
        formatter_class=argparse.RawTextHelpFormatter
    )
    
    parser.add_argument(
        "input_paths", 
        nargs="*", 
        help="One or more paths to demo files (.dem, .gz, .zst), kill collection CSVs, or .txt files with file lists."
    )
    
    # --- TickByTick Processing Arguments ---
    tick_group = parser.add_argument_group('Tick-by-Tick Processing')
    tick_group.add_argument("--padding", type=str, help="Ticks to pad before/after a collection, or 'all' for the full round. Overrides config.")
    tick_group.add_argument("--track-all-players", type=int, choices=[0, 1], help="Track all players (1) or just the killer (0). Overrides config.")
    tick_group.add_argument("--collection-nums", help="Comma-separated list of specific collection numbers to process (e.g., '1,3,5').")

    # --- Collection Type Filtering ---
    filter_group = parser.add_argument_group('Collection Type Filtering (mutually exclusive with --collection-type)')
    filter_group.add_argument("--ace", action="store_true", help="Process only ACE collections.")
    filter_group.add_argument("--quad", action="store_true", help="Process only QUAD collections.")
    filter_group.add_argument("--triple", action="store_true", help="Process only TRIPLE collections.")
    filter_group.add_argument("--multi", action="store_true", help="Process only MULTI collections.")
    filter_group.add_argument("--double", action="store_true", help="Process only DOUBLE collections.")
    filter_group.add_argument("--single", action="store_true", help="Process only SINGLE collections.")
    filter_group.add_argument("--all-types", action="store_true", help="Process all collection types (overrides config).")
    filter_group.add_argument("--collection-type", help="Process a single collection type (e.g., 'ACE'). Overridden by specific flags like --ace.")

    # --- General Arguments ---
    general_group = parser.add_argument_group('General')
    general_group.add_argument("--output-dir", help="Override the default output directory specified in config.ini.")
    general_group.add_argument("--file-list", help="Path to a text file containing a list of files to process.")
    general_group.add_argument("--autoclose", action="store_true", help="Automatically close the application when processing is complete.")

    return parser.parse_args()
