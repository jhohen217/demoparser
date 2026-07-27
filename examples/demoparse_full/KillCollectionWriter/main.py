import sys
import os
import subprocess
from writers.collection_writer import CollectionWriter
from writers.collection_master_writer import process_kill_collection_csv
from interface.utils.logger import get_logger

# Set up logger
logger = get_logger(__file__)

def main():
    if len(sys.argv) != 2:
        logger.error("Usage: python main.py <demo_path>")
        logger.error("Example: python main.py demo.dem")
        sys.exit(1)

    demo_path = sys.argv[1]
    if not os.path.exists(demo_path):
        logger.error(f"Demo file not found: {demo_path}")
        sys.exit(1)

    # Generate output path based on demo name
    demo_name = os.path.splitext(os.path.basename(demo_path))[0]
    output_dir = os.path.dirname(demo_path)
    output_path = os.path.join(output_dir, f"{demo_name}_col.csv")

    try:
        writer = CollectionWriter(demo_path, output_path)
        writer.write()
        logger.info(f"Successfully wrote kill collections to {output_path}")
        
        # Update master CSVs with retry logic
        logger.info("Updating master CSVs...")
        success = process_kill_collection_csv(output_path, max_retries=3, retry_delay=1.0)
        if success:
            logger.info("Master CSVs updated successfully")
        else:
            logger.warning("Some issues occurred while updating master CSVs. Check logs for details.")
    except Exception as e:
        logger.error(f"Error processing demo: {str(e)}")
        sys.exit(1)

if __name__ == "__main__":
    main()
