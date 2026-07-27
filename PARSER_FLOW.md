# Demo Parser Flow

This document illustrates the two-pass architecture of the demo parser.

```mermaid
flowchart TD
    A([Start Parsing]) --> B["Input: .dem bytes"]
    B --> C[FirstPassParser::new]
    
    subgraph First_Pass [Pass 1: Lightweight Scan]
        direction TB
        C --> D[Parse Header]
        D --> E{Iterate Frames}
        E -->|FullPacket| F[Store Offset & Parse StringTables]
        E -->|SendTables| G[Parse Class Definitions]
        E -->|ClassInfo| H[Map Classes to Serializers]
        E -->|Other| I[Skip/Light Parse]
        F --> J[Next Frame]
        G --> J
        H --> J
        I --> J
        J --> E
        E -->|End of File| K[Create FirstPassOutput]
    end

    K --> L{Multithreaded?}
    
    subgraph Second_Pass_Parallel [Pass 2: Parallel Extraction]
        direction TB
        L -- Yes --> M[Split by FullPacket Offsets]
        M --> N[Worker 1]
        M --> O[Worker 2]
        M --> P[Worker N]
        
        subgraph Worker_Logic [Worker Logic]
            WL1[Jump to Offset] --> WL2[Parse FullPacket Context]
            WL2 --> WL3{Iterate Frames}
            WL3 -->|Packet| WL4[Update Entities & Events]
            WL3 -->|Other| WL5[Process messages]
            WL4 --> WL6{Next FullPacket?}
            WL5 --> WL6
            WL6 -- No --> WL3
            WL6 -- Yes --> WL7[Stop Worker]
        end
        
        N --> Worker_Logic
        O --> Worker_Logic
        P --> Worker_Logic
    end
    
    subgraph Second_Pass_Single [Pass 2: Single Threaded]
        L -- No --> S1[SecondPassParser::new]
        S1 --> S2[Parse Entire File Linearly]
    end

    Worker_Logic --> Q[Combine Outputs]
    S2 --> Q
    
    Q --> R[Post-Process Item Buys/Sells]
    R --> T([Final DemoOutput])
```

## Description

1.  **First Pass**: 
    The goal is to gather metadata and synchronization points without doing the heavy lifting of entity updates.
    -   **FullPacket Offsets**: Used to split the file for parallel processing.
    -   **SendTables/ClassInfo**: Defines the structure of game entities.
    -   **StringTables**: Initial lookup data for players and instance baselines.

2.  **Multithreading Decision**:
    Based on the requested properties and file structure, the parser decides whether to split the work.

3.  **Second Pass**:
    This is where the actual data extraction happens.
    -   **Parallel**: Workers start at a specific `FullPacket` offset, load the context (baselines, string tables) from that packet, and process subsequent ticks until they encounter the *next* `FullPacket`. This ensures no overlap and full coverage.
    -   **Single**: Process the file from start to finish.

4.  **Combination**:
    Results from all chunks (DataFrames, Event Lists) are merged into a single `DemoOutput` structure.
