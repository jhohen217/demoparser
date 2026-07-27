import os
from .utils.config_cache import get_config
from .utils.logger import get_logger

logger = get_logger(__file__)

def load_app_config():
    """
    Loads all necessary configuration from the config.ini file.
    
    Returns:
        dict: A dictionary containing configuration values.
    """
    config = get_config()
    
    # Default values
    settings = {
        "parser_output": "",
        "batch_size": 100,
        "csv_mode": 1,  # Default to 1 (full chain)
        "tick_padding": 256,
        "tick_track_all_players": 0,
        "enabled_collections": {
            "Aces": True,
            "Quads": True,
            "Triples": True,
            "Multi": True,
            "Singles": True,
            "Doubles": True
        }
    }
    
    try:
        config_parser = config.load_config()
        
        if config_parser.has_section('Paths'):
            settings['parser_output'] = config.get('Paths', 'ParserOutput', fallback="")
            
        if config_parser.has_section('Downloader'):
            settings['batch_size'] = int(config.get('Downloader', 'batch_size', fallback="100"))
            
        if config_parser.has_section('Parser'):
            settings['csv_mode'] = int(config.get('Parser', 'csv_mode', fallback="1"))
            
            # Handle PadTicks - can be a number or "all"
            pad_ticks_value = config.get("Parser", "PadTicks", fallback="256")
            if pad_ticks_value.lower() == "all":
                settings['tick_padding'] = "all"
            else:
                try:
                    pad_ticks_int = int(pad_ticks_value)
                    # If PadTicks is 0, interpret it as "all" (process full round)
                    if pad_ticks_int == 0:
                        settings['tick_padding'] = "all"
                    else:
                        settings['tick_padding'] = pad_ticks_int
                except ValueError as e:
                    logger.warning(f"Invalid PadTicks value: {pad_ticks_value}. Using default 256. Error: {e}")
                    settings['tick_padding'] = 256
                    
            settings['tick_track_all_players'] = int(config.get("Parser", "TrackAllPlayers", fallback="0"))
            
            settings['enabled_collections'] = {
                "Aces": config.get("Parser", "Aces", fallback="true").lower() == "true",
                "Quads": config.get("Parser", "Quads", fallback="true").lower() == "true",
                "Triples": config.get("Parser", "Triples", fallback="true").lower() == "true",
                "Multi": config.get("Parser", "Multi", fallback="true").lower() == "true",
                "Singles": config.get("Parser", "Singles", fallback="true").lower() == "true",
                "Doubles": config.get("Parser", "Doubles", fallback="true").lower() == "true"
            }
            
    except Exception as e:
        logger.warning(f"Could not load or parse config.ini properly. Using default values. Error: {e}")
        
    # Final validation
    if not settings['parser_output']:
        logger.warning("ParserOutput path is not set in config.ini. Output paths may be relative.")
        
    return settings
