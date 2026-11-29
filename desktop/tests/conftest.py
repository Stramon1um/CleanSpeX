import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("MPLBACKEND", "Agg")

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import pandas as pd  # noqa: E402
import pytest  # noqa: E402

REPO = HERE.parent.parent
EXAMPLE = REPO / "tests" / "data" / "example_planteye.csv"
R_REF = HERE / "data" / "r_reference"
SICK = "1:6:3"


@pytest.fixture(scope="session")
def example():
    from cleanspex.core.planteye import read_planteye
    return read_planteye(EXAMPLE)


@pytest.fixture(scope="session")
def daily(example):
    from cleanspex.core.daily import daily_mean_per_plant
    return daily_mean_per_plant(example.raw, example.parameters)


@pytest.fixture
def csv_file(tmp_path):
    counter = {"n": 0}

    def make(lines: list[str] | bytes) -> Path:
        counter["n"] += 1
        f = tmp_path / f"f{counter['n']}.csv"
        if isinstance(lines, bytes):
            f.write_bytes(lines)
        else:
            f.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return f

    return make


def r_reference(name: str) -> pd.DataFrame:
    return pd.read_csv(R_REF / name, dtype={"unit": str, "treatment": str, "genotype": str},
                       keep_default_na=True)
