"""公開介面（api.py）：別的程式只用這裡的名稱，名稱要齊全，而且不能拖進 matplotlib、tkinter。"""

import subprocess
import sys

from astro_light_selector import api


def test_every_public_name_exists():
    assert len(api.__all__) == len(set(api.__all__))
    missing = [name for name in api.__all__ if not hasattr(api, name)]
    assert not missing
    # 匯入的公開名稱也都要列進 __all__，不然少列了沒人發現
    imported = {name for name in vars(api) if not name.startswith("_") and name != "annotations"}
    assert imported == set(api.__all__)


def test_api_works_without_matplotlib_and_tkinter():
    """在另一個行程裡擋掉這兩個套件再匯入：整個公開介面都不能用到它們。"""
    code = ("import sys\n"
            "sys.modules['matplotlib'] = None\n"
            "sys.modules['tkinter'] = None\n"
            "import astro_light_selector.api as api\n"
            "print(len(api.__all__))\n")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    assert int(done.stdout) == len(api.__all__)
