"""Projedeki bütün sabitler. Sayılar yalnızca burada durur.
Her değerin anlamı KOD_YAPISI.md "config.py sabitleri" tablosunda."""

from pathlib import Path

# Yollar
PROJECT_DIR = Path(__file__).parent
BIRD_DEV_DIR = PROJECT_DIR / "data" / "bird" / "dev"
BIRD_TRAIN_DIR = PROJECT_DIR / "data" / "bird" / "train"
TRAIN_QUESTIONS = BIRD_TRAIN_DIR / "train_distinct.json"  # experiments.evaluate --split train bunu okur (training/distinct_train.py)
TRAIN_DISTINCT_RATIO = 0.25  # her veritabanından birbirine en az benzeyen soruların bu oranı seçilir
PREPARED_DIR = PROJECT_DIR / "data" / "prepared"
RESULTS_DIR = PROJECT_DIR / "results"

# Değerlendirme
SAMPLE_SEED = 0  # --limit n: soruların bu seed'le seçilmiş sabit bir örneklemi
EVAL_WORKERS = 8  # aynı anda çalışan soru sayısı; yerel sunucu bunları batch'ler
API_EVAL_WORKERS = 4  # agent model API'deyse aynı anda çalışan soru sayısı (8'de 429 hatası verdi)

# Modeller: her modelin adı ve adresi. Yerel modeller mlx_lm.server'da (komut CLAUDE.md'de; adı, sunucuya --model ile
# verilen proje kökündeki klasördür), diğerleri NVIDIA API'sinde (build.nvidia.com, ücretsiz katman; key .env'de). Başka
# bir yerel model için ikinci bir mlx_lm.server'ı başka bir port'ta açıp buraya eklemek yeter. Makale rakamları sonda
# yerel Qwen3.5-4B ile alınır.
MODELS = {
    "models/Qwen3.5-0.8B": "http://127.0.0.1:8080/v1",
    "nvidia/nemotron-3-ultra-550b-a55b": "https://integrate.api.nvidia.com/v1",
}
AGENT_MODEL = "models/Qwen3.5-0.8B"  # agent loop'taki model (adım 2–7); experiments.evaluate ve run.py: --agent-model
EVALUATION_MODEL = "nvidia/nemotron-3-ultra-550b-a55b"  # final check'te cevabı değerlendiren model (adım 7); agent model'le aynı da olabilir; --evaluation-model
LLM_API_KEY_NAME = "NVIDIA_API_KEY"  # key .env dosyasında durur; yalnızca https adreslerine gönderilir
TEMPERATURE = 0  # agent model ve evaluation model her adımda en olası cevabı seçer
TOP_P = 0.8
RETRY_TEMPERATURE = 0.7  # son çağrı reddedildiyse ya da tekrarsa sıradaki adım bununla örneklenir (0'da aynısı gelir)
MAX_NEW_TOKENS = 1024
LLM_TIMEOUT_SECONDS = 300  # bir isteğin toplam süresi; geçerse kesilip yeniden denenir
API_PARALLEL = 4  # API'ye aynı anda giden en fazla istek
API_MIN_INTERVAL_SECONDS = 1.7  # API'ye giden iki istek arası en az bu kadar; ücretsiz katman hesap başına ~40 istek/dakika, bu ~35
LLM_RETRIES = 8  # geçici hatada bekleme 5, 10, 20, ... 320 sn

# Agent loop (adım 2)
MAX_TOOL_CALLS = 10  # agent'ın tool-call budget'ı; reddedilen ve bozuk çağrılar da sayılır
BUDGET_WARNING = 2  # kalan budget her sonucun altında yazar; bu kadar kalınca "submit et" hatırlatması da eklenir
MAX_REPEATS = 3  # aynı çağrı bu kadar kez tekrarlanırsa agent takılmış sayılır: durur (adım 8)

# Guardrail'ler (her adım)
SHOWN_ROWS = 20  # agent'ın gördüğü en fazla satır
SHOWN_CELL_CHARS = 100  # agent'ın gördüğü hücre başına en fazla karakter

# Search (adım 3)
SEARCH_RESULTS = 5
SEARCH_SIMILARITY = 0.8  # difflib benzerliği
SEARCH_CANDIDATES = 200  # FTS5 index'ten benzerlik sıralamasına giden en fazla değer
INDEX_VALUE_MAX_CHARS = 100  # bundan uzun metinler (ör. yorum gövdeleri) değer index'ine girmez

# Veritabanı: gerçek çalıştırma (adım 6)
EXPLORE_TIMEOUT_SECONDS = 50  # execute_sql: keşif ve deneme sorguları
ANSWER_TIMEOUT_SECONDS = 200  # ana sorgular: submit edilen SQL (final check) ve puanlamadaki gold ile cevap
MAX_RESULT_ROWS = 100
MAX_TOTAL_ROWS = 1_000_000  # bundan çok satır dönen sorgu hata sayılır (belleği korur); BIRD dev'in en büyük gold'u ~278 bin

# Final check (adım 7)
FINAL_CHECK_TRIES = 2  # 2 kez geçmezse agent durur (adım 8)

# Experience log (soru bittikten sonra): ileride agent'ın eğitim verisi
EXPERIENCE_LOG = PROJECT_DIR / "experience" / "log.jsonl"

# Memory (adım 1): daha önce doğru çözülmüş en benzer sorular bağlama eklenir
MEMORY = True  # ablation (experiments.evaluate --no-memory): False ise bellek ne okunur ne yazılır
MEMORY_DB = PROJECT_DIR / "experience" / "memory.sqlite"
EMBEDDING_MODEL = "models/Qwen3-Embedding-0.6B"  # proje kökündeki klasör
MEMORY_EXAMPLES = 3  # bağlama eklenen en fazla örnek
MEMORY_MIN_SIMILARITY = 0.7  # BIRD dev soruları arasında 0.7 altı çoğunlukla alakasız, üstü aynı tabloları paylaşıyor

# Column profile (adım 1)
PROFILE_TOP_VALUES = 10  # metin sütunlarında en sık 10 değer (en fazla 10 farklı değer varsa hepsi); diğerlerini agent search_values ile bulur
PROFILE_VALUE_MAX_CHARS = 40
PROFILE_UNIQUE_RATIO = 0.9  # farklı değer sayısı dolu satırların en az bu oranıysa sütun neredeyse tekil (ID, isim)
PROFILE_UNIQUE_VALUES = 3  # neredeyse tekil metin sütunlarında gösterilen örnek değer sayısı (token tasarrufu)
