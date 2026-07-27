filename = r"src\demoparser_rust\src\tick_by_tick\collection_processor.rs"
try:
    with open(filename, 'r') as f:
        lines = f.readlines()
        if len(lines) >= 313:
            print(f"Line 313: {lines[312].strip()}")
            # Print context
            start = max(0, 308)
            end = min(len(lines), 318)
            for i in range(start, end):
                 print(f"{i+1}: {lines[i].strip()}")
        else:
            print(f"File has only {len(lines)} lines.")
except Exception as e:
    print(f"Error: {e}")
