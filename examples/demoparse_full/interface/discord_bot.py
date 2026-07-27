import subprocess
import json
import sys
import os
from interface.utils.logger import get_logger

logger = get_logger("discord_bot_interface")

def run_parser_from_bot(input_path: str, extra_args: list = None):
    """
    Simulates a Discord bot calling the main parser script as a subprocess.
    
    Args:
        input_path (str): The path to the file or directory to process.
        extra_args (list, optional): A list of additional command-line arguments.
        
    Returns:
        dict: The parsed JSON output from the script.
    """
    if extra_args is None:
        extra_args = []
        
    # Construct the command to run the main interface
    # This assumes the script is being run from the 'demoparse_full' directory
    script_path = os.path.join("interface", "main.py")
    
    command = [
        sys.executable,
        script_path,
        input_path
    ] + extra_args
    
    logger.info(f"Bot is executing command: {' '.join(command)}")
    
    try:
        # Execute the command
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True
        )
        
        # Capture the output
        stdout, stderr = process.communicate()
        
        if process.returncode != 0:
            logger.error("Script execution failed.")
            logger.error(f"Stderr: {stderr}")
            return {"success": False, "message": "Script execution failed.", "error": stderr}
            
        # The main script should print JSON, but we've built it to be a logger right now.
        # For a real implementation, main.py would need to print a JSON summary at the end.
        # Here, we'll simulate a successful result based on the log output.
        logger.info("Script executed successfully.")
        logger.info(f"Stdout: {stdout}")
        
        # In a real scenario, you would parse the JSON from stdout:
        # return json.loads(stdout)
        
        return {
            "success": True, 
            "message": "Processing task completed. See logs for details.",
            "output_log": stdout
        }

    except Exception as e:
        logger.error(f"An exception occurred while trying to run the parser: {e}")
        return {"success": False, "message": str(e)}

if __name__ == '__main__':
    # This is an example of how the bot would use this interface
    
    # Example 1: Process a directory of demos, running the full chain
    logger.info("--- EXAMPLE 1: Processing a directory of demos (full chain) ---")
    # This path would be provided by the Discord user
    example_input_path = "C:\\path\\to\\your\\demos" 
    run_parser_from_bot(example_input_path)
    
    # Example 2: Process a single kill collection CSV, specifying a mode
    logger.info("\n--- EXAMPLE 2: Processing a kill collection CSV with specific args ---")
    example_csv_path = "C:\\path\\to\\your\\kill_collection.csv"
    extra_arguments = ["--mode", "1", "--padding", "500"]
    run_parser_from_bot(example_csv_path, extra_args=extra_arguments)
