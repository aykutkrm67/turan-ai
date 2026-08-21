<div align="center">

# 🐺 TURAN AI

### Windows Intelligence • Multi-Brain Agent • Verified Computer Operator

**Yerel çalışan, Windows oturumunu gözlemleyen, görevi planlayan, görünür şekilde uygulayan ve sonucu bağımsız reviewer ile doğrulayan yapay zekâ ajanı.**

[![Version](https://img.shields.io/badge/version-2.3.0-0ea5e9?style=for-the-badge)](#)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-2563eb?style=for-the-badge&logo=windows11&logoColor=white)](#)
[![Python](https://img.shields.io/badge/python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](#)
[![Ollama](https://img.shields.io/badge/LLM-Ollama-black?style=for-the-badge)](#)
[![CI](https://github.com/aykutkrm67/turan-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/aykutkrm67/turan-ai/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/aykutkrm67/turan-ai?style=for-the-badge&label=release)](https://github.com/aykutkrm67/turan-ai/releases)

</div>

> [!IMPORTANT]
> Turan AI V23 deneysel bir **yerel bilgisayar ajanıdır**. Masaüstü kontrolü, yazılım kurulumu, kamera, mikrofon ve sistem araçları ayrı özellik bayrakları ve güvenlik politikalarıyla yönetilir. Kritik yönetici işlemleri kullanıcı kontrolünde kalır.

<p align="center">
  <img src="docs/assets/control-room.png" alt="Turan AI Komuta Merkezi" width="900">
</p>

## Nedir?

Turan AI, sabit makrolar yerine her görev başında gerçek Windows durumunu okuyarak çalışan bir ajan mimarisidir. Açık pencereler, erişilebilir uygulamalar, süreçler, kullanıcı klasörleri ve kullanılabilir UI yetenekleri görev bağlamına alınır. Ardından hedef kilitlenir, plan oluşturulur, eylem uygulanır, kanıt toplanır ve bağımsız reviewer sonucu onaylamadan görev tamamlandı sayılmaz.

```text
KOMUT
  ↓
WINDOWS INTELLIGENCE
  ↓
HEDEF KİLİDİ
  ↓
PLAN → EYLEM → GÖZLEM → DOĞRULAMA
                         ↓
                    REVIEWER
                         ↓
                       SONUÇ
```

## Öne çıkan özellikler

| Katman | Yeteneği |
|---|---|
| 🪟 **Windows Intelligence** | Gerçek oturum, pencere, süreç ve uygulama kataloğundan görev bağlamı oluşturur. |
| 🎯 **Target Lock** | Modelin uydurduğu hedefler yerine gerçek uygulama/pencere adaylarını kilitler. |
| 🖱️ **Visible Operator** | UI Automation, mouse, klavye ve gerektiğinde vision ile görünür masaüstü işlemleri yapar. |
| 🧠 **Multi-Brain Router** | UI, akıl yürütme, kod, vision ve reviewer görevlerini ayrı model rollerine yönlendirir. |
| ⚖️ **Evidence Reviewer** | Mutasyon yapan görevlerde kanıt olmadan `COMPLETED` durumuna izin vermez. |
| 🧩 **Mission Engine** | Çok adımlı hedefleri milestone'lara böler, ilerlemeyi saklar ve gerektiğinde recovery uygular. |
| 💾 **Memory** | Görev, karar, sonuç ve öğrenimleri yerel hafıza katmanında tutar. |
| 🧪 **Self-Improvement Lab** | Aday kodu canlıya almadan önce syntax, güvenlik ve regresyon testlerinden geçirir; hata halinde rollback uygular. |
| 🌐 **Browser / Research** | Açıkça internet istendiğinde web araştırması ve kontrollü tarayıcı katmanını kullanır. |
| 👁️ **Vision** | Screenshot ve isteğe bağlı kamera analizi için ayrı vision rolü sunar. |
| 🎙️ **Voice** | İsteğe bağlı Türkçe Vosk konuşma algılama ve TTS katmanı içerir. |
| 🧾 **Audit Log** | Araç ve görev hareketlerini denetlenebilir yerel loglarda tutar. |

### Daha geniş yetenek seti

| Alan | V23 yetenekleri |
|---|---|
| 💻 **Yazılım geliştirme** | VS Code'yu görünür açma, klasör/dosya oluşturma, kod/metin yazma, kaydetme ve dosyayı diskten doğrulama; ayrı Code Brain ve repair/builder katmanları. |
| 🩺 **System Doctor** | CPU/RAM/disk/ağ ölçümü, DNS ve internet testi, yüksek bellek kullanan süreçleri raporlama; düşük riskli DNS/Explorer düzeltmeleri ve ilgili Windows Ayarları sayfasını açma. |
| 📦 **Software Agent** | WinGet paketlerini araştırma, belirsiz eşleşmeleri reddetme, kurulum öncesi onay akışı ve kurulum sonrası exact package ID ile doğrulama. |
| 🔎 **Research** | Web search, çok kaynaklı araştırma, deep research ve kaynak URL'lerini koruyan research-agent özetleri. |
| 🧰 **Repair Lab** | Web repair, screenshot-aware visual repair, değişiklik öncesi yedek, doğrulama ve başarısızlıkta rollback/recovery. |
| 🧠 **Gelişmiş hafıza** | Görev hafızası yanında failure memory, visual memory ve research-source memory katmanları. |
| 📷 **Environment** | Ekran görüntüsü analizi, isteğe bağlı kamera gözlemi ve bağımsız hardware diagnostics. |
| 🎙️ **Voice** | İsteğe bağlı Vosk tabanlı çevrimdışı konuşma algılama ve `pyttsx3` TTS. Büyük voice modelleri Git dışında tutulur. |
| 🖥️ **VirtualBox** | Opt-in VM listeleme, GUI başlatma, ACPI power, snapshot alma ve snapshot restore. Arbitrary VBoxManage passthrough yoktur. |
| 🎮 **Game Agent** | Opt-in, process allowlist'li normal görünür mouse/keyboard input. Injection, memory read veya anti-cheat bypass içermez; online otomasyon varsayılan kapalıdır. |
| 💾 **Backup / Versioning** | Kaynak/durum yedekleri, transactional repair backups ve failure/version state. |
| 🧪 **Diagnostics / CI** | Compile checks, regresyon testleri, Windows GitHub Actions CI ve hedef makinede ayrıca çalıştırılabilen donanım kabul kontrolleri. |

➡️ Tam yetenek kataloğu: **[`FEATURES.md`](FEATURES.md)**

## Örnek görev türleri

V23 mimarisi aşağıdaki gibi doğal dil hedeflerini kontrollü görev akışlarına çevirmek üzere tasarlanmıştır:

```text
"Visual Studio Code'u aç, proje klasörü oluştur, app.py dosyasını yaz ve kaydedildiğini doğrula."
"Bilgisayar neden yavaş kontrol et, RAM/disk durumunu ölç ve öneri ver."
"Bu yazılımı kurmaya hazırla; doğru WinGet paketini bul, benden onay almadan kurma."
"Konuyu web'de araştır, birden fazla kaynağı incele ve kaynaklı özet çıkar."
"VirtualBox'taki test VM'inin snapshot'ını al."
```

Her yetenek aynı izin seviyesinde değildir. Masaüstü, kurulum, kamera, mikrofon, VM ve oyun modülleri özellik bayrakları/allowlist/onay mekanizmalarıyla sınırlandırılır.

## Multi-Brain mimarisi

| Rol | Varsayılan model | Sorumluluk |
|---|---|---|
| ⚡ UI BRAIN | `qwen3:4b` | Windows/UI kararları, kısa sınıflandırma |
| 🧠 SMART BRAIN | `qwen3:8b` | Planlama, kök neden analizi, karmaşık akıl yürütme |
| 💻 CODE BRAIN | `qwen2.5-coder:7b` | Kod üretimi, debug, refactor |
| 👁 VISION BRAIN | `gemma3:4b` | Ekran ve görsel analiz |
| ⚖ REVIEWER BRAIN | `qwen3:4b` | Bağımsız kanıt ve tamamlanma denetimi |

Model atamaları `config/settings.json` üzerinden değiştirilebilir. Router, kurulu Ollama modellerini rol uyumluluğuna göre değerlendirebilir.

## Güvenlik modeli

V23'te güvenlik ayrı bir katmandır. Varsayılan politika şunları hedefler:

- Workspace dışı dosya erişimini sınırlandırma
- Private/localhost hedeflerini internet ajanından ayırma
- UAC bypass ve güvenlik yazılımı kapatma akışlarını engelleme
- Format/reset gibi yüksek riskli görevleri otomatik yürütmeme
- Yazılım kurulumunda kullanıcı onayı
- Self-improvement sırasında güvenlik-kritik kaynakları koruma
- Kod adaylarını test etmeden canlıya almama
- Uzaktan erişimi varsayılan olarak kapalı tutma
- İşlem kanıtlarını audit log'a yazma

Daha ayrıntılı açıklama: [`docs/SECURITY_MODEL.md`](docs/SECURITY_MODEL.md)

## Gereksinimler

- Windows 10 veya Windows 11
- Python 3.11+
- [Ollama](https://ollama.com/)
- Önerilen: 16 GB+ RAM
- Vision / büyük modeller için uygun GPU veya yeterli sistem belleği

### Varsayılan modeller

```powershell
ollama pull qwen3:4b
ollama pull qwen3:8b
ollama pull qwen2.5-coder:7b
ollama pull gemma3:4b
```

## Kurulum

### Kolay kurulum

1. Repoyu indirin veya klonlayın.
2. `TURAN.bat` dosyasını çalıştırın.
3. Menüden **Temiz Kurulum** seçeneğini kullanın.
4. Kurulumdan sonra **Core / Regression Test** çalıştırın.
5. Kamera/mikrofon kullanacaksanız ayrıca **Full Hardware Test** çalıştırın.

### Geliştirici kurulumu

```powershell
git clone https://github.com/aykutkrm67/turan-ai.git
cd turan-ai
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements-core.txt
pip install -r requirements-optional.txt
python run.py
```

Panel varsayılan olarak yalnızca localhost üzerinde çalışır:

```text
http://127.0.0.1:8765
```

## Testler

```powershell
python -m compileall -q turan tests run.py
python -m pytest -q
```

V23 paket doğrulama kaydında **189/189 regresyon testi** ve core diagnostics başarıyla tamamlanmıştır. Fiziksel Windows UI, kamera, mikrofon, odak davranışı ve gerçek mouse/klavye kabul testleri hedef bilgisayarda ayrıca yapılmalıdır.

## Proje yapısı

```text
turan-ai/
├── turan/                 # Ana ajan ve yetenek modülleri
├── tests/                 # Regresyon / görev / operatör testleri
├── assets/                # Komuta merkezi web arayüzü
├── config/                # Yerel çalışma ayarları
├── deploy/                # Docker / servis örnekleri
├── models/                # Opsiyonel voice model kurulum notları (büyük modeller Git dışında)
├── skills/                # Skill belgeleri
├── docs/                  # Mimari ve güvenlik dokümantasyonu
├── _setup/                # Windows kurulum betikleri
├── TURAN.bat              # Windows başlangıç / kurulum menüsü
└── run.py                 # Control Room giriş noktası
```

## Yol haritası

- [x] Windows Intelligence ve gerçek oturum grounding
- [x] Multi-Brain model routing
- [x] Görünür mouse/keyboard operatörü
- [x] Kanıt tabanlı reviewer
- [x] Test-gated self-improvement
- [x] Yerel audit / memory / mission state
- [ ] Daha geniş gerçek Windows kabul testi matrisi
- [ ] WSL/Linux yardımcı çalışma katmanı
- [ ] Plugin/skill SDK ve daha temiz extension API
- [ ] Kurulum sağlık kontrolü ve otomatik model profili
- [ ] İmzalı sürümler ve tekrarlanabilir release pipeline

## Dokümantasyon

- [`FEATURES.md`](FEATURES.md) — V23 tam yetenek kataloğu
- [`RELEASE_NOTES.md`](RELEASE_NOTES.md) — V23 yayın özeti
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — sistem bileşenleri ve görev akışı
- [`docs/SECURITY_MODEL.md`](docs/SECURITY_MODEL.md) — güvenlik sınırları ve onay modeli
- [`SECURITY.md`](SECURITY.md) — güvenlik açığı bildirim politikası
- [`CONTRIBUTING.md`](CONTRIBUTING.md) — katkı ve test kuralları
- [`CHANGELOG.md`](CHANGELOG.md) — sürüm notları
- [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) — üçüncü taraf bileşen bildirimleri

## Durum

**V23 / 2.3.0 Windows Intelligence** aktif geliştirme sürümüdür. Bu repo bir araştırma ve yerel otomasyon projesidir; fiziksel cihaz davranışı donanım, Windows sürümü, ekran ölçeklendirmesi ve uygulama arayüzlerine göre değişebilir.

## Geliştirici

**Aykut Kırım**  
GitHub: [@aykutkrm67](https://github.com/aykutkrm67)

---

<div align="center">
  <strong>TURAN AI</strong><br>
  Observe • Plan • Act • Verify
</div>
