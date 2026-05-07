def test_package_importable_with_main():
    from cdo.web_mcp import main
    assert callable(main)
