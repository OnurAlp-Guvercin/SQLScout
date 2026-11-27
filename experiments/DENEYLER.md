# Deneyler

Kullanıcı "deneylere başla" derse bu beş deney çalıştırılır. Kullanıcıya yalnızca soru sayısı sorulur (`n`, ör. 20). Aynı `n` hep aynı soruları seçer, yani beş deney aynı sorularda karşılaştırılır.

**Önce:** Yerel model sunucusu açık olmalı (`mlx_lm.server`, komut CLAUDE.md'de). Komutlar proje kökünden, sanal ortamda ve **sırayla** çalışır; aynı anda çalışırsa API 429 hatası verir. Çıktı bir boruya verilmez, `results/`'a yazılır. Aynı adlı eski sonuçların üzerine yazılır.

| Deney | Ne ölçer | Komut |
|---|---|---|
| `base_small_<n>` | 0.8B, tool'suz tek SQL | `python -m experiments.baseline --name base_small_<n> --model models/Qwen3.5-0.8B --limit <n> > results/base_small_<n>.log 2>&1` |
| `base_large_<n>` | Nemotron, tool'suz tek SQL | `python -m experiments.baseline --name base_large_<n> --model nvidia/nemotron-3-ultra-550b-a55b --limit <n> > results/base_large_<n>.log 2>&1` |
| `agentic_<n>` | Sistemin tamamı: agent model 0.8B, evaluation model Nemotron | `python -m experiments.evaluate --name agentic_<n> --limit <n> > results/agentic_<n>.log 2>&1` |
| `agentic_no_memory_<n>` | Aynısı, memory olmadan (benzer çözülmüş sorular eklenmez) | `python -m experiments.evaluate --name agentic_no_memory_<n> --limit <n> --no-memory > results/agentic_no_memory_<n>.log 2>&1` |
| `large_agentic_<n>` | Agent model de evaluation model de Nemotron | `python -m experiments.evaluate --name large_agentic_<n> --limit <n> --agent-model nvidia/nemotron-3-ultra-550b-a55b > results/large_agentic_<n>.log 2>&1` |

**Sonra:** `python -m experiments.report results/*_<n>.jsonl` ile tek tablo. Kullanıcıya bu tabloyu, deneyler arasındaki farkı ve agentic deneylerin tek SQL'e göre hangi soruları kazanıp kaybettiğini kısaca anlat.

**Süre ve maliyet:** API modelleri NVIDIA'nın ücretsiz katmanında, para harcanmaz. Hızı dakikadaki istek sınırı belirler (~35 istek/dakika; bir agentic soru agent model API'deyse ~12, yerelse ~2 API isteği).
