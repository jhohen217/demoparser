import pandas as pd
import numpy as np

def calculate_mouse_velocity(df: pd.DataFrame) -> pd.DataFrame:
    """
    Calculate mouse velocity from yaw changes between ticks.
    Negative values indicate leftward movement, positive values indicate rightward movement.
    
    Args:
        df (pd.DataFrame): DataFrame containing tick data with ViewYaw column
        
    Returns:
        pd.DataFrame: DataFrame with added MouseVelocity column
    """
    # Create a copy to avoid modifying the original
    df = df.copy()
    
    # Initialize MouseVelocity column with zeros
    df['MouseVelocity'] = 0.0
    
    # Group by steamid to handle multiple players
    for steamid in df['steamid'].unique():
        player_mask = df['steamid'] == steamid
        player_data = df[player_mask]
        
        # Calculate yaw changes
        yaw = player_data['ViewYaw'].values
        yaw_diff = np.diff(yaw, prepend=yaw[0])  # First value will be 0
        
        # Handle 360 degree wrapping
        # If difference is > 180, we crossed 0 going left
        # If difference is < -180, we crossed 0 going right
        yaw_diff = np.where(yaw_diff > 180, yaw_diff - 360,
                          np.where(yaw_diff < -180, yaw_diff + 360, yaw_diff))
        
        # Set velocity to yaw difference (negative = left, positive = right)
        df.loc[player_mask, 'MouseVelocity'] = yaw_diff
        
        # Set first tick's velocity to 0 since we don't have previous data
        first_tick_mask = player_mask & (df['Tick'] == df.loc[player_mask, 'Tick'].min())
        df.loc[first_tick_mask, 'MouseVelocity'] = 0
        
        # Set dead player velocity to 0
        dead_mask = player_mask & ~df['Alive'].astype(bool)
        df.loc[dead_mask, 'MouseVelocity'] = 0
    
    # Round to 2 decimal places for consistency with other velocity values
    df['MouseVelocity'] = df['MouseVelocity'].round(2)
    
    return df
