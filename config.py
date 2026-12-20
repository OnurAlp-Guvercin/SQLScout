"""Değiştirilebilecek ayarlar: modeller, agent'ın sınırları, memory ve dosyaların yeri. Bir dosyaya özgü sabitler (ör.
arama eşiği, gösterilen satır sayısı, zaman aşımları) o dosyanın başındadır."""

from pathlib import Path

# Agent model: yerel mlx_lm.server (komut CLAUDE.md'de); adı, sunucuya --model ile verilen klasördür.
AGENT_MODEL = "models/Qwen3.5-0.8B-sft-drgrpo-step140-round2-step64/merged"
AGENT_MODEL_URL = "http://127.0.0.1:8080/v1"

# Evaluation model: final check'te cevabı değerlendiren, NVIDIA API'sindeki büyük model (key .env'de).
EVALUATION = True  # False: evaluation model'e gidilmez, hatasız çalışan cevap kabul edilir
EVALUATION_MODEL = "nvidia/nemotron-3-ultra-550b-a55b"
EVALUATION_MODEL_URL = "https://integrate.api.nvidia.com/v1"
API_REQUEST_GAP_SECONDS = 2  # API'ye iki istek arası en az (ücretsiz katman ~40 istek/dakika); yerel sunucuda beklenmez

# Agent'ın sınırları
MAX_TOOL_CALLS = 10  # bir sorudaki en fazla tool call; reddedilen çağrılar da sayılır
MAX_REPEATS = 3  # aynı çağrı bu kadar kez tekrarlanırsa agent durur
FINAL_CHECK_TRIES = 2  # final check bu kadar kez geçmezse agent durur

# Memory: benzer çözülmüş sorular
MEMORY = True  # False: benzer çözülmüş sorular bağlama eklenmez, memory'ye yazılmaz (--no-memory)
MEMORY_EXAMPLES = 3  # bağlama eklenen en fazla benzer çözülmüş soru
EMBEDDING_MODEL = "models/Qwen3-Embedding-0.6B"  # benzerliği ölçen model (proje kökündeki klasör)

# Dosyaların yeri
PROJECT_DIR = Path(__file__).parent
BIRD_DEV_DIR = PROJECT_DIR / "data" / "bird" / "dev"
BIRD_TRAIN_DIR = PROJECT_DIR / "data" / "bird" / "train"
PREPARED_DIR = PROJECT_DIR / "data" / "prepared"  # column profile'ları ve değer index'i
RESULTS_DIR = PROJECT_DIR / "results"
EXPERIENCE_LOG = PROJECT_DIR / "experience" / "experience" / "log.jsonl"  # run.py'nin experience log'u
MEMORY_DB = PROJECT_DIR / "experience" / "memory" / "memory.sqlite"  # memory'nin sqlite'ları bu klasörde
