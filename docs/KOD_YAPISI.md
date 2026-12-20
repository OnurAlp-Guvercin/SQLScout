# Kod yapısı

Bu doküman kodun nasıl düzenlendiğini, nasıl yazılacağını ve hangi sırayla yazıldığını anlatır. Akışın kendisi ve terimlerin anlamı [AGENTIC_FLOW.md](AGENTIC_FLOW.md) dosyasında.

## Kurallar

- **Klasörler işe göre.** `harness/` akışın kendisi (LLM yok), `llm/` modelle konuşan her şey, `experiments/` ölçüm, `training/` eğitim. Kökte yalnızca `config.py` ve `run.py` durur. Bir parça tek dosyaya sığıyorsa dosya, sığmıyorsa klasör olur.
- **Her tool kendi dosyasında.** Agent'ın her tool'u `harness/tools/` altında kendi adını taşıyan dosyadadır (giriş fonksiyonu `run`). Hangi adımın nerede olduğu aşağıdaki haritada.
- **Dosyalar kısa.** Kabaca 200 satırı geçen dosya bölünür.
- **Her dosyanın başında 1–2 satırlık açıklama** olur: dosyanın ne yaptığı ve akışta hangi adım olduğu. Fonksiyon açıklamaları da 1–2 satırdır; yorum yalnızca kodun kendisinin gösteremediği bir şey için yazılır.
- **Düz kod.** Normal `for` ve `if` kullanılır. Kısa fonksiyonlar, ne yaptığını söyleyen isimler. Okunması zorlaşıyorsa liste üreteci yerine düz döngü yazılır.
- **Aşırı mühendislik yok.** Sınıf hiyerarşisi, eklenti sistemi ya da "ileride lazım olur" diye yazılmış soyutlama olmaz. Sınıf ancak gerçekten durum tutmak gerekiyorsa kullanılır (`Context`). Hiç çalışmayan bir koruma kod olarak durmaz.
- **Framework yok, thread yok.** Harness düz bir Python döngüsüdür; hiçbir agent framework'ü kullanılmaz. Sorular sırayla çalışır: thread, lock ya da paralel çalıştırma yoktur.
- **Import'lar dosyanın en üstünde.** Fonksiyonların ya da `if __name__ == "__main__":` bloğunun içinde import yazılmaz.
- **Her dosya tek başına çalışır.** Çalıştırılabilen her dosyada bir `if __name__ == "__main__":` bloğu vardır; argument verilmezse dosyanın kendi içinde yazılı örnek bir train sorusuyla (trains veritabanı) çalışır. Örnekler `config.py`'de değil, kendi dosyalarındadır. IDE'de Run ve Debug düğmeleri için `.vscode/settings.json` ve `.vscode/launch.json` proje kökünü `PYTHONPATH`'e koyar.
- **config.py kısa.** `config.py`'de yalnızca değiştirilmesi gerekebilecek ayarlar durur: model adları ve adresleri (agent, evaluation, embedding), evaluation model'in açık olup olmadığı (`EVALUATION`), API istekleri arası bekleme (`API_REQUEST_GAP_SECONDS`), agent'ın sınırları (`MAX_TOOL_CALLS`, `MAX_REPEATS`, `FINAL_CHECK_TRIES`), memory (`MEMORY`, `MEMORY_EXAMPLES`) ve dosyaların yeri. Bir dosyaya özgü sabitler (eşikler, zaman aşımları, gösterilen satır sayısı) o dosyanın başında durur. Sonuç dosyasının başlığına hepsi yazılır.
- **Terimler:** Projeye özgü teknik terimler (agent model, evaluation model, harness, final check...) kodda ve dokümanlarda İngilizce; açıklamalar Türkçe.
- **Flag yok.** Akışın her parçası görseldeki gibi hep açıktır. Bir parçanın katkısı ölçülmek istendiğinde (ablation) o parça için bir flag eklenir. Modeller `config.py`'de seçilir.

## Dosya haritası

```
config.py, run.py
harness/      agent.py, state.py, database.py, context/ (prepare.py, memory.py), tools/ (search_values.py, execute_sql.py, submit.py)
llm/          client.py, prompts.py
experiments/  evaluate.py, baseline.py, report.py, DENEYLER.md
training/     1_clean_bird.py, 2_rejection_sampling.py, 3_filter_grpo_data.py, 4_pass_rate.py, 5_pass_rate_filter.py, 6_merge_lora.py, sft.ipynb, rlvr.ipynb, uhem_jupyter.sh, uhem_train.sh
tests/, docs/, data/, models/, results/, experience/
```

| Dosya | Akıştaki yeri | Ne yapar |
|---|---|---|
| `harness/agent.py` | Adım 2, 8 | Agent loop. `answer_question`: adım 1 → döngü → (cevap kabul edilmediyse) fallback → memory; cevap konuşmanın tamamını (`messages`) da taşır, kaydetmek çağıranın işidir. `run_steps`: budget boyunca döngü, kalan budget notu. `next_step`: agent model'den sıradaki tool call (takılınca örnekleme). `take_step`: tek bir tool call; her tool bir dal, her dal `harness/tools/<tool>.py`'nin `run`'ına gider. `read_tool_call`: modelin cevabını tool call olarak okur, okunamayan her çıktıya aynı ret notu (`REJECTED_CALL`). `clean_sql`: SQL'in etrafındaki ```sql işaretleri ve baştaki yorumlar; base de kullanır. `earlier_calls`: aynı çağrının tekrarı (3. tekrarda durur). `fallback_answer`: submit edilen ve hatasız çalışan son SQL, yoksa `no_answer`. |
| `harness/database.py` | Adım 1, 5, 6 | SQLite, hep salt okunur: `execute`, `explain`, `schema`, `profile`, `descriptions` (aşağıda); `show_name`: adı SQL'de yazılacağı gibi (gerekirse backtick) |
| `harness/context/prepare.py` | Adım 1 | `build_context`: başlangıç bağlamı (şema, açıklamalar, foreign key'ler, column profile'ları, varsa memory'den benzer sorular, evidence, soru). `is_near_unique`, `is_long_text`: az örnek ya da hiç örnek gösterilmeyen metin sütunları. Profiller `data/prepared/<db_id>/profiles.json`'da saklanır. Denemek için: `python harness/context/prepare.py [<sqlite yolu> "soru" ["evidence"]]` |
| `harness/context/memory.py` | Adım 1 | Memory: sistemin kendi çözdüğü sorular embedding'leriyle `experience/memory/memory.sqlite`'ta (boş başlar). `similar`: soruya en benzer, aday olan en fazla 3 soru; soru daha önce çözüldüyse kendisi de gelir, aynı soru bir kez. `is_candidate`: train'de `correct`, değerlendirmede ve kullanımda `label = ok`; değerlendirmede (`run` verilince) yalnızca train ve aynı koşu. `add`: satırları embed edip yazar. `embed`: `Qwen3-Embedding-0.6B`, MLX ile (son token'ın vektörü) |
| `harness/tools/search_values.py` | Adım 3 | Değer index'inde arama (FTS5 trigram + `difflib`; 3 harften kısa metinde tam eşleşme; harfleri birebir tutan önce). Birden çok kelimeli metin bulunamazsa kelimeler tek tek aranır |
| `harness/tools/execute_sql.py` | Adım 4–6 | `run`: agent'ın `execute_sql`'i. `check`: pre-check (salt okuma, `EXPLAIN`); `column_hint` olmayan sütun notuna o adda sütunu olan tabloları ve sorgudaki tabloların sütunlarını ekler. `run_sql`: gerçek çalıştırma ya da cache; keşif 50, submit edilen ana sorgu (`answer=True`) 200 saniye; keşifteki zaman aşımı cache'e girmez. `format_result`: sonucu metne çevirir (20 satır; kırpıldıysa `TRIMMED_HINT`; boşsa ya da yalnızca 0/NULL ise `search_values` hatırlatması; evaluation model notsuz görür). `has_rows`: tek satırı yalnızca 0/NULL olan sonuç dolu sayılmaz. `sql_key`: boşlukları ve sondaki `;`'yi önemsemeyen key (cache, tekrar) |
| `harness/tools/submit.py` | Adım 7 | `run`: agent'ın `submit`'i; iki kapı sırayla: hatasız çalışıyor mu (`runs_without_error`; geçen SQL `context.submitted_sql` olur, fallback adayı), evaluation model doğru buluyor mu (`evaluate_answer`). `fail`: geçmeyen kapının notu döner ve bir hak düşer; 2. seferde agent durur. `evaluate_answer`: ayrı context (adım 1'in memory örnekleri olmadan bağlamı, SQL ve notsuz sonuç); cevabı JSON `{"reason", "correct"}`, `read_review` okur (okunamazsa onay sayılmaz); yanlışsa gerekçe `REVIEWER_NOTE` ile agent'a döner; her karar `context.evaluations`'a yazılır. API cevap vermezse cevap kabul edilir (`evaluation_error`). `has_evaluation_model`: evaluation model API'deyse key gerekir; key yoksa evaluation model'e gidilmez, cevap kabul edilir ve `evaluation_error`'a `NO_API_KEY` yazılır. `config.EVALUATION = False` olunca da gidilmez; `evaluation_error`'a `EVALUATION_OFF` yazılır |
| `llm/client.py` | | Modele istek atar (`chat(messages, model, url)`; verilmezse agent model). Yerel `mlx_lm.server` da NVIDIA API'si de OpenAI biçimi konuşur. `wait_for_api`: API'ye iki istek arası en az `API_REQUEST_GAP_SECONDS`. API'de geçici hatada (408, 429, 5xx, kopan bağlantı) bekleyip yeniden dener; yerel sunucuya bağlanılamazsa hemen hata verir. Denemek için: `python llm/client.py ["soru"]` |
| `llm/prompts.py` | | Modellerin gördüğü her şey: prompt metinleri (agent, base'in tek SQL'i, evaluation model) ve tool tanımları (`TOOLS`) |
| `config.py` | | Tüm sabitler (aşağıdaki tablo) |
| `run.py` | | Tek bir soruyu çalıştırır; her adımı olduğu anda yazar (terminalde renkli: agent mavi, ret kırmızı, kabul yeşil): `python run.py --db <sqlite yolu> "soru" [--evidence "..."] [--log <ad>]`; soru verilmezse dosyadaki örnek soru. `--log` (ya da dosyadaki `LOG_NAME`) experience log'u `experience/experience/<ad>.jsonl`'a yazdırır; verilmezse `experience/experience/log.jsonl` (`write_experience`) |
| `harness/state.py` | | `Context`: bir soru boyunca tutulan durum (konuşma, cache, sayaçlar, evaluation model'in kararları); agent ve tool'lar kullanır |
| `experiments/evaluate.py` | | Soru dosyasını (`--questions`, varsayılan `data/bird/dev/dev.json`; `split_of`: dosya `data/bird/train/` altındaysa train koşusu, eğitim verisi toplar, sorular seed 0 ile karışık sırada, böylece erken duran koşunun verisi de bütün veritabanlarından gelir) çalıştırır, BIRD kuralıyla puanlar (`run_gold`: gold SQL soru başına bir kez, 200 sn; `is_correct`), her satıra soruyu, cevabın doğru olup olmadığını ve konuşmanın tamamını (experience log) yazar, evaluation model'in değerlendirdiği her SQL'i de puanlar (`evaluations`), sonucu yazar: `python -m experiments.evaluate [--name <deney>] [--questions <json>] [--limit n] [--no-memory]` (`--questions`: test seti `data/bird/dev/test_220.json`: 11 veritabanının her birinden 20 soru, veritabanının zorluk oranıyla, seed 0) → `results/test_results/<deney>.jsonl` (`TEST_RESULTS`); train koşuları `results/training/<deney>.jsonl` (`TRAINING_RESULTS`) (ad verilmezse split ve başlama zamanı, ör. `dev_20261129_103000`). Sorular sırayla çalışır (ilerleme terminalde `tqdm` çubuğuyla). `resume`: aynı adla yeniden başlatılan koşu, sonuç dosyasında cevabı olan soruları atlayıp aynı dosyaya ekler; split, `--questions`, `--limit`, config ya da prompt'lar değiştiyse (`SETUP_KEYS`, `changed_settings`) durur ve neyin değiştiğini söyler |
| `experiments/baseline.py` | | Base: tool'suz tek SQL (temperature 0); API hatası olan soru `error` ile yanlış sayılır, koşu sürer: `python -m experiments.baseline [--name <deney>] [--model agent|evaluation] [--limit n]` → `results/test_results/<deney>.jsonl` (`agent`: yerel agent model, `evaluation`: API'deki evaluation model; ad verilmezse `base_<model>` ve başlama zamanı). Kaldığı yerden sürme evaluate'teki gibi (`resume`; model, temperature ya da prompt değiştiyse durur) |
| `experiments/report.py` | | Bir deneyin özeti (`summary`, evaluate sonunda yazar; evaluation model'in isabeti de); birden çok sonuç dosyası için tek satırlık tablo: `python -m experiments.report [results/test_results/<deney>*.jsonl]` (verilmezse `results/` ve alt klasörlerindeki hepsi) |
| `experiments/DENEYLER.md` | | "Deneylere başla" denince çalıştırılan deneyler |
| `training/1_clean_bird.py` | | Gold temizliği, eğitimden önce bir kez: train ve dev'de gold SQL'i hata veren, zaman aşımına uğrayan ya da boş (yalnızca 0/NULL) dönen sorular json'dan silinir; train'e `question_id` (dosyadaki sıra) ekler; json'u olmayan split (ör. yalnızca dev indirildiyse train) atlanır: `python -m training.1_clean_bird` |
| `training/2_rejection_sampling.py` | | SFT verisi (rejection sampling): evaluation model'in agent olarak koştuğu train koşusunun sonuç dosyasından (`results/training/sft_data_nemotron.jsonl`; `SOURCE`; `check_run`: koşu train'de ve agent model evaluation model mi) doğru (`correct`), kabul edilmiş (`label = ok`) ve reddedilen adımı olmayanlar. Uzunların (2'den çok tool call) hepsi; kısalar, son veride uzunlar %36 (`LONG_SHARE`, NaturalThoughts) olacak kadar seed 0 ile rastgele: `python -m training.2_rejection_sampling` → `data/bird/train/conversations_filtered_sft.jsonl.gz` |
| `training/3_filter_grpo_data.py` | | DAPO'nun soru havuzu: temizlenmiş train'den SFT'de kullanılmayan sorular (`sft_question_ids`, `unused_questions`): `python -m training.3_filter_grpo_data` → `data/bird/train/grpo.jsonl` |
| `training/4_pass_rate.py` | | Pass rate: SFT'li agent model `grpo.jsonl`'un her sorusunu harness'ta temperature 1 ile 4 kez (`ROLLOUTS`) çözer; final check'te evaluation model'e gidilmez (`accept_without_review`), doğruluğu gold ölçer. Veritabanı 500 MB'tan, bağlamı 12.288 token'dan büyük sorular atlanır. Model sunucusunu (8081) kendisi açar; sorular paralel (`WORKERS`), sunucu düşerse yeniden açılır ve kaldığı yerden sürer: `--model` başka bir agent model'i ölçer, `--unsolved-in` yalnızca o sonuçta 0 doğru olan soruları alır: `python -m training.4_pass_rate [--name <ad>] [--limit n] [--model <klasör>] [--unsolved-in results/training/<koşu>.jsonl]` → `results/training/<ad>.jsonl`; denemeler experience log'a ve memory'ye yazılmaz (`skip_experience`) |
| `training/5_pass_rate_filter.py` | | Pass rate filtresi (DAPO'nun dynamic sampling'inin eğitimden önceki hâli): 4 rollout'un 1–3'ü doğru olan sorular, kolaydan zora, `pass_rate` alanıyla: `python -m training.5_pass_rate_filter [results/training/<ad>.jsonl] [--out <dosya>]` → `data/bird/train/grpo_pass_rate_filtered.jsonl.gz` ya da `--out` (dosya varsa üzerine yazmaz, sonuna `_2`, `_3`... eklenir: `free_path`) |
| `training/sft.ipynb` | | SFT, Colab'da (Unsloth NVIDIA GPU ister, Mac'te çalışmaz): `training/2_rejection_sampling.py`'nin seçtiği konuşmalarla `Qwen3.5-0.8B`'ye LoRA. `tokenize_conversation`: konuşma adım adım kurulur; yalnızca assistant'ın tool call'ları kayba girer, bağlam ve tool sonuçları girmez. Veri Drive'da `SQLScout/training_data/conversations_filtered_sft.jsonl.gz`. 16.384 token'dan uzun konuşmalar atılır (GPU belleği yüzünden; kalan verideki uzun oranı yazılır), 50 soru eval'e ayrılır, 3 epoch (her epoch'un LoRA'sı kaydedilir). Çıktı Drive'da: `lora/`, `merged/` (Mac'te `mlx_lm.server --model` ile agent model olur) ve `sft_config.json` (ayarlar, sayılar, kayıplar) |
| `training/rlvr.ipynb` | | RLVR (DAPO ya da Dr. GRPO), Colab'da (tek GPU: L4 ya da A100; TRL `GRPOTrainer`, vLLM colocate, LoRA): SFT'li modelin kendi rollout'larıyla. Sorular `5_pass_rate_filter.py`'nin seçtiği 2.153 soru (`dapo_pass_rate_filtered.jsonl.gz`), `SEED` ile karışık sırada (bir güncellemenin soruları farklı zorluktan ve veritabanlarından gelsin); notebook soru seçmez. Kod GitHub'dan clone edilir (`main`, commit'i `dapo_config.json`'a yazılır); git'te olmayan veri Drive'dan gelir: sorular (`dapo_pass_rate_filtered.jsonl.gz`) ve bu soruların 54 veritabanıyla `data/prepared/`'deki dosyaları (Mac'te bir kez paketlenen `dapo_data.tar.gz`). `SQLEnvironment`: bir rollout'un ortamı; her tool call `agent.take_step`'ten geçer (harness'ın kuralları aynı), final check'te evaluation model yok, memory yok; ortam kapanınca (kabul, durma, budget sonu) modelin yeni tool call'u okunmaz ve rollout biter (`parse_response`; SFT'li model kabulden sonra da tool çağırıyor); reward gold'la aynı sonuç 1, değilse 0. Eğitimin başladığı model `START_MODEL`: `sft` (SFT'li model), `qwen` (Qwen'in kendi modeli; SFT'nin etkisini ölçmek için, çıktı klasörüne `_qwen` eklenir) ya da `rlvr140` (ikinci tur: SFT'li Dr. GRPO eğitiminin `checkpoint-140`'ı; `merge_lora` LoRA'yı SFT'li modele katar; SFT'li modelin 4 denemede hiç, bu modelin 1–3 kez çözdüğü 521 soruyla, `grpo_pass_rate_filtered_2.jsonl.gz`; klasöre `_rlvr140` eklenir). Yöntemi en üstteki `ALGORITHM` seçer: DAPO (`loss_type="dapo"`, advantage grubun std'sine bölünür) ya da Dr. GRPO (`loss_type="dr_grpo"`, `scale_rewards="none"`); ikisinde de `epsilon_high` 0.28, KL yok, kesilen rollout güncellemeye girmez; adım başına 16 soru × 16 rollout, LoRA rank 32, lr 2e-5, 2 epoch. Çıktı Drive'da `SQLScout/<ALGORITHM>_lr<lr>_seed<seed>/`: `checkpoints/`, `lora/`, `merged/` (Mac'te agent model olur) ve `<ALGORITHM>_config.json` |
| `training/uhem_jupyter.sh`, `training/uhem_train.sh` | | `rlvr.ipynb`'yi UHeM'in (Altay) H200 düğümünde çalıştıran Slurm işleri: ilki VS Code'un bağlanacağı Jupyter sunucusunu açar, ikincisi notebook'u baştan sona çalıştırır. Notebook Colab'da mı UHeM'de mi olduğunu kendisi anlar (`COLAB`); UHeM'de Drive'ın yerini `~/SQLScout_drive/` tutar; veritabanları eğitimin başında RAM'e (`/dev/shm`) kopyalanır, çünkü ağ diski yavaş; H200'de gradient checkpointing kapalı, vLLM'in GPU payı 0.5 (Colab'da açık ve 0.3) |
| `training/6_merge_lora.py` | | LoRA'yı modele katar: model (`Qwen3_5ForConditionalGeneration`) ve LoRA yüklenir, peft'in `merge_and_unload`'ı katar (CPU'da hesap float32'de), sonuç modelin tipinde (bf16) kaydedilir; tokenizer ve chat template modelden kopyalanır. Kaydedilen modelde MTP katmanları (`mtp.*`, tahmin hızlandırma için; `mlx_lm` kullanmaz) yoktur. Çıktı klasörü varsa üzerine yazmaz, sonuna `_2`, `_3`... eklenir (`free_path`). Argument verilmezse ikinci turun merge'ü (`MODEL_DIR`, `LORA_DIR`, `OUT_DIR`). LoRA eğitildiği modelin üstüne katılır (ikinci turunki SFT + `checkpoint-140`'ın): `python -m training.6_merge_lora [<model> <LoRA> <çıktı>]` |
| `requirements.txt` | | Bağımlılıklar; her yeni paket kullanıcıya sorularak eklenir |
| `tests/` | | Testler (API gerekmez, `test_api_answers` hariç). Test için küçük bir SQLite dosyası kod içinde oluşturulur |
| `docs/` | | Dokümanlar (Türkçe); post-training literatürü `docs/post_training/`; akış görseli Türkçe ve İngilizce iki PNG, üreticileri `docs/diyagram/` |
| `data/` | | Veri setleri ve hazırlanmış dosyalar; kod değil, git'e girmez. `data/bird/dev/`, `data/bird/train/` (`train.json`, `train_databases/`), `data/prepared/<db_id>/` (column profile'ları ve değer index'i) |
| `models/` | | Yerel model dosyaları; kod değil, git'e girmez. `models/Qwen3.5-0.8B/` (eğitilmemiş model), `models/Qwen3-Embedding-0.6B/` (memory). Eğitilmiş her model kendi klasöründe: `lora/` (eğitimin LoRA'sı) ve `merged/` (LoRA'nın katıldığı model; `mlx_lm.server` buradan yükler). `models/Qwen3.5-0.8B-sft/` SFT'li modeldir (ayrıca epoch checkpoint'leri ve `sft_config.json`). Dr. GRPO modelleri: `Qwen3.5-0.8B-sft-drgrpo-step<adım>` (SFT'li modelden), `Qwen3.5-0.8B-drgrpo-step<adım>` (Qwen'in kendi modelinden), `Qwen3.5-0.8B-sft-drgrpo-step140-round2-step64` (ikinci tur, `step140`'ın üstüne; agent model budur) |
| `results/`, `experience/` | | Deney sonuçları (`results/test_results/`: ölçümler; `results/training/`: eğitim koşuları) ve experience log (aşağıda); `run.py`'nin experience log'ları `experience/experience/`'da (`log.jsonl` ya da `--log` ile verilen ad), memory'nin sqlite'ları `experience/memory/`'de; hangi sonuç dosyasının ne olduğu `results/README.md`'de |

## Tool'lar

Agent her turda tek bir tool call yapar. Tool call'lar Qwen'in kendi tool-call biçimiyle yazılır. Her çağrı budget'tan bir düşer; reddedilen ve biçimi bozuk çağrılar da.

| Tool | Argument'lar | Agent'a giden | Akıştaki yeri |
|---|---|---|---|
| `search_values` | `query` | Kelimeyi içeren ya da ona benzer yazılan en ilgili 5 değer (3 harften kısa kelimede tam eşleşme): `tablo.sütun = 'değer'` | Adım 3 |
| `execute_sql` | `sql` | Gerçek sonuç (en fazla 20 satır; kırpıldıysa "hepsini görmeden submit edebilirsin" notu; boşsa ya da yalnızca 0/NULL ise `search_values` hatırlatması) ya da pre-check notu | Adım 4–6 |
| `submit` | `sql` | Cevap return edilir ya da final check notu | Adım 7 |

- **`search_values`:** Metin sütunlarının farklı değerlerinden kurulmuş bir SQLite FTS5 index'inde arar. Index trigram'lıdır (kelimenin bir parçası da eşleşir); adaylar `difflib` ile yazım benzerliğine göre sıralanır, böylece "Los Angles" araması "Los Angeles"ı bulur. Trigram 3 harften kısa metni arayamaz; kısa metin (ör. "UK") büyük/küçük harf farkı gözetmeden tam eşleşmeyle aranır. Index her veritabanı için bir kez kurulur ve `data/prepared/<db_id>/values.sqlite`'ta saklanır.

## `harness/database.py` fonksiyonları

| Function | Return |
|---|---|
| `execute(db_path, sql, timeout_seconds)` | `{"ok", "error", "timed_out", "columns", "rows", "row_count", "result_key"}`. `rows` en fazla 100 satır; `row_count` gerçek satır sayısı. `result_key` bütün satırlardan hesaplanır (aşağıda). Hata olursa `ok=False` ve `error` dolu |
| `explain(db_path, sql)` | `{"ok", "error", "plan"}`: `plan`, `EXPLAIN QUERY PLAN` satırları. Sözdizimi hatası, eksik tablo/sütun ya da ikinci bir komut varsa `ok=False` ve `error` dolu. Bulunamayan "çift tırnaklı" ad metin sayılmaz, hata verir |
| `schema(db_path)` | Tablo listesi: her biri `{"name", "columns", "foreign_keys"}`. Sütun: `{"name", "type", "primary_key"}`; foreign key: `{"column", "ref_table", "ref_column"}` |
| `profile(db_path, table)` | `{"table", "row_count", "columns"}`. Her sütun için: tip, NULL oranı, farklı değer sayısı, en sık 10 değer (en fazla 10 farklı değer varsa hepsi); sayısal değerlerin min ve max'ı |
| `descriptions(db_path)` | `{tablo: {sütun: açıklama}}`, BIRD'ün `database_description/<tablo>.csv` dosyalarından |

- **Salt okuma** iki katmanlıdır: veritabanı `mode=ro` ile açılır ve yalnızca `SELECT` / `WITH` ile başlayan sorgular kabul edilir.
- **Zaman aşımı:** keşif ve deneme sorguları (`execute_sql`) 50 saniye; ana sorgular (submit edilen SQL, puanlamada gold ve cevap) 200 saniye.
- **Result key:** Bütün satırlar alınır, tekrarlar atılır, satırlar sıralanır ve bunun hash'i alınır. Satır sırası önemsizdir, sütun sırası önemlidir; bu BIRD'ün resmi karşılaştırma kuralıdır. Puanlama yalnızca bu anahtarı kullanır.

## Agent loop

`harness/agent.py`'nin özü (sadeleştirilmiş). Her dal tek bir dosyaya gider:

```python
def run_steps(context):                                              # budget boyunca döngü
    for calls_left in range(config.MAX_TOOL_CALLS - 1, -1, -1):     # 10 tool call
        step = next_step(context)                                   # adım 2
        outcome = take_step(step, context)                          # adım 3–7
        if outcome == "accepted":
            return context.answer(sql, "ok")
        if outcome == "stopped":                                   # takıldı → adım 8
            return None
        # kalan budget son sonucun altına yazılır
    return None                                                     # budget bitti → adım 8


def take_step(step, context):                                       # tek bir tool call
    earlier = earlier_calls(step, context)
    if step["error"]:                                               # tool call okunamadı: reddedilir
        result = step["error"]
    elif len(earlier) >= config.MAX_REPEATS:                        # 3. tekrar: durur
        return "stopped"
    elif earlier:                                                   # aynı çağrı: önceki sonuç döner
        result = "Not run again: ..." + earlier[0]["result"]
    elif step["tool"] == "search_values":
        result = search_values.run(query, context)                  # adım 3
    elif step["tool"] == "execute_sql":
        result = execute_sql.run(sql, context)                      # adım 4–6
    else:
        outcome = submit.run(sql, context)                          # adım 7
        if outcome["done"]:
            return "accepted"
        if outcome["stopped"]:
            return "stopped"                                        # final check 2 kez geçmedi
        result = outcome["note"]                                    # kontrolün notu → adım 2
    context.add(step, result)
    return None
```

## Ayarlar ve sabitler

Tablodaki her değer ya `config.py`'de ya da kullanıldığı dosyanın başındadır: model isteği `llm/client.py`; örnekleme ve kalan budget notu `harness/agent.py`; zaman aşımı, satır sınırları ve profildeki değer sayısı `harness/database.py`; agent'a gösterilen sonuç `harness/tools/execute_sql.py`; arama `harness/tools/search_values.py`; profil ayrıntıları `harness/context/prepare.py`; benzerlik eşiği `harness/context/memory.py`; örneklem `experiments/evaluate.py`.

| Sabit | Değer | Akıştaki yeri |
|---|---|---|
| Agent model | `AGENT_MODEL = "models/Qwen3.5-0.8B-sft-drgrpo-step140-round2-step64/merged"` (sunucuya verilen klasör; SFT, sonra iki tur Dr. GRPO), `AGENT_MODEL_URL`: yerel `mlx_lm.server` (`http://127.0.0.1:8080/v1`). Hedef `Qwen3.5-4B` (`mlx-community/Qwen3.5-4B-bf16`) | Adım 2–7 |
| Evaluation model | `EVALUATION_MODEL = "nvidia/nemotron-3-ultra-550b-a55b"`, `EVALUATION_MODEL_URL`: NVIDIA API'si (build.nvidia.com, ücretsiz katman); key `.env`'de (`NVIDIA_API_KEY`). `EVALUATION = False` ile kapanır: final check'te ona gidilmez. Eğitim verisini de bu model üretti. Hedef yerel `Qwen3.6-27B` (4-bit) | Adım 7 |
| Tool-call budget | 10 (`MAX_TOOL_CALLS`). Reddedilen istekler de sayılır | Adım 2, 8 |
| Kalan budget | Her sonucun altında yazar; son 2 hakta "submit et" hatırlatması da eklenir (`BUDGET_WARNING`) | Adım 2 |
| Tekrar sınırı | Aynı çağrı 3. kez tekrarlanırsa agent durur (`MAX_REPEATS`). `submit` tekrar sayılmaz | Adım 2, 8 |
| Memory | En fazla 3 benzer çözülmüş soru (`MEMORY_EXAMPLES`), benzerlik en az 0.7 (`MEMORY_MIN_SIMILARITY`: BIRD dev soruları arasında 0.7'nin altı çoğunlukla alakasız, üstü aynı tabloları paylaşıyor); `MEMORY = True`, `--no-memory` ile `False` (ne okunur ne yazılır) | Adım 1 |
| Search sonuç sayısı | 5 | Adım 3 |
| Değer index'i | 100 karakterden uzun metinler index'e girmez; bir aramada index'ten en fazla 200 aday benzerlikle sıralanır | Adım 3 |
| Benzer yazım eşiği | `difflib` benzerliği en az 0.8 | Adım 3 |
| Başlangıç bağlamı | Bütün şema ve column profile'ları; BIRD dev'de en fazla ~12K token | Adım 1 |
| Profildeki değerler | Metin sütunlarında en sık 10 değer (en fazla 10 farklı değer varsa hepsi), en fazla 40 karakter; farklı değer sayısı dolu satırların en az %90'ı olan sütunlarda yalnızca 3 (`PROFILE_UNIQUE_RATIO`, `PROFILE_UNIQUE_VALUES`); değerlerinin çoğu 40 karakterden uzun serbest metinde hiç; sütun açıklamasını tekrar eden "value description" yazılmaz; sayısal sütunlarda yalnızca min ve max | Adım 1 |
| Zaman aşımı / satır sınırı | Keşif 50 saniye (`EXPLORE_TIMEOUT_SECONDS`), ana sorgu 200 saniye (`ANSWER_TIMEOUT_SECONDS`) / 100 satır; 1 milyondan çok farklı satır dönen sorgu hata sayılır (`MAX_TOTAL_ROWS`; tekrarlar sayılmaz) | Adım 6, 7 |
| Agent'a gösterilen sonuç | En fazla 20 satır, hücre başına en fazla 100 karakter | Adım 6 |
| Final check tekrarı | 2 kez geçmezse agent durur (`FINAL_CHECK_TRIES`) | Adım 7, 8 |
| Model üretimi | Temperature 0 (en olası cevap); son çağrı reddedildiyse ya da tekrarsa sıradaki adım temperature 0.7 ile örneklenir (`RETRY_TEMPERATURE`); top_p 0.8; thinking modu kapalı | Adım 2, 7 |
| Model isteği | API'ye iki istek arası en az 2 saniye (`API_REQUEST_GAP_SECONDS`, `config.py`; yerel sunucuda beklenmez); cevap en fazla 1024 token; bir isteğin toplam süresi en fazla 300 saniye (`LLM_TIMEOUT_SECONDS`; cevap parça parça okunur, süre dolunca kesilip yeniden denenir); geçici API hatasında (408, 429, 5xx; ücretsiz katman hesap başına ~40 istek/dakika) 9 deneme, bekleme 2 sn'den başlayıp ikiye katlanır (`RETRY_FIRST_WAIT_SECONDS`; toplam ~8.5 dk); yerel sunucuya bağlanılamazsa hemen hata; 401/402'de (key ya da kredi) koşu durur | |
| Örneklem | `--limit n`: soruların seed 0 ile seçilmiş sabit bir örneklemi, veri setindeki sırayla (`SAMPLE_SEED`). Aynı n hep aynı soruları seçer | |

## Kayıt biçimleri

**`results/test_results/<deney>.jsonl`** ve **`results/training/<deney>.jsonl`** (her deney için bir dosya; tekrar koşular ayrı adlarla):
- İlk satır deneyin kendisidir: deney adı, `run` (ad ve ilk başlama zamanı; memory'de koşuyu ayırt eder, sürdürülen koşu aynısını kullanır), veri seti (`bird`), split (`dev` ya da `train`), `--questions` (soru dosyası, verildiyse), `--limit`, soru sayısı, kodun git commit'i (`code`: commit ve commit edilmemiş değişikliklerin hash'i, yoksa boş), bütün ayarlar (`config.py` ve dosyaların başındaki sabitler; agent model ve evaluation model dahil), prompt metinleri ve koşu başlarken memory'deki satır sayısı (`memory_rows`, split başına; memory koşular boyunca dolduğu için sonuç buna bağlıdır). `experiments/baseline.py`'nin dosyasında ise model, temperature ve prompt.
- Sonraki her satır bir sorudur: `question_id`, `db_id`, `question`, `evidence`, `sql` (cevap), `label`, `error_message` (cevap yoksa nedeni), `correct`, `tool_calls`, `executions` (gerçek çalıştırma sayısı), `stop_reason` (agent neden cevap kabul edilmeden durdu), `evaluations` (agent'ın submit ettiği her SQL için evaluation model'in kararı `approved`, gerekçesi `reason` ve SQL'in gerçekten doğru olup olmadığı `correct`), `evaluation_error` (evaluation model'in API'sine ulaşılamadıysa), `steps` (her tool call ve observation), `memory_examples` (bağlama eklenen benzer soruların metni), `prompt_tokens`, `completion_tokens`, `retries` (modele giden isteklerin yeniden deneme sayısı), `seconds`, `messages` (experience log: agent model'in gördüğü konuşmanın tamamı; sistem prompt'u, adım 1'in bağlamı, her tool call ve observation; tool tanımları başlıktaki `prompts.TOOLS`). Gold SQL hata verirse `gold_error`, model cevap vermezse `error` da yazılır.

**`experience/experience/<ad>.jsonl`** (`run.py`'nin experience log'u; her çalıştırma bir satır, sona eklenir): zaman, `split = use`, `db_id`, soru, evidence, model adları (`agent_model`, `evaluation_model`), `tools` (modele sunulan tool tanımları) ve `Context.answer`'ın döndürdüğü her şey (cevap, label, `messages` dahil); doğru SQL olmadığı için `correct` boş.

## Yazım sırası

Sistem küçük aşamalarla yazılır: her aşama tek bir parça ekler, `pytest tests/` ve tek bir gerçek soruyla (`run.py`) denenir, kullanıcı onaylayınca sonrakine geçilir. Kullanıcıya 2–3 cümleyle ne yapıldığı ve nasıl denendiği anlatılır.

Akışın 8 adımı tamam. Sıradaki aşamalar:
1. **Agent eğitimi:** yalnızca train sorularıyla. İlk adım SFT (`training/sft.ipynb`, Colab'da; experience log'la), ikincisi RLVR (`training/rlvr.ipynb`, Colab'da; DAPO ya da Dr. GRPO; SFT'li modelin kendi rollout'larıyla); sonrası (distillation) açık.
2. **Yerel modeller:** makale rakamları için agent model (Qwen3.5-4B) ve evaluation model yerelde.

## Diyagram

Akış görseli `docs/diyagram/akis_diyagrami.py` ile üretilir; kullanımı dosyanın başında yazar. Akış değişirse görsel ve [AGENTIC_FLOW.md](AGENTIC_FLOW.md) birlikte güncellenir.
