"""Değiştirilebilecek ayarlar: modeller, agent'ın sınırları, memory ve dosyaların yeri. Bir dosyaya özgü sabitler (ör.
arama eşiği, gösterilen satır sayısı, zaman aşımları) o dosyanın başındadır."""

from pathlib import Path

# Modeller. Eğitim verisi toplarken agent model de evaluation model de NVIDIA API'sindeki büyük model (key .env'de).
# Yerel agent model için: AGENT_MODEL = "models/Qwen3.5-0.8B", AGENT_MODEL_URL = "http://127.0.0.1:8080/v1"
# (mlx_lm.server, komut CLAUDE.md'de; adı, sunucuya --model ile verilen klasördür).
AGENT_MODEL = "nvidia/nemotron-3-ultra-550b-a55b"
AGENT_MODEL_URL = "https://integrate.api.nvidia.com/v1"
EVALUATION_MODEL = "nvidia/nemotron-3-ultra-550b-a55b"
EVALUATION_MODEL_URL = "https://integrate.api.nvidia.com/v1"
API_REQUEST_GAP_SECONDS = 1.5  # API'ye iki istek arası en az bu kadar (ücretsiz katman ~40 istek/dakika); yerel sunucuda beklenmez
EMBEDDING_MODEL = "models/Qwen3-Embedding-0.6B"  # memory'nin benzerlik ölçtüğü model (proje kökündeki klasör)

# Agent
MAX_TOOL_CALLS = 10  # bir sorudaki en fazla tool call; reddedilen çağrılar da sayılır
MAX_REPEATS = 3  # aynı çağrı bu kadar kez tekrarlanırsa agent durur
FINAL_CHECK_TRIES = 2  # final check bu kadar kez geçmezse agent durur

# Memory
MEMORY = True  # False: benzer çözülmüş sorular bağlama eklenmez, memory'ye yazılmaz (--no-memory)
MEMORY_EXAMPLES = 3  # bağlama eklenen en fazla benzer çözülmüş soru

# Dosyaların yeri
PROJECT_DIR = Path(__file__).parent
BIRD_DEV_DIR = PROJECT_DIR / "data" / "bird" / "dev"
BIRD_TRAIN_DIR = PROJECT_DIR / "data" / "bird" / "train"
PREPARED_DIR = PROJECT_DIR / "data" / "prepared"  # column profile'ları ve değer index'i
RESULTS_DIR = PROJECT_DIR / "results"
EXPERIENCE_LOG = PROJECT_DIR / "experience" / "log.jsonl"
MEMORY_DB = PROJECT_DIR / "experience" / "memory.sqlite"
