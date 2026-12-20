"""training/6_merge_lora.py: var olan çıktı klasörünün üzerine yazılmaz. Merge'ün kendisi peft'in merge_and_unload'ı."""

import importlib

import pytest

merge_lora = importlib.import_module("training.6_merge_lora")


def test_existing_output_is_not_overwritten(tmp_path):
    (tmp_path / "out").mkdir()
    with pytest.raises(FileExistsError):
        merge_lora.merge(tmp_path / "model", tmp_path / "lora", tmp_path / "out")
