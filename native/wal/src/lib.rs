use pyo3::{exceptions::PyValueError, prelude::*};

/// SQLite WAL checksum, continued from the previous frame's two sums.
#[pyfunction]
fn checksum(data: &[u8], little_endian: bool, mut a: u32, mut b: u32) -> PyResult<(u32, u32)> {
    let mut pairs = data.chunks_exact(8);
    let decode = if little_endian {
        u32::from_le_bytes
    } else {
        u32::from_be_bytes
    };
    for pair in &mut pairs {
        let x = decode(pair[..4].try_into().unwrap());
        let y = decode(pair[4..].try_into().unwrap());
        a = a.wrapping_add(x).wrapping_add(b);
        b = b.wrapping_add(y).wrapping_add(a);
    }
    if !pairs.remainder().is_empty() {
        return Err(PyValueError::new_err("Incomplete WAL word pair"));
    }
    Ok((a, b))
}

#[pymodule]
fn hlv_wal(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(checksum, module)?)
}
