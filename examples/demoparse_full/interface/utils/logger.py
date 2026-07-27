import logging
import os
import datetime
from typing import Optional

class Logger:
    """
    Centralized logging utility for demoparser modules.
    Provides consistent logging with configurable verbosity.
    """
    
    # Log levels
    DEBUG = logging.DEBUG
    INFO = logging.INFO
    WARNING = logging.WARNING
    ERROR = logging.ERROR
    
    @staticmethod
    def setup_logger(name: str, log_file: Optional[str] = None, level: int = logging.INFO) -> logging.Logger:
        """
        Set up a logger with the specified name, log file, and level.
        
        Args:
            name (str): Logger name
            log_file (Optional[str]): Path to log file. If None, logs to console only.
            level (int): Logging level (DEBUG, INFO, WARNING, ERROR)
            
        Returns:
            logging.Logger: Configured logger
        """
        # Create logger
        logger = logging.getLogger(name)
        logger.setLevel(level)
        
        # Remove existing handlers to avoid duplicates
        if logger.handlers:
            logger.handlers.clear()
        
        # Create formatter
        formatter = logging.Formatter('%(asctime)s [%(levelname)s] %(message)s', 
                                     datefmt='%Y-%m-%d %H:%M:%S')
        
        # Create console handler
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)
        
        # Create file handler if log_file is provided
        if log_file:
            # Ensure log directory exists
            log_dir = os.path.dirname(log_file)
            if log_dir and not os.path.exists(log_dir):
                os.makedirs(log_dir, exist_ok=True)
                
            file_handler = logging.FileHandler(log_file)
            file_handler.setFormatter(formatter)
            logger.addHandler(file_handler)
        
        return logger

def get_logger(name: str, log_to_file: bool = True, level: int = logging.INFO) -> logging.Logger:
    """
    Get a configured logger for a module.
    
    Args:
        name (str): Module name (used as logger name)
        log_to_file (bool): Whether to log to a file
        level (int): Logging level
        
    Returns:
        logging.Logger: Configured logger
    """
    # Generate log file name with timestamp if logging to file
    log_file = None
    if log_to_file:
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        script_name = os.path.basename(name).replace('.py', '')
        log_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "logs")
        log_file = os.path.join(log_dir, f"{script_name}_{timestamp}.log")
    
    return Logger.setup_logger(name, log_file, level)
