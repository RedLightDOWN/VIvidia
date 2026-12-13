//! The replacement `191ecaed66eea3b1` reads and marks the R32_UINT sun shadow tile list:
//! its view is `RWBuffer<uint>` and its read and store helpers move the packed words as
//! they are, with no `asfloat` or `asuint` conversion of the bits. A float view of the
//! list compiles and validates, so only a test of the source catches one coming back.

const CLASSIFY: &str = include_str!("../../../shaders/replace/191ecaed66eea3b1.compute.hlsl");

/// The non-comment lines of a source, trimmed.
fn code(src: &str) -> Vec<&str> {
    src.lines()
        .map(str::trim)
        .filter(|l| !l.is_empty() && !l.starts_with("//"))
        .collect()
}

/// The one line that starts with `prefix`.
fn line<'a>(lines: &[&'a str], prefix: &str) -> &'a str {
    let mut found = lines.iter().copied().filter(|l| l.starts_with(prefix));
    let first = found.next().unwrap_or_else(|| panic!("no line starts with {prefix:?}"));
    assert!(found.next().is_none(), "more than one line starts with {prefix:?}");
    first
}

#[test]
fn the_classifier_reads_and_marks_the_tile_list_as_unsigned_words() {
    let lines = code(CLASSIFY);
    assert_eq!(
        line(&lines, "RWBuffer<"),
        "RWBuffer<uint> heap_rwbuffer(uint i) { RWBuffer<uint> r = ResourceDescriptorHeap[i]; return r; }",
        "the classifier's view of the tile list"
    );
    assert_eq!(
        line(&lines, "uint typed_rw_x("),
        "uint typed_rw_x(uint e, uint i) { return heap_rwbuffer(min(e, NULL_SLOT))[min(i, MAX_INDEX)]; }",
        "the classifier's read of a tile word"
    );
    assert_eq!(
        line(&lines, "void typed_rw_store("),
        "void typed_rw_store(uint e, uint i, uint w) { heap_rwbuffer(min(e, NULL_SLOT))[min(i, MAX_INDEX)] = w; }",
        "the classifier's store of a tile word"
    );
    let all = lines.join("\n");
    assert!(!all.contains("RWBuffer<float4>"), "a float4 typed view");
    assert!(!all.contains("asfloat(uint4(w,"), "a word replicated into floats");
}