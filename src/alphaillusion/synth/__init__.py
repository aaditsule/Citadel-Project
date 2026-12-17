"""Signal-free synthetic datasets (D18, D28)."""

from alphaillusion.synth.build import SynthError, build_synth, path_dataset
from alphaillusion.synth.paths import METHODS, make_path

__all__ = ["METHODS", "SynthError", "build_synth", "make_path", "path_dataset"]
