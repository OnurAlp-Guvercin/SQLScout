"""LoRA'yı modelin ağırlıklarına katar (merge), peft'in merge_and_unload'ıyla. Çıkan klasör mlx_lm.server --model ile
agent model olur. LoRA, eğitildiği modelin üstüne katılır (ikinci turun LoRA'sı SFT + checkpoint-140'ın üstüne).
Kullanım: python -m training.merge_lora <model klasörü> <LoRA klasörü> <çıktı klasörü>"""

import argparse
import shutil
from pathlib import Path

from peft import PeftModel
from transformers import Qwen3_5ForConditionalGeneration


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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="LoRA'yı modele katar (peft merge_and_unload).")
    parser.add_argument("model", help="LoRA'nın eğitildiği model, ör. models/Qwen3.5-0.8B-sft/merged")
    parser.add_argument("lora", help="adapter_model.safetensors ve adapter_config.json'ın olduğu klasör")
    parser.add_argument("out", help="çıktı klasörü, ör. models/Qwen3.5-0.8B-rlvr-merged")
    args = parser.parse_args()
    merge(args.model, args.lora, args.out)
    print(f"Kaydedildi: {args.out}")
