from backend.services.filenames import safe_source_name


def test_safe_source_name_strips_directories_and_bad_chars() -> None:
    assert safe_source_name("Plant A ../../data.xlsx") == "data.xlsx"
    assert safe_source_name(r"C:\Users\x\book.xlsx") == "book.xlsx"
    assert safe_source_name("report\x00\x1f.xlsx") == "report.xlsx"
    assert safe_source_name('bad<>:"|?*.xlsx') == "bad.xlsx"
    assert safe_source_name("..") is None
    assert safe_source_name("   ") is None
    assert safe_source_name(None) is None
    assert len(safe_source_name("a" * 300 + ".xlsx") or "") == 120
