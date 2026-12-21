"""Dark style colours and the GIF frame limit of scripts/build_readme_media.py."""

import importlib.util
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pytest
from matplotlib.colors import to_hex

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "build_readme_media.py"
spec = importlib.util.spec_from_file_location("build_readme_media", SCRIPT)
media = importlib.util.module_from_spec(spec)
spec.loader.exec_module(media)


@pytest.mark.parametrize("inherit", [True, False])
def test_dark_style_sets_colours(inherit):
    before = matplotlib.rcParams["figure.facecolor"]
    with media.dark_style(inherit=inherit):
        fig, ax = plt.subplots()
        ax.plot([0, 1], [0, 1])
        ax.set_title("t")
        ax.set_xlabel("x")
        ax.grid(True)
        fig.canvas.draw()
        assert to_hex(fig.get_facecolor()) == "#0d1117"
        assert to_hex(ax.get_facecolor()) == "#0d1117"
        assert to_hex(ax.title.get_color()) == "#e6edf3"
        assert to_hex(ax.xaxis.label.get_color()) == "#e6edf3"
        assert to_hex(ax.get_xticklabels()[0].get_color()) == "#e6edf3"
        assert to_hex(ax.spines["left"].get_edgecolor()) == "#e6edf3"
        assert to_hex(ax.xaxis.get_gridlines()[0].get_color()) == "#30363d"
        plt.close(fig)
    assert matplotlib.rcParams["figure.facecolor"] == before


def test_gif_writer_refuses_more_than_60_frames(tmp_path):
    frame = np.full((8, 8, 3), 255, dtype=np.uint8)
    out = tmp_path / "ok.gif"
    info = media.write_gif([frame] * 60, out)
    assert info["frames"] == 60 and out.exists()
    with pytest.raises(ValueError, match="at most 60"):
        media.write_gif([frame] * 61, tmp_path / "too_many.gif")
    assert not (tmp_path / "too_many.gif").exists()
