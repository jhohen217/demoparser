use crate::error::DemoHeaderError;
use std::collections::HashMap;
use csgoproto::{CDemoFileHeader, EDemoCommands};
use prost::Message;
use serde::Serialize;
use snap::raw::{decompress_len, Decoder as SnapDecoder};

const HEADER_ENDS_AT_BYTE: usize = 16;

#[derive(Debug, Serialize)]
pub struct HeaderOutput {
    pub header: HashMap<String, serde_json::Value>,
}

#[derive(Debug)]
struct Frame {
    pub size: usize,
    pub is_compressed: bool,
    pub demo_cmd: EDemoCommands,
}

pub struct DemoHeaderParser {
    ptr: usize,
}

impl DemoHeaderParser {
    pub fn new() -> Self {
        Self { ptr: 0 }
    }

    pub fn parse_header(&mut self, demo_bytes: &[u8]) -> Result<HeaderOutput, DemoHeaderError> {
        // Validate the demo file header
        self.validate_demo_header(demo_bytes)?;
        self.ptr = HEADER_ENDS_AT_BYTE;

        let mut reusable_buffer = vec![0_u8; 100_000];

        // Loop through frames to find the header
        loop {
            let frame = self.read_frame(demo_bytes)?;
            
            let bytes = self.slice_packet_bytes(demo_bytes, frame.size)?;
            let bytes = self.decompress_if_needed(&mut reusable_buffer, bytes, &frame)?;
            self.ptr += frame.size;

            if frame.demo_cmd == EDemoCommands::DemFileHeader {
                let header_data = self.parse_file_header(bytes)?;
                return Ok(HeaderOutput { header: header_data });
            }

            if frame.demo_cmd == EDemoCommands::DemStop {
                if let Ok(header_data) = self.parse_file_header(bytes) {
                    return Ok(HeaderOutput { header: header_data });
                }
                // Continue to look for more frames
            }
        }
    }

    fn validate_demo_header(&self, demo_bytes: &[u8]) -> Result<(), DemoHeaderError> {
        if demo_bytes.len() < 16 {
            return Err(DemoHeaderError::OutOfBytes);
        }

        match std::str::from_utf8(&demo_bytes[..8]) {
            Ok("PBDEMS2\0") => Ok(()),
            Ok("HL2DEMO\0") => Err(DemoHeaderError::Source1Demo),
            _ => Err(DemoHeaderError::UnknownFile),
        }
    }

    fn read_frame(&mut self, demo_bytes: &[u8]) -> Result<Frame, DemoHeaderError> {
        let cmd = self.read_varint(demo_bytes)?;
        let _tick = self.read_varint(demo_bytes)?; // Read but don't use
        let size = self.read_varint(demo_bytes)?;

        let msg_type = cmd & !64;
        let is_compressed = (cmd & 64) == 64;
        let demo_cmd = self.demo_cmd_from_int(msg_type as i32)?;

        Ok(Frame {
            size: size as usize,
            is_compressed,
            demo_cmd,
        })
    }

    fn demo_cmd_from_int(&self, cmd: i32) -> Result<EDemoCommands, DemoHeaderError> {
        match cmd {
            0 => Ok(EDemoCommands::DemError),
            1 => Ok(EDemoCommands::DemStop),
            2 => Ok(EDemoCommands::DemFileHeader),
            3 => Ok(EDemoCommands::DemFileInfo),
            4 => Ok(EDemoCommands::DemSyncTick),
            5 => Ok(EDemoCommands::DemSendTables),
            6 => Ok(EDemoCommands::DemClassInfo),
            7 => Ok(EDemoCommands::DemStringTables),
            8 => Ok(EDemoCommands::DemPacket),
            9 => Ok(EDemoCommands::DemSignonPacket),
            10 => Ok(EDemoCommands::DemConsoleCmd),
            11 => Ok(EDemoCommands::DemCustomData),
            12 => Ok(EDemoCommands::DemCustomDataCallbacks),
            13 => Ok(EDemoCommands::DemUserCmd),
            14 => Ok(EDemoCommands::DemFullPacket),
            15 => Ok(EDemoCommands::DemSaveGame),
            16 => Ok(EDemoCommands::DemSpawnGroups),
            17 => Ok(EDemoCommands::DemAnimationData),
            18 => Ok(EDemoCommands::DemAnimationHeader),
            19 => Ok(EDemoCommands::DemMax),
            _ => Err(DemoHeaderError::MalformedMessage),
        }
    }

    fn read_varint(&mut self, demo_bytes: &[u8]) -> Result<u32, DemoHeaderError> {
        let mut result: u32 = 0;
        let mut count: u8 = 0;
        loop {
            if count >= 5 {
                return Ok(result);
            }
            let b = match demo_bytes.get(self.ptr) {
                Some(b) => *b as u32,
                None => return Err(DemoHeaderError::OutOfBytes),
            };
            self.ptr += 1;
            result |= (b & 127) << (7 * count);
            count += 1;
            if b & 0x80 == 0 {
                break;
            }
        }
        Ok(result)
    }

    fn slice_packet_bytes<'a>(&mut self, demo_bytes: &'a [u8], frame_size: usize) -> Result<&'a [u8], DemoHeaderError> {
        if self.ptr + frame_size >= demo_bytes.len() {
            return Err(DemoHeaderError::OutOfBytes);
        }
        Ok(&demo_bytes[self.ptr..self.ptr + frame_size])
    }

    fn decompress_if_needed<'b>(&mut self, buf: &'b mut Vec<u8>, possibly_compressed_bytes: &'b [u8], frame: &Frame) -> Result<&'b [u8], DemoHeaderError> {
        if !frame.is_compressed {
            return Ok(possibly_compressed_bytes);
        }

        let needed_len = decompress_len(possibly_compressed_bytes)
            .map_err(|e| DemoHeaderError::DecompressionFailure(e.to_string()))?;
        
        if buf.len() < needed_len {
            buf.resize(needed_len, 0);
        }

        match SnapDecoder::new().decompress(possibly_compressed_bytes, buf) {
            Ok(idx) => Ok(&buf[..idx]),
            Err(e) => Err(DemoHeaderError::DecompressionFailure(e.to_string())),
        }
    }

    fn parse_file_header(&self, bytes: &[u8]) -> Result<HashMap<String, serde_json::Value>, DemoHeaderError> {
        let header = CDemoFileHeader::decode(bytes)
            .map_err(|_| DemoHeaderError::MalformedMessage)?;

        let mut header_map = HashMap::new();
        
        header_map.insert("demo_file_stamp".to_string(), serde_json::Value::String(header.demo_file_stamp.clone()));
        header_map.insert("demo_version_guid".to_string(), serde_json::Value::String(header.demo_version_guid().to_string()));
        header_map.insert("network_protocol".to_string(), serde_json::Value::String(header.network_protocol().to_string()));
        header_map.insert("server_name".to_string(), serde_json::Value::String(header.server_name().to_string()));
        header_map.insert("client_name".to_string(), serde_json::Value::String(header.client_name().to_string()));
        header_map.insert("map_name".to_string(), serde_json::Value::String(header.map_name().to_string()));
        header_map.insert("game_directory".to_string(), serde_json::Value::String(header.game_directory().to_string()));
        header_map.insert("fullpackets_version".to_string(), serde_json::Value::String(header.fullpackets_version().to_string()));
        header_map.insert("allow_clientside_entities".to_string(), serde_json::Value::Bool(header.allow_clientside_entities()));
        header_map.insert("allow_clientside_particles".to_string(), serde_json::Value::Bool(header.allow_clientside_particles()));
        header_map.insert("addons".to_string(), serde_json::Value::String(header.addons().to_string()));
        header_map.insert("demo_version_name".to_string(), serde_json::Value::String(header.demo_version_name().to_string()));

        Ok(header_map)
    }
}
