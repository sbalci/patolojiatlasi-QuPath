# Araştırma projesini paylaşma kılavuzu

`qupath-extension-atlas` QuPath eklentisiyle dijital patoloji tam kesit görüntüleri (WSI) üzerinde
**kör (blinded) slayt inceleme çalışması** yürüten **çalışma koordinatörleri ve katılımcı
araştırmacılar** için kılavuzdur. Sessiz ve anonim odak/gezinme kaydı yapan bir **QuPath araştırma
projesini** katılımcılara nasıl dağıtacağınızı ve verilerini nasıl geri alacağınızı anlatır; uzamsal ·
zamansal · yönsel inceleme araştırması içindir (göz izleyici olmadan, göz izleme benzeri çözümleme).

**Hızlı başlangıç:** Araştırmacılar → [1. bölüm](#1-qupath--eklentiyi-kurun--projeyi-açmadan-önce); sonra projeyi açın, slaytları
normal şekilde inceleyin, en sonda tek bir `atlas-focus_*.zip` dosyasını e-postayla geri gönderin.
Koordinatörler → [Gönderilecek paket](#gönderilecek-paket), ardından [onay modeli](#onay-modeli--ve-gözlemci-etkisi-dengesi-mutlaka-okuyun).

İki bölüm var: bir **araştırmacı hızlı kılavuzu** (projeyi açan kişiye verin) ve bir **koordinatör
kılavuzu** (projeyi hazırlayıp gönderen için).

> **"QuPath yeterli mi, eklenti de gerekli mi?" sorusunun kısa yanıtı: ikisi de gerekli.** Yalnız QuPath
> yetmez. `qupath-extension-atlas` eklentisi (1) atlas slaytlarını açan Deep-Zoom okuyucuyu ve
> (2) kayıt + onay mekanizmasının tamamını sağlar. Eklenti olmadan atlas slaytları görüntülenmez ve
> kayıt bayrağı hiçbir şey yapmaz.

*(English version: [SHARING.md](SHARING.md).)*

---

## Araştırmacı için (projeyi alan kişi)

### 1. QuPath + eklentiyi kurun — projeyi açmadan **önce**

1. **QuPath 0.6 veya üstü** — [qupath.github.io](https://qupath.github.io) adresinden indirin (Java 21).
2. **Eklenti** (zorunlu — hem slaytları açar hem kaydı çalıştırır). En kolayı, koordinatör JAR'ı
   pakete koyduysa:
   - **Pakete gömülü JAR (en basit):** paketteki **`qupath-extension-atlas-<sürüm>.jar`** dosyasını
     QuPath penceresine sürükleyin → kurulumu onaylayın → **QuPath'i yeniden başlatın.** Bu adım için
     internet veya katalog gerekmez.
   - *Veya* **Katalog:** QuPath → `Extensions ▸ Manage extension catalogs ▸ Add` →
     `https://github.com/sbalci/patolojiatlasi-QuPath` → sonra `Extensions ▸ Manage extensions ▸
     Install` → yeniden başlatın.
   - *Veya* JAR'ı projenin GitHub *Releases* bölümünden indirip yukarıdaki gibi sürükleyin.
3. **İnternet** — yalnızca proje **atlas** slaytları kullanıyorsa gerekir (slaytlar
   `images.patolojiatlasi.com` üzerinden akış olarak gelir); önceden indirilecek bir şey yoktur.
   Yerel slaytlı projeler internet gerektirmez.

> ⚠️ **Eklentiyi önce kurun.** Projeyi eklenti olmadan açarsanız hiçbir şey bozulmaz — ama slaytlar
> görüntülenmez ("unable to build server" iletisi), kayıt çalışmaz ve oturum boşa gider. Eklentiyi
> kurun, yeniden açın; sorunsuz çalışır.

### 2. Projeyi açın

1. Proje zip'ini kalıcı bir klasöre çıkarın (ör. Belgeler). İçindeki dosyaları başka yere taşımayın
   (`project.qpproj`, `data/`, `atlas-research.json`, …).
2. QuPath → `File ▸ Project… ▸ Open project…` → **`project.qpproj`** seçin.
3. İlk açılışta bir kez **"Araştırma kaydı"** bildirimi görebilirsiniz: kabul ederseniz baktığınız
   bölgeler ve süre **anonim ve sessizce** kaydedilir (kimlik yok, ekranda hiçbir şey gösterilmez).
   Katılmak için **Tamam**'a basın. *(Bazı çalışmalarda onay, katılımcı alımı sırasında ayrıca alınır;
   o durumda bildirim görünmez — koordinatörünüze sorun.)*
4. **Bir slayt açılmazsa** ve proje **kendi yerel slaytlarınızı** kullanıyorsa: QuPath dosyayı
   yeniden bağlamayı önerir — koordinatörün **ayrıca** gönderdiği slayt dosyalarını kaydettiğiniz
   klasörü gösterin. Atlas slaytları yeniden bağlama gerektirmez (URL'den akar).

### 3. Slaytları normal şekilde inceleyin

Her zamanki gibi kaydırın, yakınlaştırın, slaytlar arasında gezin. **Her şey otomatik ve sessizce
kaydedilir** — basılacak düğme yoktur, ısı haritası gösterilmez (bu bilinçlidir: nereye baktığınızı
görmek nasıl baktığınızı değiştirir). Doğal çalışın.

> ⚠️ **Çalışmanız anotasyon çizmenizi istiyorsa,** çizdiğiniz anotasyon şekilleri *ve üzerlerine
> yazdığınız not/yorum metni* geri gönderilen verinize kaydedilir. Anotasyon notuna **kimlik
> belirten bir bilgi yazmayın** (hasta adı, protokol/dosya numarası) — geometri anonimdir, ancak
> yazdığınız serbest metin olduğu gibi saklanır.

> ⚠️ **Çalışmanız bir tanı/karar girmenizi istiyorsa,** bir slaytı bitirdiğinizde otomatik
> sorulabilir, ya da kendiniz **Extensions ▸ Araştırma ▸ Odak ısı haritası ▸ Bu slayt için
> tanı/karar gir…** yolunu açabilirsiniz — serbest metin bir tanı ve isteğe bağlı 1–5 güven
> derecesi girersiniz. Tanı alanına **kimlik belirten bir bilgi yazmayın** (hasta adı, protokol/
> dosya numarası) — anotasyon notunda olduğu gibi, yazdığınız metin olduğu gibi saklanır.
> Koordinatörünüz otomatik soruyu kapatabilir; her hâlükârda **QuPath'ten çıkmadan önceki son
> slaytta otomatik soru çıkmaz** (kapanış sırasında bir pencere açmak güvenli değildir) — o slayt
> için karar kaydetmek isterseniz kapatmadan önce yukarıdaki menü eylemini kullanın.

### 4. Verinizi geri gönderin

Bitirdiğinizde (projeyi kapatın veya QuPath'ten çıkın), eklenti proje klasörüne **tek bir dosya**
yazar:

```
<proje klasörünüz>/atlas-focus_<tarih-saat>_<kimlik>.zip
```

**O tek zip'i koordinatöre e-postayla gönderin.** (Emin değilseniz tüm `atlas-focus/` alt klasörünü
gönderin — hepsini içerir.) **Anonimdir** — ad yok, rastgele oturum kimliği ve yalnızca tarih — güvenle
gönderilebilir. Bu *veri* zip'i, aldığınız *proje* zip'inden **farklı bir dosyadır.**

### Sık sorulanlar

- **Eklenti gerçekten gerekli mi?** Evet — yukarıya bakın. Yalnız QuPath slaytları açamaz ve kayıt yapamaz.
- **Slayt yüklenmiyor.** Atlas slaytı → internetinizi kontrol edin. Kendi slaytınız → yeniden bağlayın (adım 2.4).
- **Verilerim nerede?** Proje klasöründe: `atlas-focus/` ve `atlas-focus_*.zip`.
- **Anonim mi?** Evet — ad yok, rastgele kimlik, yalnızca tarih.
- **Kayıt sırasında ekranda hiçbir şey görünmüyor.** Doğru — kayıt tasarım gereği gizlidir ve görünmez.
- **Kaydı kendim kontrol edebilir/açıp kapatabilir miyim?** Normalde gerekmez — proje sizin için
  başlatır. İsteğe bağlı elle geçiş: **Extensions ▸ Araştırma ▸ Odak ısı haritası ▸ Gezinme kaydı
  (araştırma)** (ör. açık olduğunu doğrulamak için).

---

## Koordinatör için (projeyi hazırlayıp gönderen)

### Gönderilecek paket

Dağıttığınız zip'e şunları koyun (küçük tutun — aşağıdaki slayt notlarına bakın):

- **Proje klasörü** (`project.qpproj`, `data/`, `atlas-research.json`).
- **Eklenti JAR'ı** `qupath-extension-atlas-<sürüm>.jar` (alıcılar sadece sürükleyip bırakır —
  katalog/internet kurulumu gerekmez ve sürüm garantili uyumlu olur). MIT lisanslı, yeniden dağıtılabilir.
- Kısa bir **`README-first.txt`** (şablonu bu dosyanın sonunda).

### Slaytlar — proje zip'ini küçük tutun

- **Atlas slaytları (bugün çalışır):** projeyi atlas tarayıcısından oluşturun
  (`Extensions ▸ Patoloji Atlası ▸ Slaytlara göz at… ▸ Proje oluştur…`) ve **"Araştırma projesi —
  gezinme kaydı (blinded)"** kutusunu işaretleyin. Girdiler **DZI URL**'leridir; proje zip'i çok
  küçük olur ve slaytlar alıcının makinesinde akış olarak gelir (eklenti + internet gerekir).
- **Kendi yerel slaytlarınız (SVS vb.):** proje oluşturucu yalnızca atlas içindir; bu yüzden
  slaytlarınızdan **normal bir QuPath projesi** kurun, sonra iki yoldan biriyle araştırma projesi
  olarak işaretleyin:
  - **Tek tık (önerilen):** proje açıkken **Extensions ▸ Araştırma ▸ "Mevcut projeyi araştırma
    projesi yap (gezinme kaydı)…"** `atlas-research.json` dosyasını sizin için yazar, bir kez onay ister ve kaydı bu oturumda da
    hemen başlatır.
  - **Elle:** proje klasörüne kendiniz bir `atlas-research.json` dosyası ekleyin:
    ```json
    { "schema": "atlas-research/1", "blindedTracking": true, "consented": false }
    ```
  Her iki yolda da eklenti, proje her açıldığında `atlas-research.json` dosyasını slayt kaynağından
  bağımsız olarak okur; kayıt her açılışta başlar. **Slayt dosyalarını ayrıca gönderin** (büyüktürler — projeye sıkıştırmak
  pratik değildir); alıcılar açarken yeniden bağlar.

### Onay modeli — ve gözlemci etkisi dengesi (mutlaka okuyun)

Okuyucuya, işe başladığı anda izlendiğini söylemek **nasıl baktığını değiştirebilir**
(tepkisellik / Hawthorne etkisi) — bu da tarafsız tasarımı zayıflatır. Bilinçli seçin:

- **(A) Katılımcı alımında onay + sessiz kayıt — geçerlilik için önerilen.** Yazılı bilgilendirilmiş onamı
  **katılımcı alımı sırasında bir kez** alın (etik kurul onaylı; genel ifade, ör. "slayt yazılımını kullanımınız
  anonim olarak kaydedilebilir"), sonra `atlas-research.json` içinde **`"consented": true`** ile
  gönderin ki **uygulama içi bildirim çıkmasın** ve davranış doğal kalsın. Tepkiselliği ayrıca
  azaltın: genel çerçeveleme (ölçtüğünüz değişkeni — bakış/süre — adlandırmak zorunda değilsiniz;
  etik kurullar, sonradan bilgilendirme (debrief) koşuluyla eksik ama yanıltıcı olmayan açıklamaya izin verir), **doğal
  görev** (gerçek tanı/eğitim işi) ve **alışma** (ilk birkaç ısınma oturumunu dışarıda bırakın).
  Çalışma bitince katılımcıları bilgilendirin ve verilerini geri çekme seçeneği sunun.
- **(B) Uygulama içi oturum onayı.** **`"consented": false`** ile gönderin; her okuyucu ilk açılışta
  bir kez bildirimi görür. Dijital onay kaydı olarak en basit seçenektir, ancak katılımcıyı en çok yönlendiren de budur.
- **Yararlı gerçek:** **karşılaştırmalı** sorularda (uzman vs asistan, koşul A vs B) gözlemci etkisi
  gruplar arasında ortak bir sabittir ve **büyük ölçüde birbirini götürür** — bir miktar tepkisellikle
  bile karşılaştırmalar geçerli kalır.

> ⚠️ **Onay tuzağı.** Projeyi *siz* kurup test ederken onay bildirimi **sizin** QuPath'inizde çıkar.
> **Tamam**'a basarsanız `consented:true` yazılır ve korunur. Bu nedenle bilinçli karar verin: (B) için
> zip'lemeden **önce** bildirimi **İptal** edin (veya `"consented": false` yapın); (A) için `true`
> bırakmak bilinçlidir. Yanlış değeri gönderirseniz ya herkes bildirimsiz kaydedilir (B istenmişse) ya
> da istemediğiniz halde herkese sorulur (A istenmişse).

> **Bu, bir etik kurul kararıdır.** Eksik açıklama + sonradan bilgilendirme tasarımı etik kurulunuzca
> onaylanmalıdır. Bu kılavuz standart yöntemi anlatır; seçiminizi dayatmaz.

### Veriyi geri alma ve çözümleme

- Alıcılar `atlas-focus_*.zip` dosyalarını (anonim) geri gönderir. **`sessionId → katılımcı`
  eşlemesini uygulama dışında tutun** (üçüncü bir tarafta ayrı bir dosya) — **çift kör** olmasını
  sağlayan budur: çözümleyen kişi kimliğe (ve koşul kodu kullanırsanız gruba) kör çalışır.
- Geri gelen zip'leri **[`analysis/`](analysis/README.md)** araçlarıyla çözümleyin:
  `analysis/python/` (numpy/pandas/matplotlib/scipy) veya `analysis/R/` (jsonlite/ggplot2/irr) —
  kişi-başı ölçütler, okuyucular-arası uyum/konsensüs, referans (uzman/ROI) karşılaştırması, gezinme
  yolu; hızlı bakış için `tools/quicklook-blinded-focus.py`. Etiketlerde ad değil **koşul kodu**
  (`--labels sessionId,label`) kullanın.
- Kayıt beş boyutu yakalar: **uzamsal** (odak ızgarası, sıcak noktalar, örtüşme), **zamansal**
  (bekleme-ms + toplam süre, boşta-geçen süre), **yakınlaştırma** (büyütme bantları, genel tarama ve
  yakın odaklanma), **yörünge** (sıralı gezinme yolu, şema/3: dönüş açısı, fiksasyon, DTW) ve **fare/imleç**
  (şema/5: imleç eşleşmesi, fare-bekleme uyumu). Zenginleştirilmiş ölçüt kümesi (boşta-süre-hariç-
  tutma uyarıları, fiksasyon/DTW/fare-uyum çıktıları, standart veya üçte birlik (tersil) büyütme dilimi seçeneği vb.)
  [`analysis/python/README.md`](analysis/python/README.md) /
  [`analysis/R/README.md`](analysis/R/README.md) içinde "Phase 3 enrichment" bölümünde
  belgelenmiştir — eski çıktıyla yeni çıktıyı karşılaştırmadan önce okuyun.

#### Çalışmanız slayt-başı tanı kaydediyorsa — iki geçişli elle-notlandırma iş akışı

Kaydedilen tanı her zaman **serbest metindir**; hiçbir şey otomatik notlandırmaz (eş anlamlı
eşleştirme yok, cevap anahtarıyla metin karşılaştırması yok). Notlandırma, bilinçli, elle yapılan
ikinci bir geçiştir:

1. **Birinci geçiş — tanıları toplayın.** Analizi, karşılaştırma için bir referans yanıt görmek
   isterseniz isteğe bağlı `--key key.csv` (`slideKey,correctDx`, başlık satırı isteğe bağlı) ile
   çalıştırın. Bu, `decisions.csv` dosyasını yazar — her (slayt, oturum) için bir satır: `diagnosis`,
   `confidence` (1–5 veya boş) ve yanında `correctDx` — ama `correct` sütunu **boştur**. `--key`
   yalnızca **görüntüleme amaçlıdır**: hiçbir satırı doğru/yanlış olarak işaretlemez.
2. **Elle notlandırın.** `decisions.csv`'yi açın, her satırın `diagnosis`'ini referans yanıtla siz
   karşılaştırın (klinik muhakeme — serbest metin bırakmanın amacı da bu, seçmeli liste değil) ve
   yeni bir sayfa yazın: `slideKey,sessionId,correct` (`correct` = `1`/`0`). Birleştirme kararlı
   `sessionId` üzerinden yapılır, görüntülenen `session` etiketi üzerinden **değil** — bu yüzden
   oturumları sonradan yeniden etiketleseniz bile bu sayfa geçerli kalır.
3. **İkinci geçiş — notlarla yeniden çalıştırın.** 2. adımdaki sayfanızla `--graded
   decisions_graded.csv` vererek yeniden çalıştırın. Bu, `correct` sütunu dolu olarak
   `decisions.csv`'yi yeniden yazar ve ayrıca `nav_accuracy.csv` ile `summary.md` içinde bir
   "Navigation ↔ diagnostic accuracy" bölümü yazar — gezinme ölçütlerini (yakınlaştırma, tarama
   hızı, kapsama, …) doğru/yanlış ile ilişkilendirir; kurallar
   [`analysis/python/README.md`](analysis/python/README.md) /
   [`analysis/R/README.md`](analysis/R/README.md) içinde belgelenmiştir. `--graded` olmadan hiçbir
   doğruluk ilişkisi hesaplanmaz — en az bir elle notlandırılmış satır gerekir.

---

## `README-first.txt` — her zip'e koyun

```
QuPath gezinme-kaydı araştırma projesi — hızlı başlangıç

1. QuPath 0.6+ kurun  (https://qupath.github.io).
2. Eklentiyi kurun: qupath-extension-atlas-<sürüm>.jar dosyasını QuPath
   penceresine sürükleyin, onaylayın ve QuPath'i YENİDEN BAŞLATIN.
   (Bunu 3. adımdan ÖNCE yapın.)
3. QuPath'te: File > Project... > Open project... > project.qpproj
   - "Araştırma kaydı" bildirimi çıkarsa kabul edin.
   - Atlas slaytları internetten akar; yerel slaytlarda sorulunca yeniden bağlayın.
4. Slaytları normal inceleyin. Kayıt otomatik, sessiz ve anonimdir.
5. Bitince proje klasöründeki  atlas-focus_<tarih>_<kimlik>.zip  dosyasını
   çalışma koordinatörüne geri gönderin.

Sorular: SHARING.tr.md (veya İngilizce SHARING.md).
```
