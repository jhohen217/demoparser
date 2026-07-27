"""
Single Kill Filter Module

This module provides functions to determine if a kill should be classified as a SINGLE.
By default, all kills return False (as requested), but this can be customized in the future
by modifying the filter_single_kill function.

Example criteria that might be used in the future:
- Headshots only
- Minimum distance threshold
- Through smoke/wall
- No-scope sniper shots
- Specific weapons only
- Movement speed/accuracy criteria
"""
from typing import List
from ..models.kill import Kill


def filter_single_kill(kill: Kill) -> bool:
    """
    Determine if a kill should be classified as a SINGLE.
    
    Args:
        kill: The Kill object to evaluate
        
    Returns:
        bool: True if the kill passes the filter, False otherwise
    """
    # Default implementation returns False as requested
    # This is a placeholder for future customization
    return False


def filter_single_collection(kills: List[Kill]) -> bool:
    """
    Determine if a collection with a single kill should be classified as a SINGLE.
    
    Args:
        kills: List containing a single Kill object
        
    Returns:
        bool: True if the collection passes the filter, False otherwise
    """
    if len(kills) != 1:
        return False
    
    return filter_single_kill(kills[0])
