#!/bin/bash -l
# UHeM'de rlvr.ipynb'yi baştan sona çalıştırır (notebook'un kaydedilmiş hâli; ayarlar 2. adımındaki hücrede).
# Süre dolarsa aynı komutla yeniden verilir, eğitim son checkpoint'ten sürer.
# Kullanım (~/SQLScout içinden): sbatch training/uhem_train.sh
# SFT'siz modelden: sbatch --export=ALL,START_MODEL=qwen training/uhem_train.sh
# İkinci tur (checkpoint-140'tan, yeni sorularla 1 epoch): sbatch --export=ALL,START_MODEL=rlvr140 training/uhem_train.sh
#SBATCH -J rlvr
#SBATCH -A aa0004
#SBATCH -p h200q
#SBATCH -N 1
#SBATCH -n 192
#SBATCH -t 2-00:00:00
#SBATCH -o rlvr_%j.log

export TMPDIR=$HOME/.cache/gecici PYTHONUNBUFFERED=1
mkdir -p "$TMPDIR"
module load gcc/13.3.0  # vLLM linear attention kodunu GPU için derler; sistemin g++'ı (8.5) eski
export CXX=$(which g++) CC=$(which gcc)
source .venv/bin/activate
ipython --colors=NoColor training/rlvr.ipynb
