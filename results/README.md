# results/

Her koşunun sonucu tek bir JSONL dosyasındadır. İki klasör var: `test_results/` modellerin ölçüldüğü koşular (dev ve test seti; `experiments/evaluate.py`, `experiments/baseline.py`), `training/` eğitim için yapılan koşular (eğitim verisi toplama, pass rate, eğitim kaydı). İlk satır koşunun ayarları (modeller, config, prompt'lar, commit), sonraki her satır bir sorudur (cevap, puan ve agent'ın gördüğü konuşma). Birden çok dosyayı tek tabloda görmek için: `python -m experiments.report results/test_results/<dosya>.jsonl ...`

## Test sonuçları: `test_results/test220_<model>_r1.jsonl`

`data/bird/dev/test_220.json`'daki 220 soru (11 dev veritabanının her birinden zorluk oranıyla 20 soru). Evaluation model her koşuda Nemotron, memory her koşuda boş başlar. `r1`: 1. tekrar.

| Model adı | Agent model |
|---|---|
| `base` | Eğitilmemiş Qwen3.5-0.8B |
| `sft` | SFT'li model |
| `sft-drgrpo-step<n>` | SFT'li modelden Dr. GRPO, n. adım |
| `sft-drgrpo-step140-round2-step64` | `sft-drgrpo-step140`'tan ikinci tur Dr. GRPO, 64. adım |
| `drgrpo-step<n>` | Eğitilmemiş Qwen'den Dr. GRPO, n. adım |
| `nemotron-agent` | Agent model de Nemotron |

## Tüm dev sonuçları: `test_results/dev_<model>_r1.jsonl`

`data/bird/dev/dev.json`'daki bütün sorular (temizlenmiş BIRD dev, 1.533 soru). Koşul ve model adları test sonuçlarındaki gibi.

## Eğitim koşuları: `training/`

| Dosya | Ne |
|---|---|
| `sft_data_nemotron.jsonl` | Nemotron'un agent olduğu train koşusu; her satır sorunun konuşmasını da taşır; SFT verisi bu konuşmalardan seçildi (`training/2_rejection_sampling.py`) |
| `pass_rate_sft.jsonl` | SFT'li model GRPO soru havuzunun her sorusunu 4 kez çözdü; 1. tur RLVR soruları buradan seçildi (`training/5_pass_rate_filter.py`) |
| `pass_rate_sft-drgrpo-step140.jsonl` | `sft-drgrpo-step140`, SFT'li modelin hiç çözemediği sorularda; 2. turun soruları buradan seçildi |
| `train_log_sft-drgrpo.json` | SFT'li modelden başlayan Dr. GRPO eğitiminin kaydı (ayarlar, sorular, adım adım kayıp ve reward; seed 0, 268 adım) |

İlk satırdaki `experiment` alanı dosya adından farklı olabilir; dosyayı adı belirler.
