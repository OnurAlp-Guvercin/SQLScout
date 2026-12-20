"""LoRA'yı modelin ağırlıklarına katar (merge), peft'in merge_and_unload'ıyla. Çıkan klasör mlx_lm.server --model ile
agent model olur. LoRA, eğitildiği modelin üstüne katılır (ikinci turun LoRA'sı SFT + checkpoint-140'ın üstüne).
Kullanım: python -m training.6_merge_lora [<model klasörü> <LoRA klasörü> <çıktı klasörü>]; verilmezse aşağıdaki
varsayılanlar (agent model'in ikinci tur merge'ü). Çıktı klasörü varsa sonuna _2, _3... eklenir."""

import argparse
import shutil
from pathlib import Path

from peft import PeftModel
from transformers import Qwen3_5ForConditionalGeneration

MODEL_DIR = "models/Qwen3.5-0.8B-sft-drgrpo-step140/merged"  # SFT + birinci turun checkpoint-140'ı
LORA_DIR = "models/Qwen3.5-0.8B-sft-drgrpo-step140-round2-step64/lora"  # ikinci turun LoRA'sı
OUT_DIR = "models/Qwen3.5-0.8B-sft-drgrpo-step140-round2-step64/merged"


def merge(model_dir, lora_dir, out_dir):
    """Modeli ve LoRA'yı yükler, katar, kaydeder; tokenizer ve chat template gibi öbür dosyalar modelden kopyalanır."""
    out_dir = Path(out_dir)
    if out_dir.exists():
        raise FileExistsError(f"{out_dir} zaten var; üzerine yazılmaz")
    model = Qwen3_5ForConditionalGeneration.from_pretrained(model_dir, dtype="auto")
    model = PeftModel.from_pretrained(model, lora_dir).merge_and_unload()
    model.save_pretrained(out_dir)
    for path in Path(model_dir).iterdir():
        is_weights = path.name.endswith(".safetensors") or path.name.endswith(".safetensors.index.json")
        if path.is_file() and not is_weights and not (out_dir / path.name).exists():
            shutil.copy(path, out_dir / path.name)


def free_path(path):
    """path yoksa kendisi; varsa sonuna _2, _3... eklenmiş ilk boş klasör (var olan modelin üzerine yazılmaz)."""
    path, base, number = Path(path), Path(path), 2
    while path.exists():
        path = base.with_name(f"{base.name}_{number}")
        number += 1
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="LoRA'yı modele katar (peft merge_and_unload).")
    parser.add_argument("model", nargs="?", default=MODEL_DIR, help="LoRA'nın eğitildiği model")
    parser.add_argument("lora", nargs="?", default=LORA_DIR, help="adapter_model.safetensors'ın olduğu klasör")
    parser.add_argument("out", nargs="?", default=OUT_DIR, help="çıktı klasörü")
    args = parser.parse_args()
    out = free_path(args.out)
    merge(args.model, args.lora, out)
    print(f"Kaydedildi: {out}")
