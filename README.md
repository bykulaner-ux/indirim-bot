# İndirim Botu

Teknoloji ürünlerinin fiyatlarını takip eder. Fiyat düşünce Telegram'dan haber verir ve ürünün en ucuz hangi mağazada olduğunu yazar.

## Nasıl çalışır
- **Akakçe** (ana kaynak): her saat taranır. Teknosa, Vatan, Hepsiburada, Trendyol, Amazon, n11, idefix, Turkcell Pasaj, Troy, Gürgençler ve marka mağazaları dahil yüzlerce mağazanın fiyatı buradan gelir.
- **Mağazalar** (90 dakikada bir doğrudan): MediaMarkt, n11, Trendyol, Hepsiburada, Amazon TR, Teknosa, Vatan, Pazarama, PttAVM, Çiçeksepeti, idefix, İtopya, İncehesap. Sitenin robots.txt dosyası izin vermiyorsa o mağaza atlanır, fiyatları Akakçe'den gelmeye devam eder.
- **Kategoriler**: Cep Telefonu, Bilgisayar, TV, Tablet, Klima, Beyaz Eşya, Apple Aksesuar, Saat (aranan kelimeler config.yaml dosyasında).
- **Sahte indirim koruması**: yeni fiyat, son 14 günün ortanca fiyatıyla karşılaştırılır. Önce zam yapılıp sonra "indirim" diye eski fiyata dönülmesi bildirim tetiklemez.

## Kurulum (VPS)
    sudo bash install.sh
Kurulum Telegram token'ını sorar, sonra her kaynağı test eder. Bitince Telegram'da kendi botuna /start yaz.

## Telegram komutları
/durum · /ara iphone 16 · /esik 7 500 · /tara · /magazalar · /duraklat · /devam

## Notlar
- Bot ilk gün fiyat geçmişi toplar. Bildirimler ikinci taramadan itibaren gelmeye başlar.
- 01:00-08:00 arası gelen fırsatlar biriktirilir ve sabah toplu gönderilir (config: sessiz_saatler).
- Siteler tasarımını değiştirirse `python bot.py test` hangi kaynağın bozulduğunu gösterir.
