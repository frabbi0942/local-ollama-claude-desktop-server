import re

import cdo


def test_package_importable():
    assert re.match(r"^\d+\.\d+\.\d+(?:a\d+|b\d+|rc\d+)?$", cdo.__version__), \
        f"unexpected version format: {cdo.__version__}"
