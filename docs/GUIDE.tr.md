<p align="center">
  <img src="../brand/checkpointer-logo.svg" alt="Checkpointer logosu" width="112">
</p>

<h1 align="center">Checkpointer kullanım rehberi</h1>

<p align="center"><strong>Protect your progress. Control your limits.</strong><br>
<em>İlerlemeni koru. Limitlerini kontrol et.</em></p>

Bu rehber Checkpointer v0.1.0-alpha.1'in Windows'a kurulumunu, Claude Code, Codex ve Blender bağlantılarını ve günlük kullanımını anlatır. İngilizce özet için [README](../README.md) dosyasına bak.

![Genel Bakış](images/overview-tr.png)

> **Alfa sürümü.** Checkpointer erken bir alfa sürümüdür. Yalnızca senin bilgisayarında çalışır ve yalnızca dosya okur ve kopyalar. Hiçbir yapay zekâ modelini çağırmaz, çalışan bir aracı durdurmaz ve proje dosyalarının üzerine yazmaz.

## İçindekiler

1. Checkpointer ne yapar?
2. Kurulum
3. İlk açılış ve kurulum sihirbazı
4. Claude Code bağlantısı
5. Codex
6. Kayıt noktaları
7. Render Koruması
8. Ayarlar
9. Kaldırma
10. Doğrulananlar ve sınırlamalar
11. Sorun giderme

## 1. Checkpointer ne yapar?

- **YZ Koruması:** Claude Code ve Codex için 5 saatlik ve haftalık kullanımını halka göstergelerle gösterir.
  - %80'de uyarır, %90'da durmayı önerir. İki eşik de ayarlanabilir.
  - Eski ölçümleri "güncel değil" diye işaretler.
- **Render Koruması:** Blender animasyon render'ını kare kare izler: ilerleme, ortalama kare süresi, kalan süre ve yazılan kareler.
- **Kayıt Noktaları:** Kaydedilmiş bir proje dosyasının doğrulanmış kopyalarını alır.
  - İki tür kopya vardır: kalıcı dönüm noktaları ve belli sayıyı aşınca eskileri silinen dönemsel kopyalar.
  - Her kopya, kopyalamadan önce ve sonra SHA-256 ile doğrulanır. Asıl dosyaya dokunulmaz.
- **Yerel çalışma:** Hesap, ağ bağlantısı, telemetri ya da ücretli hizmet yoktur.

## 2. Kurulum

Windows sürümü kendi Python çalışma ortamını içerir. Python, FFmpeg veya geliştirme araçları kurman gerekmez.

1. GitHub'daki **Releases** sayfasından şu dosyalardan birini indir:
   - `Checkpointer-v0.1.0-alpha.1-win64-Setup.exe`: Yalnızca senin Windows kullanıcın için kurar. Yönetici izni istemez, Başlat menüsüne kısayol ekler. **Önerilen budur.**
   - `Checkpointer-v0.1.0-alpha.1-win64.exe`: Kurmadan çalıştırır. İlk açılışta çalışma ortamını `%LOCALAPPDATA%\Programs\Checkpointer` klasörüne açar.
   - `Checkpointer-v0.1.0-alpha.1-win64-portable.zip`: ZIP dosyasını tamamen çıkar, sonra `Checkpointer\Checkpointer.exe` dosyasını başlat.
2. İstersen indirdiğin dosyayı `SHA256SUMS.txt` ile karşılaştır:
   ```powershell
   Get-FileHash -Algorithm SHA256 .\Checkpointer-v0.1.0-alpha.1-win64-Setup.exe
   ```
3. Dosyayı çalıştır. Dosyalar henüz **kod imzalı değil**. Bu yüzden Windows SmartScreen ilk açılışta "Windows bilgisayarınızı korudu" uyarısı gösterir. Devam etmek için **Ek bilgi › Yine de çalıştır** yolunu izle.

## 3. İlk açılış ve kurulum sihirbazı

İlk açılışta kısa bir sihirbaz Claude Code, Codex ve Blender'ı arar. Yalnızca bilinen klasörlere bakar ve sen onaylamadan hiçbir şeyi değiştirmez. Sonunda neyi bulduğunu ve ne önerdiğini özetler.

Sihirbazı sonra yeniden çalıştırmak için **Ayarlar › Entegrasyonlar › Kurulumu yeniden çalıştır** yolunu izle.

Her uygulamanın durumu şunlardan biri olur:
- **Hazır:** Uygulama bulundu, ek bir şey gerekmiyor.
- **Kurulum önerilir:** Uygulama bulundu, tek bir onayla bağlanabilir.
- **Bulunamadı:** Uygulama bu bilgisayarda bulunamadı.

## 4. Claude Code bağlantısı

Claude Code bağlantısı tek bir onayla kurulur. **Önerilen kurulum** üç parçadan oluşur:

| Parça | Ne yapar | Nereye yazılır |
|---|---|---|
| **Checkpointer modu** | Claude Code'un ölçtüğü 5 saatlik ve haftalık kullanımı yerel bir dosyaya kopyalar. Claude masaüstü uygulamasında da çalışır. | `%USERPROFILE%\.claude\skills\checkpointer-usage` |
| **Durum satırı** | Kullanımı terminaldeki Claude Code'da gösterir. | `%USERPROFILE%\.claude\settings.json` içindeki `statusLine` |
| **Limit uyarısı** | Yalnızca, claude.ai kullanım limiti bir yanıtı durdurduğunda bunun zamanını kaydeder. | Aynı dosyadaki `StopFailure` hook'u |

Bağlantı kurulurken şunlar geçerlidir:
- `settings.json` her değişiklikten önce yedeklenir. Yedekler `%LOCALAPPDATA%\Checkpointer\backups` klasöründedir.
- Var olan bir durum satırı, hook ya da skill klasörü asla değiştirilmez.
- Claude giriş bilgilerin (OAuth token, oturum anahtarı) okunmaz.
- Model çağrılmaz, ekstra kullanım oluşmaz.
- Bağlantıların her biri **Ayarlar › Entegrasyonlar** bölümünden tek tek kaldırılabilir.

![YZ Koruması](images/ai-guard-tr.png)

**Halkaların anlamı:**
- Sağlayıcının kendi renginde halka: kullanım normal.
- **Turuncu:** uyarı veya durma önerisi.
- **Kırmızı "!":** limit doldu.
- **Gri çizgi:** veri yok.
- **Gri son değer ve "Güncel değil · HH:MM":** ölçüm 5 dakikadan eski.

## 5. Codex

Codex için ayrıca bağlantı kurman gerekmez. Checkpointer, Codex'in kendi oturum dosyalarına (`%USERPROFILE%\.codex\sessions`) yazdığı kullanım bilgisini okur. Codex'i bir kez kullan, YZ Koruması kartı dolar.

Codex bir limitin dolduğunu bildirirse kart bunu saatiyle gösterir. Birkaç saat sonra bu bildirim "güncel değil" diye işaretlenir.

## 6. Kayıt noktaları

![Kayıt noktaları](images/checkpoints-tr.png)

1. **Kayıt Noktaları › Proje seç…** ile **kaydedilmiş** bir dosya seç (örneğin `.blend`).
2. Ardından kopyaların gideceği klasörü seç. Seçim hiçbir dosya oluşturmaz, yalnızca var olan kopyaları denetler.
3. **Dönüm noktası ekle:** Kalıcı ve doğrulanmış bir kopya alır.
4. **Dönemseli aç:** Dosya değiştikçe belirli aralıklarla kopya alır. Varsayılan ayar 5 dakikada bir kopya almak ve son 5 kopyayı tutmaktır. Eski dönemsel kopyalar silinir, dönüm noktaları korunur.
5. **Tekrar doğrula:** Tüm kopyaları yeniden denetler.

Kopyalar yalnızca diske kaydedilmiş hâli içerir. Açık programdaki kaydedilmemiş değişiklikler kopyalanmaz, bu yüzden önce Blender'da kaydet.

## 7. Render Koruması

![Render Koruması](images/render-guard-tr.png)

Render Koruması, Checkpointer köprüsüyle (bridge) başlatılan bir render'ın olay günlüğünü okur. Köprü, eklenti kurmadan senin kendi Blender işleminin içinde çalışır. Her render için yeni bir günlük dosyası kullan:

```powershell
$env:CHECKPOINTER_SOURCE = "D:\Projeler\sahne010.blend"           # kaydedilmiş proje
$env:CHECKPOINTER_EVENTS = "D:\Projeler\gunluk\sahne010-1.jsonl"  # bu render için yeni günlük
& "C:\Program Files\Blender Foundation\Blender 4.2\blender.exe" --background --factory-startup `
    --disable-autoexec --python-exit-code 1 `
    --python "C:\Araclar\Checkpointer\app\lib\checkpointer_guard\render\bridge.py" -a
```

Köprü betiği taşınabilir sürümde `app\lib\checkpointer_guard\render\bridge.py` konumundadır. Render başlayınca **Render Koruması › Günlük aç…** ile günlüğü seç. Sayfa, render sürerken günlüğü 5 saniyede bir yeniden okur.

Kare dosyalarını denetleme ve hangi karelerin yeniden render edileceğini planlama gibi ileri adımlar için [teknik referansa](REFERENCE.md#render-guard) bak (İngilizce).

## 8. Ayarlar

- **Dil:** Türkçe veya İngilizce. Değişiklik hemen uygulanır.
- **Hareket:** Dekoratif animasyonları açar veya kapatır. FFmpeg kurulu değilse animasyon yerine durağan görseller gösterilir.
- **Uyarı eşiği** ve **güvenlik payı:** Varsayılan değerler %80 ve %10'dur.
- **Kayıt aralığı** ve **dönemsel kopya sayısı:** Varsayılan değerler 5 dakika ve 5 kopyadır.
- **Uyarıda kayıt noktası:** İsteğe bağlıdır ve varsayılan olarak kapalıdır. Açarsan, bir sonraki durma uyarısında seçili dosyanın bir kopyası alınır. Bu özellik yapay zekâ aracını durdurmaz.

Ayarlar `%LOCALAPPDATA%\Checkpointer\desktop.json` dosyasında tutulur. Proje yolları ve kullanım verileri bu dosyaya kaydedilmez.

## 9. Kaldırma

**Ayarlar › Uygulamalar › Checkpointer › Kaldır** yolunu izle. Önce Checkpointer'ı kapat.

Kaldırıcı şunları siler:
- Program dosyalarını, kısayolu ve kayıt defteri girdisini.
- Checkpointer'ın Claude Code'a eklediği durum satırını, limit uyarısını ve modu. `settings.json` önce yedeklenir.

Şunlar korunur:
- Claude'daki diğer ayarların ve skill'lerin.
- Checkpointer ayarların, kayıt noktaların ve yedeklerin (`%LOCALAPPDATA%\Checkpointer`). Artık gerekmiyorsa bu klasörü kendin silebilirsin.

**Taşınabilir sürüm:** Kaldırıcısı yoktur. Klasörü silmeden önce **Ayarlar › Entegrasyonlar** bölümünden Claude Code bağlantısını kes.

## 10. Doğrulananlar ve sınırlamalar

| Alan | Doğrulandı | Henüz doğrulanmadı |
|---|---|---|
| Windows | Windows 10 22H2 64 bit: kurulum, kaldırma, Python, FFmpeg ve Git bulunmayan temiz profil | Windows 11, 32 bit, ARM64 |
| Claude Code | Mod üzerinden canlı 5 saatlik ve haftalık kullanım (Claude masaüstü uygulamasında da), terminalde durum satırı | Claude masaüstü uygulamasından gerçek bir limit olayı; VS Code içindeki Claude Code |
| Codex | Yerel oturum dosyalarından kullanım ve limit bildirimleri | Ölçümün hangi hesaba ait olduğu; Checkpointer hesap sahipliğini doğrulayamaz |
| Blender | Blender 2.91 ve 4.2 LTS ile arka plan render'ı ve kayıt noktaları | Diğer sürümler, GPU veya çok uzun render'lar, çok büyük sahneler, Blender açıkken alınan kopyalar |
| Platform | Kaynak koddan çalıştırma: Windows'ta Python 3.10 ve 3.13 | macOS ve Linux (kodda karşılıkları var, ama sürüm yayımlanmadı) |

Bilmen gerekenler:
- Kotalar Claude Code ve Codex'in yerel dosyalarından okunur. Bu dosyaların bazılarının biçimi belgelenmemiştir ve ileride değişebilir. Değişirse Checkpointer tahmin yürütmez, veriyi "bilinmiyor" ya da "güncel değil" olarak gösterir.
- Uyarılar yalnızca tavsiyedir. Checkpointer hiçbir yapay zekâ aracını durdurmaz, duraklatmaz veya yeniden başlatmaz.
- Program internete bağlanmaz, güncellemeleri kendin indirirsin.

Güvenlik ayrıntıları [SECURITY.md](../SECURITY.md) dosyasında (İngilizce).

## 11. Sorun giderme

| Durum | Çözüm |
|---|---|
| SmartScreen uyarısı | Dosyalar imzasız. **Ek bilgi › Yine de çalıştır** yolunu izle. Dosyanın bozulmadığından emin olmak için `SHA256SUMS.txt` ile karşılaştır. |
| Claude halkası gri | Claude Code'u bir kez kullan, mod o zaman ölçüm yazar. 5 dakikadan eski ölçümler gri görünür. |
| Codex kartı boş | Codex'te bir mesaj gönder. Checkpointer yalnızca bugünün ve dünün oturumlarını okur. |
| "Başka bir durum satırı kullanılıyor" | Claude Code'da başka bir durum satırı zaten var. Checkpointer onu değiştirmez; mod yine de kullanılabilir. |
| Render sayfası boş | Render'ı köprüyle başlattığından ve **yeni** bir günlük dosyası seçtiğinden emin ol. |
| Bağlantı raporu | `Checkpointer-v0.1.0-alpha.1-win64.exe --diagnose rapor.txt` komutu, dosya yolu içermeyen salt okunur bir rapor yazar. |

Hata bildirmek için GitHub'da bir **Issue** aç. Güvenlik sorunlarını herkese açık bir issue'ya değil, [SECURITY.md](../SECURITY.md) dosyasında anlatıldığı gibi gizli olarak bildir.
