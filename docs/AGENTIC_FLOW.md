# SQLScout

**Agent loop, final check ve memory ile agentic Text-to-SQL.**

Agent model soruyu tool'larla çözer: değer arar, SQL dener, sonuca bakar, düzeltir. Cevap olarak seçtiği SQL'i `submit` eder; cevap bir final check'ten geçer ve dönen her cevap gerçekten çalıştırılmıştır. Final check'te cevabı evaluation model değerlendirir. Agent model yerel bir modeldir; evaluation model API'deki büyük modeldir (eğitim verisini de o üretti). Tasarımın dayandığı literatür [ARASTIRMA.md](ARASTIRMA.md), kodun yapısı [KOD_YAPISI.md](KOD_YAPISI.md) dosyasında.

## Akış

**Kısaca:** soru → başlangıç bağlamı (1) → agent döngüsü: değer ara (3), SQL dene (4–6) → `submit` → final check (7) → cevap. Agent cevap kabul edilmeden durursa fallback answer döner (8).

![SQLScout akışı](SQLScout_akis_TR.png)

| Renk | Bileşen |
|---|---|
| 🟦 Mavi | Agent model |
| 🟩 Yeşil | Harness (LLM yok) |
| 🟥 Kırmızı | Gerçek veritabanı |
| 🩵 Turkuaz | Evaluation model |
| 🟪 Mor | Harness kararı (final check) |
| ⬜ Kesikli | Soru bittikten sonra: experience log, agent eğitimi (ileride) |
| ⚪ Beyaz, yuvarlak | Sistemin dışı: kullanıcının sorusu ve dönen cevap |

Ok renkleri: **siyah** tool call, **mavi** agent'a dönen observation, **mor** karar sonucu, **kesikli** soru bittikten sonra.

## Terimler

| Terim | Anlamı |
|---|---|
| Agent | Tool çağırarak soruyu çözen döngü |
| Agent model | Agent döngüsündeki yerel model (şu an SFT, sonra iki tur Dr. GRPO ile eğitilmiş `Qwen3.5-0.8B`); experience log'la eğitilen model |
| Evaluation model | Final check'te submit edilen cevabı değerlendiren, API'deki büyük model (şu an `Nemotron 3 Ultra`) |
| Small model, large model | Yalnızca boyutu anlatır (ör. 0.8B, 550B); rol değildir |
| Tool call | Agent'ın bir turda yaptığı tek istek (ör. `execute_sql`) |
| Observation | Bir tool call'dan sonra agent'a dönen sonuç |
| Tool-call budget | Bir soruda yapılabilecek en fazla tool call sayısı (10) |
| Trial loop | Agent'ın ara, dene, sonuca bak, düzelt diye döndüğü döngü (adım 2–6) |
| Column profile | Bir sütunun özeti: tipi, NULL oranı, en sık değerleri (az değerli sütunlarda hepsi), sayısalsa min ve max |
| Harness | Agent'ın etrafındaki normal kod: tool'ları çalıştırır, kontrolleri yapar, agent'ı durdurur. İçinde LLM yok |
| Pre-check | SQL çalıştırılmadan önce harness'ın yaptığı ucuz kontroller: salt okuma mı, `EXPLAIN` hata veriyor mu, cache'te var mı (adım 5) |
| Cache | Aynı soru içinde daha önce çalışmış SQL'lerin saklanan sonuçları; aynı SQL yeniden çalıştırılmaz |
| Final check | Cevap dönmeden önceki son kontrol, iki kapı: submit edilen SQL hatasız çalışıyor mu, evaluation model onu doğru buluyor mu (adım 7) |
| Evidence | BIRD'ün her soruyla birlikte verdiği kısa ipucu metni (ör. "iade edilen = `status = 'returned'`") |
| Result key | Bir sorgu sonucunu karşılaştırmak için kullanılan anahtar. Sonucun bütün satırları küme olarak alınır: satır sırası ve tekrar eden satırlar önemsiz, sütun sırası önemli (BIRD'ün resmi kuralı). Cevap, result key'i doğru SQL'inkiyle aynıysa doğrudur |
| Fallback answer | Hiçbir cevap kabul edilmediğinde dönen cevap: agent'ın submit ettiği ve hatasız çalışan son SQL; `fallback` etiketi taşır, güveni düşüktür |
| Label | Dönen cevabın etiketi: `ok` (kabul edildi), `fallback` (kabul edilmedi ama submit edilmiş ve hatasız çalışan bir SQL var; düşük güven), `no_answer` (böyle bir SQL yok; SQL yerine hata mesajı döner) |
| Base | Karşılaştırma için tool'suz tek SQL: model adım 1'in bağlamını görür ve tek seferde bir SQL yazar (`experiments/baseline.py`) |
| Memory | Sistemin daha önce doğru çözdüğü soruların (soru, evidence, SQL) embedding'leriyle tutulduğu küçük veritabanı (`experience/memory/memory.sqlite`); yeni bir soruya en benzer 3'ü adım 1'in bağlamına eklenir |
| Experience log | Her sorunun agent konuşmasının tamamının, cevabın ve cevap doğru mu bilgisinin kaydı; koşunun sonuç dosyasında durur. Agent model'in eğitim verisi buradan çıkar |
| Split | Verinin bölümü: train (eğitim) ya da dev (değerlendirme). Eğitime yalnızca train girer |
| SFT | Modeli doğru örnekleri taklit ettirerek eğitmek |
| On-policy distillation | Agent model'in kendi denemelerini daha büyük bir modelin düzeltmesiyle eğitmek |
| RL | Modeli denemelerinin sonucuna göre reward ve ceza vererek eğitmek |
| RLVR | Reward'u kuralla doğrulanabilen RL; bizde submit edilen SQL'in sonucu gold'unkiyle aynıysa 1, değilse 0. Yöntem DAPO ya da Dr. GRPO (`training/rlvr.ipynb`) |
| Guardrail | Harness'ın agent'ı koruyan kuralları: okunamayan çağrı reddedilir, aynı çağrı tekrar çalıştırılmaz, uzun sonuç kırpılır |
| Temperature | Modelin cevabındaki rastgelelik: 0'da hep en olası cevap, büyüdükçe daha çeşitli |
| EXPLAIN | Veritabanının sorguyu çalıştırmadan planını göstermesi. SQLite'ta sözdizimi ve eksik tablo/sütun hatalarını da çalıştırmadan yakalar |
| Aşama | Tek bir parça ekleyen, numaralı küçük iş (KOD_YAPISI.md "Yazım sırası") |

## Bileşenler

- **Agent model:** Her adımda hangi tool'u çağıracağına karar verir. Yerel `mlx_lm.server`'daki `Qwen3.5-0.8B`; hedef `Qwen3.5-4B`. Şu an SFT, sonra iki tur Dr. GRPO ile eğitilmiş hâli kullanılır (`models/Qwen3.5-0.8B-sft-drgrpo-step140-round2-step64/merged`).
- **Harness (düz Python, LLM yok):** Tool'ları çalıştırır, kontrolleri ve final check'i yapar, agent'ı durdurur. Guardrail'leri de o uygular.
- **Veritabanı (SQLite, salt okunur):** `execute_sql`. Doğru SQL agent'ın bağlamına hiç girmez, yalnızca puanlamada kullanılır.
- **Evaluation model:** Submit edilen her cevabı değerlendirir (adım 7). NVIDIA API'sindeki `Nemotron 3 Ultra` (550B, 55B aktif); train sorularında agent model olarak koşup eğitim verisini de o üretti. Hedef yerel `Qwen3.6-27B` (4-bit).

İki modelin adı ve adresi `config.py`'de (`AGENT_MODEL`, `EVALUATION_MODEL`); model değiştirmek için orası düzenlenir.

## Akış adım adım

Görseldeki numaralar bu adımlardır. İş bölümü basit:
- **Agent** ne yapılacağına karar verir: hangi tool, hangi SQL, ne zaman `submit`.
- **Harness** geri kalan her şeye karar verir: kontroller, final check, durma.

Tool argümanları ve sayısal sınırlar [KOD_YAPISI.md](KOD_YAPISI.md) dosyasında.

### 1. Başlangıç bağlamı

**Neden:** Her search bir tool call harcar. Bilgi baştan verilirse budget denemeye kalır.

Harness agent'a şunları verir:
- Soru ve varsa evidence.
- Şema: tablolar, sütunlar, BIRD'ün sütun açıklamaları, foreign key'ler.
- Column profile'ları. Metin sütunlarında en sık 10 değer (en fazla 10 farklı değeri olan sütunlarda, ör. `status`, bütün değerler); geri kalan değerleri agent gerekirse `search_values` ile bulur. Neredeyse her satırı farklı olan metin sütunlarında (ör. isimler, kodlar) yalnızca 3 örnek: on isim yazılışı öğretmez, yalnızca bağlamı uzatır. Değerlerinin çoğu uzun serbest metin olan sütunlarda (ör. yorumlar) hiç örnek yok; kırpılmış cümleler yazılış öğretmez. Sütun açıklamasını tekrar eden değer açıklaması yazılmaz. Sayısal sütunlarda yalnızca en küçük ve en büyük değer. Boşluklu, özel karakterli ya da SQL kelimesi olan adlar (ör. `` `order` `` tablosu) backtick içinde gösterilir; agent onları öyle yazar.
- **Benzer çözülmüş sorular (memory):** Soruya en benzer, sistemin daha önce kendi koşularında doğru çözdüğü en fazla 3 soru, SQL'leriyle birlikte; şemadan sonra, evidence ve sorudan önce. Başlıkları "başka bir veritabanından gelebilirler, işine yararsa kullan" der; kullanıp kullanmamaya model karar verir. Benzerlik, soru + evidence metninin embedding'iyle (`Qwen3-Embedding-0.6B`) ölçülür; eşiğin altındakiler eklenmez. Memory boş başlar: her soru bitince cevabı embedding'iyle yazılır; dışarıdan (ör. BIRD'ün gold SQL'leri) hiçbir şey konmaz. "Doğru" sayılan: train'de (eğitim verisi toplanırken) gold'a göre doğru olanlar (`correct`); değerlendirmede ve kullanımda evaluation model'in onayladıkları (`label = ok`), çünkü orada gold'a bakmak kopya olur. Soru daha önce çözüldüyse kendisi de örnek olarak gelir; aynı soru birden çok kez çözüldüyse bir kez. Değerlendirmede yalnızca train ve aynı koşuda daha önce çözülmüş sorular örnek olur; koşu, adı (`--name`) ve ilk başlama zamanıyla ayırt edilir: aynı adla kaldığı yerden sürdürülen koşu aynı koşudur; aynı sorular yeni bir adla yeniden ölçülünce önceki koşunun cevapları görünmez. Sorular sırayla çalışır: bir soru aynı koşuda kendisinden önce çözülenleri görebilir; gösterilen örnekler sonuç satırına yazılır (`memory_examples`). Cevabı değerlendiren evaluation model (adım 7) bu örnekleri görmez.

BIRD dev'de bu bağlam en fazla ~12K token; modelin bağlam sınırının çok altında.

→ 2

### 2. Agent ne yapacağına karar verir

Agent her turda tek bir tool call yapar. Ne yapacağına ve hangi sırayla yapacağına kendisi karar verir; prompt yalnızca tool'ları ve ne işe yaradıklarını anlatır. Agent örnek bir sorguyla başlayabilir, önce veriyi keşfedebilir (ör. bir sütunda hangi değerler var, iki tablo nasıl bağlanıyor) ya da önce bir değeri arayabilir.
- Bir sorgu denemek ya da veriyi keşfetmek istiyorsa → `execute_sql` → 4
- Bir değerin veritabanında nasıl yazıldığını bilmiyorsa → `search_values` → 3
- Çalıştırdığı bir SQL soruyu cevaplıyorsa → o SQL'le `submit` → 7. Arada attığı sorgular (kontrol, düzeltme) cevabı etkilemez

Her observation'dan sonra agent buraya döner. Agent model her adımda en olası cevabı seçer (temperature 0). Son çağrısı reddedildiyse ya da bir tekrarsa, aynı girdiye yine aynı cevabı vereceği için sıradaki adım örneklenir (temperature 0.7). Her tool call budget'tan bir düşer (en fazla 10). Reddedilen istekler ve tool call olarak okunamayan çıktılar da sayılır; okunamayan her çıktıya aynı ret notu döner ("tool'lardan birini argument'ıyla çağır"). SQL argument'ının etrafındaki ```sql işaretleri ve baştaki `--` yorum satırları atılır; küçük modeller bunları sık ekler. Her sonucun altında kalan tool call sayısı yazar; son 2 hakta "çalıştırdığın bir sorgu soruyu cevaplıyorsa onu şimdi submit et" hatırlatması da eklenir. Budget biterse agent durur → 8.

**Guardrail'ler.** Küçük modeller bazı tipik hataları sık yapar; bunlar sistemi bozmasın diye harness her adımda iki basit kural uygular (DualSQL).
1. **Tekrar yok:** Aynı çağrı (aynı tool, aynı argümanlar; SQL'de boşluklar ve sondaki `;` önemsenmez) ikinci kez gelirse çalıştırılmaz; "bunu zaten denedin" notu ve önceki sonuç döner, budget yine düşer. Aynı çağrı 3. kez tekrarlanırsa agent takılmış sayılır ve durur → 8. `submit` tekrar sayılmaz; onu final check sınırlar (adım 7).
2. **Uzun sonuç kırpılır:** Agent en fazla 20 satır görür, yanında toplam satır sayısı yazar. Altına "hepsini görmen gerekmez; soruyu cevaplıyorsa olduğu gibi submit et, cevap bütün satırları tutar" notu eklenir: yoksa model satırları sayfa sayfa (`LIMIT … OFFSET`) görmeye çalışıp budget'ı bitirebiliyor. Evaluation model bu notu görmez.

### 3. Değer arama: `search_values`

Adım 1 zengin olduğu için çoğu soruda az gerekir. `search_values` bir kelimenin veritabanında hangi sütunda, hangi değer olarak geçtiğini bulur; benzer yazılanlar dahil. Örnek: "Los Angles" → `city = 'Los Angeles'`. 3 harften kısa kelimeler (ör. "UK") büyük/küçük harf farkı gözetmeden tam eşleşmeyle aranır. Birden çok kelimeli bir metin bulunamazsa kelimeler tek tek aranır: "Lewis Hamilton"da ad ve soyad ayrı sütunlardadır. Aynı benzerlikte harfleri birebir tutan değer önce gösterilir ('hamilton' değil 'Hamilton').

Arama her şeyi bulamaz: soruda "iade", veritabanında `'returned'` yazıyorsa eşleşmez. Bu durumda evidence çoğu zaman eşleşmeyi verir; vermezse agent yanlış değerle boş sonuç alır; boş sonucun altındaki not onu değerin yazılışını `search_values` ile kontrol etmeye yönlendirir.
→ 2

### 4. `execute_sql` isteği

Agent denemek istediği SQL'i `execute_sql(sql="SELECT ...")` ile gönderir.
→ 5

### 5. Pre-check

**Neden:** Bozuk bir sorguyu çalıştırmadan, ucuz yoldan yakalamak.

Agent'ın SQL'leri ve final check buradan geçer. Harness sırayla üç soru sorar:
1. **Yazma mı yapıyor?** `SELECT` ya da `WITH` ile başlamıyorsa reddedilir. Örnek: `DELETE FROM orders`.
2. **Bozuk mu?** `EXPLAIN` sorguyu çalıştırmadan yazım hatasını, olmayan tabloyu ve sütunu yakalar. SQLite normalde bulamadığı "çift tırnaklı" bir adı metin sayar (`"Free Meal Count" > 10` hatasız ama yanlış çalışır); pre-check'te bu kapalıdır, SQLite "tek tırnak mı olmalıydı?" diye sorar. Olmayan bir sütunda not, hatayı düzeltmek için gerekeni de söyler: o adda sütun hangi tablolarda var ve sorgudaki tabloların gerçek sütunları. Örnek: `no such column: cc.client_id` → "client_id şu tablolarda var: client, disp. Sorgudaki tablolar ve sütunları: card: card_id, disp_id, type, issued; ...".
3. **Daha önce çalıştı mı (cache)?** Çalıştıysa yeniden çalıştırılmaz, saklanan sonuç kullanılır. Örnek: agent'ın çalıştırdığı SQL'i final check yeniden çalıştırır.

1–2'de takılan sorgunun notu agent'a döner (→ 2).
→ 6

### 6. Gerçek çalıştırma

Sorgu veritabanında salt okunur çalıştırılır: keşif ve deneme sorguları en fazla 50 saniye, cevap olarak submit edilen ana sorgu en fazla 200 saniye. Keşifte zaman aşımına uğrayan sorgu için agent'a, soruyu cevaplıyorsa submit edebileceği söylenir; submit edilince uzun sınırla yeniden çalışır. 1 milyondan çok farklı satır dönen sorgu (ör. JOIN koşulu unutulmuş; tekrar eden satırlar sayılmaz, puanlama satır kümesine bakar) "JOIN koşulu ya da filtre ekle" hatasıyla durdurulur; BIRD dev'in en büyük doğru sonucu ~278 bin satır. Agent'a gerçek sonuç döner: sütunlar, satır sayısı, en fazla 20 satır ya da hata mesajı. Sonuç boşsa ya da tek satırı yalnızca 0 veya NULL ise (ör. yanlış yazılmış bir değerle `COUNT(*)` = 0) altına "sorgu bir metin değerine göre filtreliyorsa yazılışını `search_values` ile kontrol et" notu eklenir; değerin yanlış yazılması bunun en sık sebebi.
→ 2

> Adım 2 → 6 arası agent'ın **trial loop**'udur: ara, dene, sonuca bak, düzelt.

### 7. `submit` → final check

Agent cevap olarak seçtiği SQL'i `submit(sql="SELECT ...")` ile gönderir; arada attığı sorgular cevabı etkilemez. Cevap dönmeden önce iki kapıdan geçer:
- **Salt okuma mı, tablolar ve sütunlar var mı, hatasız çalışıyor mu?** (adım 5–6; agent bu SQL'i daha önce çalıştırdıysa sonuç cache'ten gelir). Hata veren cevap geçmez. Boş sonuç geçer.
- **Evaluation model cevabı doğru buluyor mu?** Çalışan bir SQL yanlış da olabilir. Evaluation model ayrı ve temiz bir context'te kendi system prompt'unu, adım 1'in bağlamını (şema, evidence, soru; memory örnekleri olmadan), SQL'i ve sonucunu (agent'a yönelik `search_values` notu olmadan) görür; iki şeye bakar: önce sütunlar (soru neyi istiyor, sonuçtaki her sütun istenmiş mi; yalnızca cevabı tanımlamak ya da kontrol etmek için eklenmiş bir id, ad ya da sayı cevabı yanlış yapar), sonra satırlar (tablolar, join'ler, koşullar, değerler). Soruyu ve evidence'ı harfiyen okur: onların söylemediği bir şeyi ekleyen sorgu (aynı fikir için başka bir sütun, `COUNT(...)` yerine `COUNT(DISTINCT ...)`, farklı bir payda, fazladan gruplama ya da yuvarlama) daha mantıklı görünse bile yanlıştır; BIRD'ün doğru cevapları soruyu harfiyen okur. Cevabı bir JSON object'idir, önce gerekçe sonra karar: `{"reason": "columns: the question asks only for the id, the result also has name; rows: ...", "correct": false}`. Gerekçe karardan önce yazılır: model kararını vermeden önce düşünmüş olur. Okunamayan cevap onay sayılmaz. Yanlış bulunan cevabın gerekçesi agent'a not olarak döner ("cevap yanlış bulundu: <gerekçe>; düzelt") ve bu final check hakkından düşer. Evaluation model'in API'sine birkaç denemeye rağmen ulaşılamazsa agent'ın cevabı kaybolmasın diye kabul edilir; kontrolün yapılamadığı sonuç kaydına yazılır (`evaluation_error`). Evaluation model `config.py`'de kapatılmışsa (`EVALUATION = False`) ya da API key yoksa (`.env`'de `NVIDIA_API_KEY`) evaluation model'e hiç gidilmez: hatasız çalışan cevap kabul edilir ve bu da `evaluation_error`'a yazılır; böylece proje key'siz de çalışır.

Geçti → **cevap döner ✔** (label `ok`). Geçmedi → nedeni not olarak döner → 2. İkinci kez geçmezse agent durur → 8.

### 8. Durma ve fallback answer

Agent şu durumlarda cevap kabul edilmeden durur: final check 2 kez geçmedi, aynı çağrı 3 kez tekrarlandı, budget bitti ya da agent model cevap vermedi (ör. yerel sunucunun belleği doldu). Neden sonuç kaydına yazılır (`stop_reason`).

**Fallback answer:** agent'ın submit ettiği ve hatasız çalışan son SQL (`fallback`, düşük güven). Örnek: evaluation model agent'ın cevabına iki kez "hayır" dedi; agent'ın son submit ettiği SQL döner. Agent böyle bir SQL submit etmediyse cevap yok (`no_answer`): SQL yerine nedenini söyleyen bir hata mesajı döner. Keşif sorguları ve çalışmayan SQL'ler hiçbir zaman cevap olmaz.
→ Cevap ✔

**Dönen cevap:** SQL (cevap yoksa hata mesajı) ve label (`ok`, `fallback`, `no_answer`).

### İki örnek

**Örnek 1 ("2025'te en çok iade edilen kategori hangisi?"):**
1 (evidence: iade = `status = 'returned'`) → 2 → 4 (SQL) → 5 → 6 (gerçek sonuç: 1 satır) → 2 → 7 (final check geçti) → ✔

**Örnek 2 (aynı soru, agent yanlış sütun ve değer yazar):**
1 → 2 → 4 → 5 (`no such column: o.state`; not, sorgudaki tabloların gerçek sütunlarını gösterir) → 2 → 4 (düzeltilmiş SQL) → 5 → 6 (boş sonuç) → 2 → 3 (`search_values`: "returnd" → `status = 'returned'`) → 2 → 4 → 5 → 6 (1 satır) → 2 → 7 → ✔

### Soru bittikten sonra

**Experience log:** Her soru bitince bir satır yazılır: agent'ın gördüğü konuşmanın tamamı, cevap ve label. `experiments.evaluate`'te bu satır koşunun sonuç dosyasındadır; cevabın doğru olup olmadığı ve koşunun ayarları (modeller dahil) da oradadır. `run.py` kendi log'unu `experience/experience/`'a yazar; orada doğru SQL olmadığı için doğruluk boş kalır (`split = use`), eğitim sinyali label'dır. Cevabı olan her soru memory'ye de yazılır; sonraki sorular onu örnek olarak görebilir (adım 1).

**Agent eğitimi:** Agent model, kullanılacağı harness'ın içinde ve yalnızca train sorularıyla eğitildi: önce SFT (Nemotron'un agent olarak doğru çözdüğü train konuşmaları, `training/2_rejection_sampling.py`), sonra RLVR (iki tur Dr. GRPO; modelin kendi rollout'ları, reward cevabın gold'la aynı sonucu vermesi; `training/rlvr.ipynb`). Distillation henüz açık. Eğitime yalnızca train split'inin kayıtları girer.

## Tasarım kararları

| Karar | Neden | Dayanak |
|---|---|---|
| Son cevap her zaman gerçekten çalıştırılır | Çalıştırılmamış bir SQL'in doğru olduğu bilinemez | — |
| Hata notu düzeltmek için gerekeni söyler | Küçük modeller hatayı ancak neyin yanlış olduğu açıkça yazılırsa düzeltebilir (ör. sorgudaki tabloların gerçek sütunları) | DualSQL |
| Temperature 0; takılınca örnekleme | En olası cevap tek SQL'de daha doğru; ama aynı girdiye hep aynı cevap verildiği için reddedilen ya da tekrarlanan çağrıdan sonra örneklenir | — |
| Sonuçlar BIRD'ün resmi kuralıyla karşılaştırılır (result key) | "Aynı sonuç" tek bir yerde tanımlıdır | BIRD |
| Adım 1 olabildiğince çok bilgi verir (sütun açıklamaları, column profile'ları) | Her search bir tool call harcar. Bilgi baştan gelirse budget denemeye kalır | DualSQL, HarnessSQL |
| Her cevabı evaluation model, gerekçesiyle değerlendirir | Çalışan bir SQL yanlış da olabilir; küçük model kendi yanlışını fark etmez. Tek bir kontrol her şeye bakar (sorunun istemediği sütunlar dahil); JSON cevap okunması kolay bir karar ve gerekçe verir, gerekçe agent'ın cevabını düzeltmesine yarar | — |
| Küçük yerel agent, büyük API modeli değerlendirir | Eğitilecek olan küçük yerel modeldir; küçük model kendi yanlışını fark etmediği için cevabı daha güçlü bir model değerlendirir | — |
| Fallback yalnızca submit edilmiş bir SQL'dir | Agent veriyi keşfedebildiği için en son çalışan sorgu bir keşif sorgusu olabilir; submit edilen SQL ise agent'ın "cevabım bu" dediği sorgudur. Kabul edilmediği için `fallback` etiketiyle düşük güvenli döner | — |
| Benzer çözülmüş sorular bağlama eklenir (memory) | Çözülmüş bir sorunun SQL'i benzer bir sorunun kalıbını gösterir (oran, en büyük, join); harness benzer bir soru geldiğinde önceki çözümlerden yararlanır. Değerlendirmede gold yerine evaluation model'in onayı kullanılır ve başka koşuların cevapları görünmez, böylece ölçüm kopya içermez | DAIL-SQL, ReasoningBank |
| Agent harness içinde eğitilir | Harness dışında eğitilen model, harness'ta kullanıldığında 30.4'ten 9.6'ya düşüyor | HarnessSQL |

## Uygulama sırası

Akışın 8 adımı BIRD üzerinde tamam. Sıradaki aşamalar [KOD_YAPISI.md](KOD_YAPISI.md) "Yazım sırası" bölümünde: agent eğitimi (SFT ve RLVR yapıldı; distillation açık), sonra makale rakamları için yerel modeller.

## Değerlendirme

- **BIRD dev:** gold temizliğinden sonra 1.533 soru, evidence ile. Doğruluk BIRD'ün resmi kuralıyla ölçülür: cevabın result key'i gold SQL'inkiyle aynıysa doğru.
- **Base:** aynı sorularda tool'suz tek SQL (`experiments/baseline.py`); agentic sistem bununla karşılaştırılır.
- **Evaluation model'in kararları da ölçülür:** onayladığı ya da reddettiği SQL de puanlanır; özet, kaç onayın doğru, kaç reddin aslında doğru cevaba olduğunu yazar.
- **Bir test için** 10 soru yeter (`--limit 10`). Kıyaslamalar en az 3 tekrar koşuyla yapılır (her koşu ayrı bir `--name`). Gold SQL soru başına bir kez, ana sorgu süre sınırıyla (200 saniye) çalıştırılır.
- **Base'in iki hâli:** tool'suz tek SQL'i agent model de (`--model agent`) evaluation model de (`--model evaluation`) yazabilir.
- **Ablation:** bir parçanın katkısı ölçülmek istendiğinde o parçayı kapatan bir flag eklenir. `--no-memory`: bağlama benzer çözülmüş sorular eklenmez, memory'ye de yazılmaz.

Bütün eşikler başlangıç değeridir; ölçülerek ayarlanır.

## Kaynakça

Yalnızca bu tasarımı doğrudan şekillendiren çalışmalar. Tam tarama [ARASTIRMA.md](ARASTIRMA.md) dosyasında.

**Pre-check**
- CYGNET ([2606.04645](https://arxiv.org/abs/2606.04645)): önce ucuz yapısal kontroller (adım 5).
- CacheRL ([2606.14179](https://arxiv.org/abs/2606.14179)): gerçek çalıştırma cache'i (adım 5).

**Harness**
- HarnessSQL ([2610.12274](https://arxiv.org/abs/2610.12274)): agent'ın kullanılacağı harness'ın içinde eğitilmesi; tool seti; büyük model seçimi (Qwen3.6-27B).
- DualSQL ([2609.18135](https://arxiv.org/abs/2609.18135)): guardrail'ler (aynı çağrının tekrarı, format hatası).

**Eğitim (ileride)**
- OLIVE ([2609.36246](https://arxiv.org/abs/2609.36246)) ve OVCSD ([2607.27937](https://arxiv.org/abs/2607.27937)): on-policy distillation.

**Değerlendirme**
- BIRD ([2305.03111](https://arxiv.org/abs/2305.03111)): ana benchmark, evidence ve resmi sonuç karşılaştırma kuralı.
