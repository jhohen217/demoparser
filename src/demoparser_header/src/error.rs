use std::fmt;

#[derive(Debug)]
pub enum DemoHeaderError {
    OutOfBytes,
    MalformedMessage,
    DecompressionFailure(String),
    UnknownFile,
    Source1Demo,
    HeaderNotFound,
    IoError(std::io::Error),
}

impl fmt::Display for DemoHeaderError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            DemoHeaderError::OutOfBytes => write!(f, "Ran out of bytes while parsing"),
            DemoHeaderError::MalformedMessage => write!(f, "Malformed message in demo file"),
            DemoHeaderError::DecompressionFailure(msg) => write!(f, "Decompression failed: {}", msg),
            DemoHeaderError::UnknownFile => write!(f, "Unknown file format"),
            DemoHeaderError::Source1Demo => write!(f, "Source 1 demo files are not supported"),
            DemoHeaderError::HeaderNotFound => write!(f, "Header not found in demo file"),
            DemoHeaderError::IoError(e) => write!(f, "IO error: {}", e),
        }
    }
}

impl std::error::Error for DemoHeaderError {}

impl From<std::io::Error> for DemoHeaderError {
    fn from(error: std::io::Error) -> Self {
        DemoHeaderError::IoError(error)
    }
}
