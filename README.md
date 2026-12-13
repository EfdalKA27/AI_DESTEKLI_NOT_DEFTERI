# NotZeka — Yapay Zeka Destekli Not Alma Uygulaması

**NotZeka**, Python 3 standart kütüphanesi ve SQLite altyapısı üzerine kurulmuş, ekstra paket kurulumu gerektirmeyen modern bir web not alma uygulamasıdır.

## Öne Çıkan Özellikler

- **Hibrit Yapay Zeka Motoru:**
  - **Yerel Çevrimdışı AI:** API anahtarı olmadan anında çalışan Türkçe/İngilizce özetleme, aksiyon/görev çıkarma, yazım düzenleme, maddeleştirme, genişletme, etiket/başlık önerme ve notlar arası soru-cevap.
  - **Harici LLM Desteği:** Ayarlar'dan tek tıkla **Google Gemini**, **OpenAI (veya OpenAI uyumlu API'ler)** veya yerel **Ollama** bağlantısı yapılandırabilirsiniz.
  - **Otomatik Yedek (Fallback):** Harici API ulaşılamadığında isterseniz otomatik olarak yerel AI motoruna düşer.
- **Zengin Editör & Üretkenlik:**
  - Yaz, Bölünmüş (Split) ve Canlı Markdown Önizleme modları
  - Seçili metin üzerinde anında AI dönüştürme ve **Geri Al** desteği
  - Etkileşimli görev/aksiyon maddeleri listesi
  - Klasörler, etiket bulutu, sabitleme, arşivleme, çöp kutusu ve anlık arama
  - Tek tıkla `.md`, `.txt`, `.json` dışa aktarma ve tam veritabanı yedeği
  - Koyu (Dark) ve Açık (Light) tema

## Kurulum ve Çalıştırma

Ekstra kütüphane kurulumu gerekmez (Python 3.10+ yeterlidir):

```bash
py app.py
# veya: python app.py
```

Veya Windows'ta `launch.bat` dosyasına çift tıklayabilirsiniz.

### İsteğe Bağlı Komut Satırı Parametreleri

```bash
py app.py --port 8765 --no-browser
```

## Testleri Çalıştırma

```bash
py -m unittest discover -s tests -v
```
