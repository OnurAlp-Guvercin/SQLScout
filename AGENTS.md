# SQLScout

Agentic Text-to-SQL sistemi. Projeyi sunacak kullanıcı her parçayı zahmetsizce anlayabilmeli.

Agent model soruyu tool'larla çözer: değer arar, SQL dener, sonuca bakar, düzeltir. Cevap olarak seçtiği SQL'i `submit` eder; cevap bir final check'ten geçer ve orada evaluation model onu değerlendirir. Agent cevap kabul edilmeden durursa fallback answer döner.

**Durum:** Akışın 8 adımı tamam (AGENTIC_FLOW.md). Sıradaki aşama agent'ın eğitimi. İlk yöntem SFT: `training/sft.ipynb` (Colab'da, Unsloth ile LoRA); ikincisi RLVR: `training/rlvr.ipynb` (Colab'da, TRL ve vLLM ile; DAPO ya da Dr. GRPO; reward gold'la aynı sonuç, rollout'larda evaluation model yok); sonrası (distillation) açık. Eğitim verisi experience log'dur, yani soruların bütün konuşması: her koşu tek bir dosyadır ve her satırı bir sorunun cevabını, puanını ve konuşmasını taşır (`results/test_results/` ya da `results/training/`); `run.py` kendi log'unu `experience/experience/`'a yazar. Eğitime yalnızca train koşuları girer. SFT verisi Nemotron'un train koşusundan (`results/training/sft_data_nemotron.jsonl`) seçildi. Karşılaştırmanın base'i `experiments/baseline.py`'dir (tool'suz tek SQL). Dosyaların görevleri KOD_YAPISI.md "Dosya haritası"nda.

**Modeller (kullanıcı kararı):** Agent loop'taki model yerel modeldir: `mlx_lm.server`'daki eğitilmiş `Qwen3.5-0.8B`: SFT, sonra iki tur Dr. GRPO (dosyaları `models/Qwen3.5-0.8B-sft-drgrpo-step140-round2-step64/merged`'de; `training/6_merge_lora.py`'nin çıktısı). Evaluation model, eğitim verisini de üreten büyük API modelidir: NVIDIA API'sindeki (build.nvidia.com, ücretsiz katman) `nvidia/nemotron-3-ultra-550b-a55b`. İkisinin adı ve adresi `config.py`'de (`AGENT_MODEL`, `EVALUATION_MODEL`); flag yok. İkisinde de thinking kapalı (açıkken doğruluk düşüyor) ve temperature 0; son çağrı reddedildiyse ya da tekrarsa sıradaki adım 0.7 ile örneklenir. Ücretsiz katmanın sınırı hesap başına ~40 istek/dakika: API'ye iki istek arası en az 2 saniye (`config.API_REQUEST_GAP_SECONDS`; yerel sunucuda beklenmez); sınır yine aşılırsa (429) istek bekleyip yeniden denenir. Makale rakamları en sonda yerel Qwen3.5-4B ile alınır.

**Deneyler (kullanıcı kararı):** Kullanıcı "deneylere başla" derse [experiments/DENEYLER.md](experiments/DENEYLER.md)'deki deneyler çalıştırılır. Bir test için 10 soru yeter (`--limit 10`); kullanıcı istemedikçe büyük ölçüm alınmaz. Kod değişikliğinin doğruluğu testlerle ve tek bir gerçek soruyla (`run.py`) gösterilir. `experiments.evaluate` soruları sırayla çalıştırır. Ölçüm çıktısı bir boruya (`| grep`) verilmez, doğrudan dosyaya yazılır: boruyu okuyan süreç kapanırsa evaluate çöker.

BIRD dev `data/bird/dev/`, BIRD train `data/bird/train/` (`train.json` ve `train_databases/`) altında (BIRD dışında veri seti yok); column profile'ları ve değer index'i `data/prepared/<db_id>/` altında (ilk çalıştırmada kurulur). Kod küçük aşamalarla yazılır ve her aşamadan sonra kullanıcının onayı beklenir. Depo: github.com/OnurAlp-Guvercin/SQLScout (push'u kullanıcı yapar; `.gitignore` `.env`, `data/` ve `models/`'ı dışarıda bırakır).

## Dokümanlar

- [docs/AGENTIC_FLOW.md](docs/AGENTIC_FLOW.md): akış (8 adım), terim sözlüğü, tasarım kararları. **Bir adımı kodlamadan önce o adımı oku.**
- [docs/KOD_YAPISI.md](docs/KOD_YAPISI.md): kod kuralları, dosya haritası, tool'lar, sabitler, kayıt biçimleri (aşağıda içeri aktarılıyor).
- [docs/ARASTIRMA.md](docs/ARASTIRMA.md): literatür. Veri setleri 8. bölümde, hiperparametreler ve ödüller 9. bölümde; gerektiğinde oku.
- [docs/post_training/](docs/post_training/README.md): post-training literatürü (SFT, RL, distillation reçeteleri), her bölüm ayrı dosyada; eğitim aşamasında oku.
- `README.md`: okuyucular için İngilizce özet; bütün dokümanlar Türkçedir ve İngilizce kopyaları yoktur. İki dilde bulunan yalnızca akış görselidir: İngilizcesi `docs/diyagram/flow_diagram_en.py` → `docs/SQLScout_flow_EN.png`; Türkçe görsel değişirse o da aynı değişiklikle değişir. Akış ya da komutlar değişirse README de güncellenir.

@docs/KOD_YAPISI.md

## Komutlar

| Komut | Ne yapar |
|---|---|
| `uv venv --python 3.12 && source .venv/bin/activate` | Sanal ortam (Python 3.12, SQLite FTS5 trigram ile). Sistemdeki Python 3.14 kullanılmaz |
| `uv pip install -r requirements.txt` | Bağımlılıklar |
| `mlx_lm.server --model models/Qwen3.5-0.8B-sft-drgrpo-step140-round2-step64/merged --port 8080 --chat-template-args '{"enable_thinking":false}'` | Yerel model sunucusu (agent model buraya gider; evaluation model NVIDIA API'sine). Kullanıcı ayrı bir terminalde, proje kökünden başlatır. `--model` yolu `config.AGENT_MODEL` ile aynı olmalı; değilse sunucu modeli Hugging Face'ten indirmeye çalışır. Model dosyaları `models/`'da (git'e girmez). Agent model ikinci Dr. GRPO turunun `merged/` klasörüdür (`training/6_merge_lora.py`); eğitilmemiş model yoksa `hf download Qwen/Qwen3.5-0.8B --local-dir models/Qwen3.5-0.8B` (Xet takılırsa başına `HF_HUB_DISABLE_XET=1`) |
| `python run.py [--db <sqlite yolu> "soru" [--evidence "..."]] [--log <ad>]` | Tek bir soruyu çalıştırır: agent'ın her adımını, cevabı ve cevabın gerçek sonucunu yazar; soru verilmezse dosyadaki örnek soru. Experience log `experience/experience/<ad>.jsonl`'a (`--log` ya da dosyadaki `LOG_NAME`; verilmezse `experience/experience/log.jsonl`) |
| `python -m experiments.evaluate [--name <deney>] [--questions <json>] [--limit n] [--no-memory]` | Soru dosyasını (`--questions`, varsayılan bütün BIRD dev `data/bird/dev/dev.json`; `data/bird/train/` altındaki bir dosya, ör. `train.json`, eğitim verisi toplar; ör. test seti `data/bird/dev/test_220.json` (11 veritabanının her birinden zorluk oranıyla 20 soru, seed 0); `--limit n`: soruların sabit bir örneklemi; `--no-memory`: ablation, bağlama benzer çözülmüş sorular eklenmez) çalıştırıp puanlar, `results/test_results/<deney>.jsonl`'a yazar (train soruları: `results/training/`'e); doğruluk, süre ve evaluation model'in isabetini özetler. Ad verilmezse split ve başlama zamanı; aynı adla yeniden başlatılan koşu kaldığı yerden sürer (ayarlar değiştiyse durur) |
| `python -m experiments.baseline [--name <deney>] [--model agent\|evaluation] [--limit n]` | Base: aynı sorularda tool'suz tek SQL; `agent` yerel agent model, `evaluation` API'deki evaluation model. Ad ve kaldığı yerden sürme evaluate'teki gibi |
| `python -m experiments.report results/test_results/<deney>*.jsonl` | Birden çok sonuç dosyasını (ör. tekrar koşular) tek tabloda özetler |
| `python -m training.1_clean_bird` | Gold temizliği, eğitimden önce bir kez: train ve dev'de gold SQL'i çalışmayan ya da boş dönen soruları siler |
| `python -m training.2_rejection_sampling` | SFT verisi (rejection sampling): Nemotron'un doğru ve kabul edilmiş train konuşmalarından uzunların (2'den çok tool call) hepsi, kısalardan son verinin %64'ü olacak kadarı (`results/training/sft_data_nemotron.jsonl`'dan) → `data/bird/train/conversations_filtered_sft.jsonl.gz` (Drive'da `SQLScout/training_data/`'ya bu dosya konur) |
| `python -m training.3_filter_grpo_data` | DAPO soru havuzu: train'den SFT'de kullanılmayan sorular → `data/bird/train/grpo.jsonl` |
| `python -m training.4_pass_rate [--name <ad>] [--limit n] [--model <klasör>] [--unsolved-in results/training/<koşu>.jsonl]` | Pass rate: SFT'li model (`--model`: başka bir model) her soruyu (`--unsolved-in`: yalnızca o koşuda 0 doğru olanları) harness'ta temperature 1 ile 4 kez çözer (evaluation model yok, doğruluğu gold ölçer); sunucuyu kendisi açar → `results/training/<ad>.jsonl`; denemeler experience log'a ve memory'ye yazılmaz |
| `python -m training.5_pass_rate_filter [results/training/<ad>.jsonl] [--out <dosya>]` | Pass rate filtresi: 4'te 1–3 kez çözülen sorular, kolaydan zora → `data/bird/train/grpo_pass_rate_filtered.jsonl.gz` (`--out`: başka bir dosya; dosya varsa sonuna `_2`, `_3`... eklenir) |
| `training/sft.ipynb` (Colab, GPU) | SFT: agent model'e `2_rejection_sampling`'un seçtiği konuşmalarla LoRA. Unsloth NVIDIA GPU ister, bu Mac'te çalışmaz. Çıkan `merged/` klasörü `mlx_lm.server --model` ile agent model olur |
| `training/rlvr.ipynb` (Colab, tek GPU: L4 ya da A100) | RLVR (DAPO ya da Dr. GRPO): SFT'li modeli `5_pass_rate_filter.py`'nin seçtiği sorularda, karışık sırayla, kendi rollout'larıyla eğitir (TRL `GRPOTrainer`, vLLM colocate, LoRA). Kod GitHub'dan (`main`) clone edilir; git'te olmayan veri Drive'da `SQLScout/training_data/`'dan gelir: `dapo_pass_rate_filtered.jsonl.gz` (sorular) ve `dapo_data.tar.gz` (bu soruların veritabanları ve `data/prepared/` dosyaları, Mac'te bir kez paketlendi). Yöntem en üstteki `ALGORITHM` ile seçilir: `"dapo"` ya da `"dr_grpo"`. İlk koşu `SMOKE_TEST = True` ile. Çıkan `merged/` klasörü `mlx_lm.server --model` ile agent model olur |
| `sbatch training/uhem_jupyter.sh` (UHeM Altay, `h200q`: 1 H200) | `rlvr.ipynb`'yi VS Code'dan hücre hücre çalıştırmak için GPU düğümünde Jupyter sunucusu (4 saat); adresi `jupyter.log`'da, *Select Kernel → Existing Jupyter Server*'a yapıştırılır. Bitince `scancel <iş no>` |
| `sbatch training/uhem_train.sh` (UHeM Altay, `h200q`) | `rlvr.ipynb`'nin kaydedilmiş hâlini baştan sona çalıştırır (en fazla 2 gün; süre dolarsa aynı komutla son checkpoint'ten sürer); SFT'siz modelden başlatmak için `sbatch --export=ALL,START_MODEL=qwen training/uhem_train.sh`; ikinci tur için (`checkpoint-140`'tan, 521 yeni soruyla) `START_MODEL=rlvr140`; çıktı `rlvr_<iş no>.log`. Veri ve çıktılar `~/SQLScout_drive/`'da, Drive'daki klasör düzeniyle. Ortam bir kez kurulur: `uv venv --python 3.12`, `uv pip install "trl==1.19.0" "vllm==0.34.0" peft flash-linear-attention jupyter_server ipykernel ipywidgets` (Mac'in `requirements.txt`'i burada kullanılmaz) |
| `python -m training.6_merge_lora [<model> <LoRA> <çıktı>]` | İndirilen bir LoRA'yı eğitildiği modele peft'in `merge_and_unload`'ıyla katar; çıktı klasörü `mlx_lm.server --model` ile agent model olur. Model doğru olmalı: ilk turun LoRA'sı SFT'li modelin, ikinci turunki (`START_MODEL=rlvr140`) SFT + `checkpoint-140`'ın üstüne. Argument verilmezse ikinci turun merge'ü (agent model). Çıktı klasörü varsa üzerine yazmaz, sonuna `_2`, `_3`... eklenir |
| `python harness/context/prepare.py [<sqlite yolu> "soru" ["evidence"]]` | Bir sorunun başlangıç bağlamını (adım 1) yazdırır. `harness/`, `llm/` ve `experiments/` altındaki her dosya böyle tek başına çalışır; argument verilmezse kendi içindeki örnekle |
| `python llm/client.py ["soru"]` | Agent model'e tek bir soru sorar; cevabı, token sayılarını ve süreyi yazar |
| `pytest tests/` | Testler. `test_api_answers` API'ye gerçek bir istek atar; atlamak için `--deselect tests/test_client.py::test_api_answers` |
| `python3 docs/diyagram/akis_diyagrami.py` | Akış görselinin HTML'ini üretir; PNG'ye çevirme komutu dosyanın başında. İngilizcesi `docs/diyagram/flow_diagram_en.py` |

## En önemli kural: az kod, kolay okunur

- Az kodla çok iş, ama önce okunabilirlik. Kısa ama anlaşılmaz kod yazılmaz.
- Aşırı mühendislik yapılmaz (ayrıntılar KOD_YAPISI.md "Kurallar").
- Thread, lock, paralel çalıştırma gibi şeyler gerçekten gerekmedikçe kullanılmaz; import'lar dosyanın en üstündedir.
- Yeni bağımlılık eklemeden önce kullanıcıya sor. Standart kütüphane ya da tek bir yaygın paket yetiyorsa onu kullan.
- Bir parçayı yazdıktan sonra kullanıcıya 2–3 cümleyle ne yaptığını ve nasıl denendiğini anlat.

## Araştırma kuralları

- **Her deney tekrar üretilebilir olmalı:** config değerleri ve model adları sonuç dosyasına yazılır. Sonuçlar `results/` altında, her deney (koşu) için tek bir JSONL dosyasındadır.
- **Makaledeki her rakam gerçekten çalıştırılmış bir deneyden gelir.** Literatür rakamı ya da tahmin, sonuç olarak yazılmaz.
- **Ablation'lar:** Bir parçanın katkısı ölçülmek istendiğinde o parçayı kapatan bir flag eklenir. Şu an tek flag var: `--no-memory` (`config.MEMORY`): bağlama benzer çözülmüş sorular eklenmez.
- **Karşılaştırmalar** en az 3 tekrar koşuyla yapılır (her koşu ayrı bir `--name`).

## Dikkat

- **Makine Apple Silicon, 48 GB RAM, CUDA yok.** Yerel modeller `mlx-lm` ile çalışır (Qwen3.5-4B bf16: ~25 token/sn, bellek ~12 GB). Bu hızla tam BIRD deneyleri günler sürebileceği için geliştirmede evaluation model API'de çalışır. Uzun paralel koşularda yerel sunucu GPU belleğini doldurabilir (`Insufficient Memory`); sunucuyu yeniden başlatmak çözer.
- **Son cevap her zaman gerçekten çalıştırılır** (final check).
- **`data/`** büyük veri setleri içindir (BIRD), **`models/`** yerel model dosyaları içindir (agent model, embedding modeli); ikisi de git'e girmez, kod buraya konmaz.
- **`.env`** gizli değerler içerir (`NVIDIA_API_KEY`); içeriği okunmaz, yazdırılmaz. Key'i yalnızca `llm/client.py` çalışırken okur.

## Doküman kuralları

- Dokümanlar Türkçe yazılır, ama projeye özgü teknik terimler İngilizce kalır (agent model, evaluation model, harness, final check...). Sözlük AGENTIC_FLOW.md "Terimler" bölümünde; yeni bir terim gerekirse önce oraya eklenir.
- Dokümanlar yalnızca bugünkü durumu anlatır; geçmiş denemeler ve kaldırılan parçalar yazılmaz. Dosya adlarına ve içeriklere sürüm numarası (v1, v2) yazılmaz.
- Akış değişirse AGENTIC_FLOW.md ve görsel birlikte güncellenir. Görseldeki adım numaraları dokümanla eşleşmelidir.
- Kullanıcıya yapılan açıklamalar kısa ve basit olur, gerektiğinde örnekle anlatılır. Kısaltma ve jargon kullanılırsa açıklanır.
