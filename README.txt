TURAN AI ONE V23 - WINDOWS INTELLIGENCE
========================================

Amaç
----
Turan artık tek tek komut ezberleyen bir masaüstü makrosu değildir. Her görevin
başında gerçek Windows oturumunu gözlemler, görevin çalışma sözleşmesini çıkarır,
gerçek uygulama/pencere adaylarını belirler ve yalnız uygun yetenekleri kullanır.

Genel görev akışı
-----------------
KOMUT -> WINDOWS INTELLIGENCE -> HEDEF KİLİDİ -> PLAN -> EYLEM -> GÖZLEM ->
DOĞRULAMA -> REVIEWER -> SONUÇ

Windows Intelligence her görevde şunları kullanır:
- Windows sürümü / oturum bilgisi
- açık ve görünür gerçek pencereler
- Start Menu / masaüstü / bilinen yollar üzerinden erişilebilir uygulama kataloğu
- çalışan process özeti
- Desktop / Documents / Downloads / workspace kökleri
- UI Automation, görünür mouse/keyboard, vision ve browser yetenek durumu

Temel kurallar
--------------
- Kullanıcı web/internet istemediyse web araştırmasına sapılmaz.
- Salt-okuma / "tıklama" yasaklı görevlerde mouse ve keyboard kullanılmaz.
- Adı geçen uygulama gerçek katalogdan/pencerelerden çözülür ve hedef kilidi konur.
- Modelin uydurduğu veya boş action uygulanmaz.
- Mutasyon yapan görev tamamlandı sayılmadan önce sonuç doğrulanır.
- CODE modeli Windows UI operator rolünü ele geçiremez.
- Reviewer kanıtı onaylamadan COMPLETED verilmez.
- Format, güvenlik devre dışı bırakma, UAC/admin yükseltme gibi yüksek riskli
  görevler otomatik uygulanmaz.

Multi-Brain
-----------
UI BRAIN       : hızlı Windows/UI kararları
SMART BRAIN    : planlama ve karmaşık akıl yürütme
CODE BRAIN     : kod üretimi ve debug
VISION BRAIN   : ekran/görsel analizi
REVIEWER BRAIN : bağımsız sonuç doğrulama

Panel
-----
V23 paneli robotik AI Komuta Merkezi tasarımını kullanır. Ana ekranda ham JSON
gösterilmez. Windows Intelligence, OS/capability durumu, beyin rolleri, canlı
görev timeline, FINAL RESULT, router health ve sistem telemetrisi ayrı kartlarda
gösterilir. Teknik ham loglar yalnız Sistem & Loglar bölümünde tutulur.

Kurulum
-------
1. ZIP'i yeni bir klasöre çıkarın.
2. TURAN.bat çalıştırın.
3. [7] Temiz Kurulum seçin.
4. Kurulum kendi temiz C:\TuranAI_ONE_FINAL... hedefini oluşturur.
5. [2] Core / Regression Test ile doğrulayın.
6. [3] Full Hardware Test ile gerçek kamera/mikrofon özelliklerini kontrol edin.

Not
---
Dağıtım içindeki otomatik testler gerçek fiziksel Windows ekran/fare/klavye
ortamının tamamını simüle edemez. Fiziksel UI kabul testi son kapıdır.
