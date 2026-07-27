import configparser
import os
import sys
from typing import Dict, Any, Optional
from .logger import get_logger

# Set up logger
logger = get_logger(__file__)

class ConfigCache:
    """
    Singleton class for caching configuration settings.
    Loads the config file once and provides access to its contents.
    """
    _instance = None
    _config: configparser.ConfigParser = configparser.ConfigParser()
    _loaded: bool = False
    
    @staticmethod
    def get_executable_dir() -> str:
        """
        Get the directory of the current executable.
        
        Returns:
            str: Path to the directory containing the executable
        """
        if getattr(sys, 'frozen', False):
            # Running as compiled executable
            return os.path.dirname(sys.executable)
        else:
            # Running as script
            return os.path.dirname(os.path.abspath(sys.argv[0]))
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(ConfigCache, cls).__new__(cls)
        return cls._instance
    
    def load_config(self, force_reload: bool = False) -> configparser.ConfigParser:
        """
        Load configuration from config.ini file.
        Looks for a config.ini in the same directory as the executable.
        
        Args:
            force_reload (bool): Force reload the config even if already loaded
            
        Returns:
            configparser.ConfigParser: Configuration settings
        """
        if self._loaded and not force_reload:
            return self._config
            
        try:
            # Find config.ini in the same directory as the executable
            exe_dir = self.get_executable_dir()
            local_config_path = os.path.join(exe_dir, "config.ini")
            
            if os.path.exists(local_config_path):
                logger.info(f"Using config file: {local_config_path}")
                self._config = configparser.ConfigParser()
                self._config.read(local_config_path)
                self._loaded = True
                return self._config
            
            # If config file doesn't exist
            logger.warning(f"Config file not found at {local_config_path}")
            self._config = configparser.ConfigParser()
            self._loaded = True
            return self._config
        except Exception as e:
            logger.error(f"Error loading config file: {e}")
            self._config = configparser.ConfigParser()
            self._loaded = True
            return self._config
    
    def get(self, section: str, option: str, fallback: Any = None) -> Any:
        """
        Get a configuration value by section and option.
        
        Args:
            section (str): Configuration section
            option (str): Configuration option
            fallback (Any): Default value if not found
            
        Returns:
            Any: Configuration value or fallback
        """
        if not self._loaded:
            self.load_config()
            
        return self._config.get(section, option, fallback=fallback)
    
    def get_project_setting(self, project_key: str, fallback: Any = None) -> Any:
        """
        Get a project-specific setting.
        
        Args:
            project_key (str): Project setting key
            fallback (Any): Default value if key not found
            
        Returns:
            Any: Project setting value or fallback
        """
        return self.get("project", project_key, fallback=fallback)

# Create a global instance for easy import
config = ConfigCache()

def get_config() -> ConfigCache:
    """
    Get the global ConfigCache instance.
    
    Returns:
        ConfigCache: Global config cache instance
    """
    return config
