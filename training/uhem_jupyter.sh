#!/bin/bash -l
# UHeM'de GPU düğümünde Jupyter sunucusu: rlvr.ipynb VS Code'dan hücre hücre çalışır. Adres jupyter.log'da.
# Kullanım (repo klasörünün içinden): sbatch training/uhem_jupyter.sh; iş bitince: scancel <iş no>
#SBATCH -J jupyter
#SBATCH -A aa0004
#SBATCH -p h200q
#SBATCH -N 1
#SBATCH -n 192
#SBATCH -t 04:00:00
#SBATCH -o jupyter.log

export TMPDIR=$HOME/.cache/gecici
mkdir -p "$TMPDIR"
module load gcc/13.3.0  # vLLM linear attention kodunu GPU için derler; sistemin g++'ı (8.5) eski
export CXX=$(which g++) CC=$(which gcc)
source .venv/bin/activate
jupyter server --no-browser --ip="$(hostname)" --port=8899
