# VY SPEECH AI

Almanca çağrı kayıtları için AI destekli transkripsiyon, satış/QC değerlendirmesi, yönetim ve raporlama platformu.

## Fly.io dağıtımı

Bu depodaki `fly.toml` ve `Dockerfile`, Fly.io üzerinde çalışan tek bir FastAPI makinesi içindir. Uygulama `0.0.0.0:8080` adresinde dinler; Fly'ın health check'i `/api/health` yolunu denetler. `auto_stop_machines = "off"` ayarı makinenin boşta kalınca durmasını engeller.

Veritabanı ve yüklenen sesler `/data` içinde tutulur. Fly makinesinin kök dosya sistemi kalıcı olmadığından ilk dağıtımdan önce `fly.toml` içindeki `vycallcenter_data` adlı volume'u `fra` bölgesinde oluşturun. Volume depolaması ücretlidir; Fly hesabındaki kullanım/fiyat bilgisini kontrol edin. SQLite bu volume ile tek makinede kullanılmalıdır; aynı SQLite dosyasını birden fazla makineye bağlamayın. Bu kurulum tek makine/tek volume olduğundan otomatik yedek veya yüksek erişilebilirlik sağlamaz; düzenli uygulama yedeği alın.

Fly Dashboard'da uygulamanın **Secrets** bölümüne en az `VY_ADMIN_USERNAME`, `VY_ADMIN_PASSWORD` ve `VY_SESSION_SECRET` değerlerini ekleyin. `VY_SESSION_SECRET` için uzun ve rastgele bir değer, yönetici için güçlü ve benzersiz parola kullanın. AI sağlayıcı anahtarlarını da yalnızca Secrets bölümüne ekleyin; `.env`, SQLite dosyaları, sesler ve loglar GitHub'a yüklenmemelidir.

İlk kez volume oluşturma (yalnızca bir kez; volume depolaması ücretlidir):

```sh
fly volumes create vycallcenter_data --region fra --size 1 --app vycallcenter-6vw9sg
```

Proje kök dizininden dağıtım ve kontrol:

```sh
fly deploy --ha=false --app vycallcenter-6vw9sg
fly status --app vycallcenter-6vw9sg
fly logs --app vycallcenter-6vw9sg
```

Uygulama adresi `https://vycallcenter-6vw9sg.fly.dev`; sağlık kontrolü `https://vycallcenter-6vw9sg.fly.dev/api/health` olur. 24/7 çalışma Fly hesabının kaynak/billing durumuna bağlıdır; yapılandırma tek başına ücretsiz veya kesintisiz çalışma garantisi vermez. Kredi kartı ya da ödeme ayarı gerekiyorsa bunu bir ebeveyn/veli ile birlikte kontrol edin.

## Şu an çalışan modüller

- FastAPI API ve SQLite veritabanı (agentlar, görüşmeler, oturumlar, yasaklı ifade listesi, denetim kayıtları)
- Yönetici girişi ve sunucu tarafında doğrulanan, hash'lenmiş oturum belirteçleri
- MP3, WAV, M4A ve WMA yükleme (250 MB sınırı), güvenli isimle yerel depolama
- AssemblyAI arka plan kuyruğu: Almanca konuşma yazıya dökme, konuşmacı ayrımı ve zaman damgaları; her transkript satırı için Türkçe çeviri; bağlamsal satış/kalite/ihlal analizi
- Almanca→Türkçe çeviri `VY_TRANSLATION_PROVIDER=deepl` ile DeepL API üzerinden yapılır (`VY_DEEPL_API_KEY`). Çeviri komşu satırları bağlam olarak kullanır, zaman/konuşmacı bilgisini korur ve tespitli ifadeleri XML etiketleriyle eşleyerek Türkçe karşılıklarını aynı renkte vurgular. `VY_TRANSLATION_PROVIDER=assemblyai` eski LLM Gateway çeviri yolunu kullanır. Eski kayıtlar detay ekranındaki “Türkçeyi yenile” düğmesiyle yeniden çevrilir.
- REST kayıt kabulü (`POST /api/integrations/records`) ve dış satış doğrulaması (`POST /api/integrations/sales`); CSV/Excel raporlarında AI ve harici satış sonucu ayrı alanlardadır
- Yönetici, analist ve kalite kontrol rolleri; yönetici kullanıcıları oluşturur, çalışan hesap parolaları PBKDF2 ile hash'lenir
- AI tarafından Onaylandı/Onaylanmadı/Belirsiz QC kararı; eksik kanıt veya hatalı AI cevabında belirsiz/hata durumu. Kalite kriteri yüzdeleri yönetilebilir ve toplam puan sunucuda hesaplanır
- WMA dosyası için FFmpeg üzerinden MP3 dönüşümü (FFmpeg kurulmuşsa)
- Dashboard metrikleri veritabanındaki gerçek kayıtlardan hesaplanır; boş veride sıfır/boş durum gösterilir
- Agent ekleme/devre dışı bırakma, kayıt listeleme/dinleme, yeniden kuyruğa alma, görüşme detayı, ifade listesi, CSV dışa aktarımı
- Her ses erişimi ve yönetim değişikliği için audit kaydı
- LOTTO Storno kontrolü için Anwalt, Polizei, Betreuer/Pflege, P-Konto/Pfändungskonto, Datenschutzbehörde ve yanıltıcı ücretsiz/başka kurum öder ifadeleri varsayılan listeye eklenir; yalnızca bağlam içinde değerlendirilir.
- Müşterinin “ja/korrekt/richtig/einverstanden/genehmigt/akzeptiert” cevabı ancak açık son QC/sözleşme onay sorusuna verilmişse onay kanıtı olabilir. AI QC sonucunu doğrudan Onaylandı/Onaylanmadı/Belirsiz olarak kaydeder; insan onayı adımı yoktur.
- Yönetici, Sistem Ayarları bölümüne birebir QC Leitfaden metnini ekleyebilir. Harici müşteri/CRM sistemi bağlanmadığı için banka/Konto/BLZ/IBAN ve sözleşme sahibinin sistemle eşleşmesi mevcut sürümde doğrulanmaz; QC kararı bu eksiklerde Belirsiz kalır. Admin, görüşme detayından veya satış REST bağlantısından kesin dış satış sonucu kaydedebilir; AI ile eşleşme/çelişki ayrıca raporlanır.

AI anahtarı olmadan yüklenen sesler `queued` kalır ve uygulama analiz sonucu uydurmaz. Anahtar eklendiğinde yeni ve bekleyen sesler arka plan işçisi tarafından işlenir; tamamlanan kayıtların satış/QC kararı ve kalite puanı doğrudan AI tarafından sonuçlandırılır. Gerekli kanıt veya CRM/Leitfaden bilgisi eksikse sonuç Belirsiz olur. WMA dönüştürme için FFmpeg'in kurulu olması gerekebilir; AssemblyAI'nin kabul etmediği bir dosya API hata durumuyla gösterilir.

REST alım anahtarı `VY_INGEST_API_KEY` ile belirlenir. Harici sistem `POST /api/integrations/records` multipart formuna `file`, `call_id`, isteğe bağlı `agent_id` ve `consent_confirmed=true` alanlarını ekleyip `X-VY-Ingest-Key` başlığı gönderebilir. SFTP polling, PostgreSQL/Celery/Redis dağıtımı ve telefon sistemine özel eşleme etkin değildir; sunucu/protokol kimlik bilgileri olmadan bağlıymış gibi gösterilmez. Yöneticiler Sistem Ayarları sayfasından SQLite veritabanı ve sesleri ZIP yedeği olarak indirebilir.

## Yerel başlatma (PowerShell)

Kurulum tamamlandıktan sonra Windows'ta `Baslat.bat` dosyasına çift tıklayın. Siyah pencerede `Uvicorn running` yazısını görünce tarayıcıda `http://127.0.0.1:8000` adresini açın. Durdurmak için siyah pencerede `Ctrl+C` tuşlarına basın. Gerekli Python paketleri eksikse başlatıcı yüklemeyi dener.

### Tek başlatıcı, ortak veriler ve uzaktan erişim

Yalnızca `Baslat.bat` kullanın. Dosya sunucuyu gizli arka plan penceresinde başlatır; başlatıcı penceresini kapatsanız da sunucu bilgisayar kapanana kadar çalışır. Aynı dosyayı `durdur` parametresiyle çalıştırmak sunucuyu kapatır: `Baslat.bat durdur`. Diğer bilgisayarlar uygulamayı ayrıca başlatmaz; tarayıcıdan bu sunucuya bağlanır.

Aynı Wi-Fi'daki cihazlar ekranda gösterilen yerel IPv4 adresini `:8000` ile açar. Başka şehirden bağlanmak için İzmir'deki ana bilgisayara ve Kayseri'deki cihaza [Tailscale](https://tailscale.com/download) kurup aynı Tailscale ağına katın. `Baslat.bat` ana bilgisayarın Tailscale IP'sini gösterir; uzaktaki tarayıcıda `http://TAILSCALE-IP:8000` açılır. `0.0.0.0` tarayıcı adresi değildir.

SQLite veritabanı ve sesler yalnızca ana bilgisayarın `data/` klasöründe kalır. Bilgisayar açık, internete bağlı olmalı ve uykuya geçmemelidir. Modemden port yönlendirmesi yapmayın veya 8000 portunu doğrudan internete açmayın. Her kullanıcıya ayrı uygulama hesabı verin.

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

`.env` içinde `VY_ADMIN_PASSWORD` için güçlü bir parola ve `VY_SESSION_SECRET` için en az 32 karakterli rastgele değer belirleyin. Ardından:

```powershell
uvicorn app.main:app --reload --env-file .env
```

AI analizini etkinleştirmek için [AssemblyAI hesabı](https://www.assemblyai.com/app) oluşturup API anahtarı alın ve `.env` içine `VY_ASSEMBLYAI_API_KEY=anahtarınız` satırını ekleyin. Servisi yeniden başlatın. Almanca transkripsiyon/diarization için AssemblyAI-STT-3.7, konuşma değerlendirmesi için aynı hesabın LLM Gateway'i kullanılır. Anahtar tarayıcıya gönderilmez. QC sonucu doğrudan AI tarafından Onaylandı/Onaylanmadı/Belirsiz şeklinde belirlenir.

Panel: <http://127.0.0.1:8000> · API belgesi: <http://127.0.0.1:8000/docs>

`VY_DATA_DIR` ile veri klasörü, `VY_TIMEZONE` ile dashboard zaman dilimi değiştirilebilir. Varsayılan SQLite ve ses dosyaları `data/` altındadır. Bu yerel sürüm tek süreçli SQLite/işçi kullanır. Gerçek çok kullanıcılı kurulum öncesi PostgreSQL, özel nesne depolama, birden fazla worker kuyruğu ve HTTPS sunucu dağıtımı eklenmelidir.

## Mimari ve sonraki aşamalar

- `web/`: responsive yönetim paneli; backend API'sine bağlıdır.
- `app/main.py`: mevcut API ve veri erişim katmanı. Sağlayıcı/işçi eklendiğinde API ve UI'dan ayrı modüllere çıkarılmalıdır.
- `data/`: SQLite veritabanı ve yüklenmiş sesler; Git dışında tutulur.
- Sonraki modül sırası: PostgreSQL + migrasyonlar, background queue, provider interface (STT/diarization/LLM), FFmpeg, bağlamsal ihlal/satış/kalite analizi, rol ve saklama yönetimi, entegrasyonlar.

## Kontroller

`py -m unittest tests.test_ai -v` ve `py -m unittest tests.test_smoke -v` ile çevrimdışı AI biçim doğrulaması ve yerel HTTP smoke testi çalıştırılır. Smoke testi geçici veritabanı kullanır, gerçek AI hesabına bağlanmaz.
