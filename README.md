# 🎛️ Monitor Studio Pro v3.0

[![Python Version](https://img.shields.io/badge/Python-3.9%2B-blue.svg)](https://www.python.org/)
[![Framework](https://img.shields.io/badge/GUI-PyQt6-green.svg)](https://www.riverbankcomputing.com/software/pyqt/)
[![Protocol](https://img.shields.io/badge/Protocol-DDC%2FCI-orange.svg)](https://en.wikipedia.org/wiki/Display_Data_Channel)
[![License](https://img.shields.io/badge/License-MIT-brightgreen.svg)](LICENSE)

**Monitor Studio Pro**, hem donanımsal **DDC/CI** protokolünü hem de donanım desteksiz ekranlar için tıklamaya engel olmayan **Yazılımsal Dimmer Overlay & Mavi Işık Filtresini** birleştiren ultra-modern masaüstü ekran yöneticisidir.

---

## ✨ Öne Çıkan Özellikler

- ⚡ **Donanımsal DDC/CI Kontrolü:** Ekran arka ışığını (backlight) doğrudan değiştiren yüksek hızlı donanım entegrasyonu.
- 🕶️ **Click-Through Dimmer Overlay:** DDC/CI desteklemeyen laptop ve dönüştürücülü ekranlarda tıklamaları engellemeyen yumuşak ekran karartma.
- 🌙 **Kelvin Renk Sıcaklığı (Mavi Işık Filtresi):** 6500K ile 2700K arasında göz yormayan kehribar renk filtresi.
- 🎨 **Hazır Profil Çipleri:** Gündüz, Oyun, Kodlama, Sinema ve Gece Okuma modları arasında tek tıkla geçiş yapabilme ve özel profil kaydedebilme.
- ⏰ **Otomatik Gece Modu Zamanlayıcısı:** 20:00 - 07:00 saatleri arasında otomatik karartma ve mavi ışık filtresi.
- 📌 **Sistem Tepsisi Entegrasyonu:** Sağ alt tepside (Tray) arka planda çalışabilme ve hızlı menü erişimi.
- ⌨️ **Klavye Kısayolları (Hotkeys):** `Ctrl + Alt + Up` (Parlaklık +) ve `Ctrl + Alt + Down` (Parlaklık -).
- 🚀 **`QThread` & Debounce Mimarisi:** Kasma, donma veya UI kilitlenmesi yaşatmayan akıcı 60 FPS performans.

---

## 🛠️ Kurulum ve Çalıştırma

### 1. Depoyu Klonlayın
```bash
git clone https://github.com/KULLANICI_ADI/REPOSITORY_ADI.git
cd REPOSITORY_ADI
```

### 2. Gerekli Modülleri Yükleyin
```bash
pip install -r requirements.txt
```

### 3. Uygulamayı Başlatın
```bash
python monitör.py
```

---

## ⚙️ Ekran Uyumluluğu

| Ekran Türü | Donanımsal Mod (DDC/CI) | Yazılımsal Mod (Dimmer) |
|---|:---:|:---:|
| **Harici Masaüstü Monitörleri** (DisplayPort / HDMI) | ✅ Desteklenir | ✅ Desteklenir |
| **Dizüstü Bilgisayar (Laptop) Ekranları** | ❌ (Masaüstü DDC kapalı) | ✅ %100 Desteklenir |
| **HDMI/VGA Dönüştürücülü / Docking Station Ekranlar** | ❌ (Sinyal kısıtlı) | ✅ %100 Desteklenir |
| **TV & Projeksiyon Ekranları** | ⚠️ Modele bağlı | ✅ %100 Desteklenir |

---

## 📄 Lisans
Bu proje **MIT** lisansı altında lisanslanmıştır.
