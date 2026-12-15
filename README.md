# Patoloji Atlası for QuPath | Digital Pathology Slide Browser

**A free, open-source QuPath extension (QuPath 0.6+) that opens the whole-slide images (WSI) of the [Patoloji Atlası / Histopathology Atlas](https://www.histopathologyatlas.com/) inside QuPath.** Slides are served as Deep Zoom (DZI) pyramids and streamed tile by tile, so there is nothing to download. Browse real histopathology teaching cases by diagnosis, organ or stain, compare stains side by side, and build slide collections, quizzes and projects for digital pathology teaching and self-study. Aimed at pathologists, pathology trainees and educators, and at computational-pathology researchers who want atlas slides in a QuPath project.

**Quick start:** QuPath → *Extensions → Manage extensions → Manage extension catalogs → Add* → paste `https://github.com/sbalci/patolojiatlasi-QuPath` → *Install* → restart QuPath → *Extensions → Patoloji Atlası → Slaytlara göz at…* ([details](#install)).

[Install the QuPath extension](#install) · [Technical overview for developers](#how-it-works-for-developers) · [Türkçe hızlı başlangıç](#türkçe-hızlı-başlangıç-kılavuzu-patologlar-için) · [Documentation site](https://www.serdarbalci.com/patolojiatlasi-QuPath/)

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Release](https://img.shields.io/github/v/release/sbalci/patolojiatlasi-QuPath)](https://github.com/sbalci/patolojiatlasi-QuPath/releases/latest)
[![Build](https://github.com/sbalci/patolojiatlasi-QuPath/actions/workflows/build.yml/badge.svg)](https://github.com/sbalci/patolojiatlasi-QuPath/actions/workflows/build.yml)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.21443833.svg)](https://doi.org/10.5281/zenodo.21443833)

**Türkçe:** [Patoloji Atlası](https://www.patolojiatlasi.com/) slaytlarını QuPath içinde açın, aynı olgunun farklı boyamalarını karşılaştırın ve eğitim için slayt koleksiyonları hazırlayın.

---

## Türkçe Hızlı Başlangıç Kılavuzu (Patologlar İçin)

**Patoloji Atlası QuPath Eklentisi**, [patolojiatlasi.com](https://www.patolojiatlasi.com/) ([histopathologyatlas.com](https://www.histopathologyatlas.com/)) üzerindeki yüzlerce tam kesit dijital patoloji slaytını (WSI) **bilgisayarınıza gigabaytlarca dosya indirmeden**, doğrudan QuPath içinde açmanızı, karşılaştırmanızı ve eğitim/araştırma setleri hazırlamanızı sağlar. Slaytlar internet üzerinden, görüntülediğiniz kısım kadar parça parça yüklenir; bu yüzden **internet bağlantısı gerekir**.

### 1. Kurulum (yalnızca bir kez yapılır)

Bilgisayarınızda **QuPath 0.6.0 veya daha yeni** bir sürüm kurulu olmalıdır (QuPath'te **Help → About QuPath** penceresinden bakabilirsiniz). İki yoldan birini seçin.

**Yol A — Eklenti listesi (katalog) ile (önerilen; sonraki güncellemeler de buradan gelir)**

1. QuPath üst menüsünden **Extensions → Manage extensions** penceresini açın ve penceredeki **Manage extension catalogs** düğmesine tıklayın.
2. Açılan pencerede **Add** düğmesine tıklayın, aşağıdaki adresi olduğu gibi kopyalayıp yapıştırın ve onaylayın:
   ```text
   https://github.com/sbalci/patolojiatlasi-QuPath
   ```
3. **Manage extensions** penceresine dönün; listede **QuPath Patoloji Atlası extension** satırındaki **Install** (Kur) düğmesine tıklayın.
4. QuPath'i **tamamen kapatıp yeniden açın**.

**Yol B — JAR dosyasını sürükleyip bırakarak**

1. [Son sürüm sayfasındaki](https://github.com/sbalci/patolojiatlasi-QuPath/releases/latest) **Assets** bölümünden `qupath-extension-atlas-<sürüm>.jar` dosyasını indirin. (JAR, QuPath'in okuduğu bir eklenti dosyasıdır; açmaya veya çift tıklamaya çalışmayın.)
2. QuPath'i açın ve dosyayı **QuPath penceresinin üzerine sürükleyip bırakın**; kurulum sorusunu onaylayın.
3. QuPath'i **tamamen kapatıp yeniden açın**.

**Kurulumdan sonra ne görmelisiniz?** Üst menüde **Extensions → Patoloji Atlası** satırı görünür. (**Extensions → Araştırma** menüsü de eklenir; yalnızca araştırma projeleri içindir, günlük kullanımda gerekmez.)

**Menü görünmüyorsa:** QuPath'i tamamen kapatıp açın (pencereyi küçültmek yetmez). Hâlâ yoksa **Extensions → Manage extensions** penceresinde eklentinin kurulu görünüp görünmediğine bakın; görünmüyorsa Yol B'yi deneyin.

### 2. İlk 5 dakika

1. **Extensions → Patoloji Atlası → Slaytlara göz at…** menüsünü açın. Slayt listesini içeren bir pencere açılır.
2. Üstteki arama kutusuna bir tanı, organ veya boya adı yazın (ör. `gastrit`). Liste kendiliğinden daralır.
3. Bir vakaya **çift tıklayın**. Slayt birkaç saniye içinde QuPath'in ana penceresinde açılır; pencerenin altındaki durum satırı "açılıyor…" der.
4. Fare tekerleğiyle yakınlaştırın, sürükleyerek gezinin. Görüntü bulanık başlayıp netleşirse bu normaldir: parçalar internetten yükleniyordur.
5. Aynı vakanın diğer boyalarını görmek için **Extensions → Patoloji Atlası → Karşılaştır → Bu vakanın boyalarını karşılaştır…** seçin; boyalar yan yana ve birlikte hareket eden pencerelerde açılır. Tek pencereye dönmek için aynı menüde **Tek görünüme dön** seçin.

### 3. Günlük kullanım ve temel özellikler

- **Slayt arama ve açma (`Extensions → Patoloji Atlası → Slaytlara göz at…`):**
  - Arama kutusuna Türkçe veya İngilizce **tanı, organ veya boya adı** (örn. `gastrit`, `ksantogranülomatöz`, `CD3`, `PAS`) yazarak filtreleyin.
  - İstediğiniz vakaya **çift tıklayın** veya **QuPath'te aç** düğmesine basın; slayt internet üzerinden anında yüklenir.
- **Basit görünüm (`Extensions → Patoloji Atlası → Basit görünüm (analiz menülerini gizle)`):**
  - Ders anlatırken veya slayt incelerken QuPath'in analiz odaklı üst menülerini (Analyze, Classify, Automate, TMA) gizleyerek okumaya odaklı bir arayüz sağlar; aynı işaretli seçeneği kaldırınca menüler geri gelir. Yalnızca oturum boyunca geçerlidir.
- **Aynı vakanın boyalarını yan yana karşılaştırma (`Extensions → Patoloji Atlası → Karşılaştır → Bu vakanın boyalarını karşılaştır…`):**
  - Açık olan vakanın H&E, İHK ve özel boyalarını QuPath'in eş zamanlı (senkronize) bölünmüş ekranında yan yana açar; birinde gezindiğinizde diğer boyalar da aynı alanı takip eder.
- **Kendi vakanızın yanında referans açma (`Extensions → Patoloji Atlası → Referans → Referans slayt aç…`):**
  - Kendi bilgisayarınızdaki bir slaytı incelerken, atlas kataloğundan benzer bir vakayı **ikinci bir pencerede ve aynı büyütmede (µm/px eşlenmiş olarak)** yanına açar.
- **Ders / sınav / proje seti oluşturma (`Sepete ekle` → `Proje oluştur…`):**
  - Tarayıcıda beğendiğiniz slaytları **Sepete ekle** ile toplayıp **Proje oluştur…** düğmesine basın. Slaytlar internetten aktığı için oluşan QuPath projesi birkaç kilobayttır; asistanlarınıza veya öğrencilerinize e-postayla gönderebilirsiniz.
- **Kendi kendine çalışma sınavı ve slayt turları (`Extensions → Patoloji Atlası → Sınav / Quiz → Çöz…` veya `Hazırla…`):**
  - Çoktan seçmeli, açık uçlu, çizim (anotasyon) veya bölge bulma soruları içeren taşınabilir `.json` sınav/tur paketleri hazırlayın veya çözün.
- **Yayın ve sunum için hazır atıf (`Extensions → Patoloji Atlası → Atıf → Açık slaytı alıntıla…` / `Bu bölgeyi alıntıla…`):**
  - Makale, poster veya ders sunumlarınızda kullandığınız slayt veya işaretlediğiniz bölge için APA/BibTeX/RIS biçiminde hazır kaynakça ve şekil altyazısı üretir.

### 4. Sık karşılaşılan durumlar

- **"Slayt açılamadı" penceresi:** çoğunlukla internet bağlantısı veya kurum güvenlik duvarıdır. Bağlantınızı kontrol edin; kurum ağındaysanız bilgi işlem birimine `patolojiatlasi.com` adresinin erişime açık olup olmadığını sorun. Pencerenin **Ayrıntıları göster** bölümü, destek isterken göndermeniz gereken teknik bilgiyi içerir.
- **Görüntü gri veya parça parça boş:** parçalar hâlâ yükleniyordur ya da bağlantı yavaştır; birkaç saniye bekleyin, gerekirse biraz uzaklaştırıp yeniden yakınlaştırın.
- **Durum satırında "kalibrasyon yok":** slaytın piksel boyutu (µm/px) bilinmiyor demektir. **Yalnızca bakıyorsanız sorun değildir.** µm cinsinden ölçüm (uzunluk, alan) yapacaksanız önce **Extensions → Patoloji Atlası → Piksel boyutu ayarla…** ile ayarlayın.
- **Liste güncellenemedi:** internet yoksa eklenti kendi içindeki yerleşik listeyi kullanır; slaytları açmak için yine internet gerekir.

> Araştırma projeleri ve gezinme kaydı (araştırma) için Türkçe kılavuz: **[SHARING.tr.md](SHARING.tr.md)**. Geliştirici ve araştırma ayrıntıları aşağıdaki İngilizce bölümlerdedir.

---

## About

Browse the whole-slide images published on **patolojiatlasi.com** from inside QuPath and open
any of them directly — the slides are streamed tile-by-tile over HTTP, with nothing to download
in advance. The atlas serves its slides as **Deep Zoom (DZI)** pyramids (produced by `vips dzsave`
and shown on the website with OpenSeadragon); this extension adds a DZI image reader to QuPath plus
a browsable catalogue driven by the atlas's own image list.

The **Patoloji Atlası** is a whole-slide image teaching collection curated by pathologists and
published openly on the web. This extension brings that same collection into QuPath so the slides
can be browsed and opened for study and analysis without leaving the application. An **About**
button in the browser window (and the extension's entry in QuPath's extension manager) links back
to these sites:

- **Türkçe:** [patolojiatlasi.com](https://www.patolojiatlasi.com/)
- **English:** [histopathologyatlas.com](https://www.histopathologyatlas.com/)

Website images, favicons, and the extension icon are available in the [visual asset pack](assets/brand/README.md).

**Related work:** [QuPath Edu / OpenMicroanatomy](https://github.com/openmicroanatomy)
(Yli-Hallila et al., *Journal of Anatomy* 2025;246(5):846–856,
[doi:10.1111/joa.14172](https://doi.org/10.1111/joa.14172)) is a server-based QuPath teaching
extension (workspaces, hidden-answer annotations, slide tours). This extension serves the same
educational space with a deliberately serverless design: slides stream read-only from the public
atlas, and every study artifact (quiz/tour packs, collections, recordings) is a portable local file.

---

## What it does

- Adds **Extensions → Patoloji Atlası → Slaytlara göz at…**, opening a searchable window that lists every
  image grouped by category (Gastrointestinal, Pancreatobiliary, Neuropathology, …), with a
  thumbnail preview and a **Yalnızca yayımlanmış vakalar** (*Published only*) filter.
- Each entry is a single stain of a case, so multi-stain cases (H&E plus IHC / special stains
  such as Warthin-Starry, Giemsa, CISH, PAS…) each appear as their own openable image.
- Double-click an image (or select it and press **QuPath'te aç**) to open it.
  - With a **project** open, the slide is added to the project and opened as an entry, so your
    annotations, detections and measurements are saved with the project.
  - With no project open, it opens in the current viewer for read-only viewing.
- **Curate a project from several images.** Use **Sepete ekle** (button or the tree
  right-click menu **Seçim sepetine ekle**) to build up a set as you browse and search — the selection persists across
  searches and *Listeyi güncelle*. Then **Proje oluştur…** opens a dialog where you review the set
  and either create a **new project** on disk or **add the selection to the current project**.
  Because slides stream from URLs, the resulting project is tiny and portable — hand the project
  folder to students (they need this extension installed) to run a course, seminar, or exam set.
- **Listeyi güncelle** (*Refresh list*) pulls the latest `lists/list.yaml` live from the
  `patolojiatlasi/patolojiatlasi.github.io` repository, so new cases appear without updating the
  extension. A snapshot of the list (288 images) is bundled so the browser works offline out of
  the box.
- Registers `.dzi` URLs as an openable image type, so **File → Open URI…** with any
  `https://images.patolojiatlasi.com/<case>/<stain>.dzi` link works too.
- **Opens local Deep Zoom folders too** — **Patoloji Atlası → *Bilgisayardan DZI slaytı aç…*** reads a `.dzi`
  sitting next to its `<name>_files/` directory on disk, the same pyramid format the atlas serves.
  Useful for a slide you have exported with `vips dzsave` but not yet published. It is an explicit
  command rather than drag-and-drop because QuPath may filter unknown extensions before any image
  reader is consulted. With a project open the slide is added to it, because annotations on a
  slide opened *without* a project live only in memory and are lost on close.
- **Named teaching regions.** **Patoloji Atlası → Bölgeler → *Bölgeleri dışa aktar…*** writes the
  slide's named annotations to `<slide>.regions.json` beside the pyramid. That one small file is
  read by three different things: this extension (*Bölgeleri içe aktar…* to revise them), the
  OpenSeadragon web viewer (click a region name, the slide zooms to it), and the atlas MCP server
  (so an assistant can list a slide's regions and open one). Coordinates are plain full-resolution
  pixels — the space QuPath, the DZI descriptor and OpenSeadragon all already share, so nothing is
  transformed anywhere along the way. Name an annotation `Lenfoid agregat | Lymphoid aggregate` to
  give it both languages. Full workflow, the `atlas-regions/1` format, and the invariants that keep
  the three consumers in step: **[docs/teaching-regions.md](docs/teaching-regions.md)**.
- **GeoJSON region exchange.** **Bölgeler → *GeoJSON dışa aktar… / içe aktar…*** writes and reads a
  separate GeoJSON `FeatureCollection` for QuPath, R tools such as wsiTools, and geometry checks.
  The exchange file carries full-resolution pixel coordinates, feature UUIDs, names, classes,
  descriptions, and slide dimensions when exported here. Polygon holes and fractional coordinates
  remain in the geometry; QuPath 0.6 ROI conversion can shift fractional coordinates by a few
  thousandths of a pixel, so use a 0.01 px tolerance for a QuPath round-trip check. Import checks
  dimensions and asks for confirmation when another tool
  omitted them; matching UUIDs can replace existing annotations after confirmation. The website
  and MCP server still use `<slide>.regions.json`, so export that format again after editing a
  GeoJSON copy if the published teaching regions should change. **Bölgeler → *Bölge dosyasını
  GeoJSON'a çevir…*** converts an existing published `.regions.json` without opening its slide;
  it copies stored geometry directly, avoiding QuPath ROI coordinate rounding.

---

## Quiz (self-study)

**Extensions → Patoloji Atlası → Sınav / Quiz → Hazırla…** and **Extensions → Patoloji Atlası →
Sınav / Quiz → Çöz…** turn atlas slides into a self-study quiz — no project and no server required.
Four question types are supported:

- **Multiple-choice** — a prompt with several options, one marked correct.
- **Free-text** — a prompt with a model answer to compare your own notes against.
- **Annotation task** — a prompt that asks you to mark or outline a feature on the slide (e.g.
  "mark every mitosis"); you draw with QuPath's normal annotation tools, then click **Göster** to
  overlay the instructor's reference annotation on the slide and compare by eye.
- **Guided navigation ("find it")** — a prompt that asks you to navigate to a region (e.g. "find
  the area of highest mitotic activity"); pan/zoom there yourself, then click **Göster** to
  overlay the target region and recentre the viewer on it.

- **Author** (`Sınav / Quiz → Hazırla…`) — with an atlas slide open, add a question of any of the four
  types; each question is bound to the slide that was open when you added it (its DZI URL is
  stored with the question), so one pack can span several slides. For an annotation or navigation
  question, draw and select the reference region on the slide yourself, then click **Referansı
  slayttan al** to capture its shape as the question's reference (annotation) or target
  (navigation) geometry. Save the finished set as a quiz-pack JSON.
- **Take** (`Sınav / Quiz → Çöz…`) — load a quiz-pack and work through its questions in order; each
  question opens its slide, you answer it — pick an option, type notes, draw an outline, or
  navigate to a region — then click **Göster** to reveal the correct MCQ option, the free-text
  model answer, or, for annotation/navigation questions, an overlay of the reference/target region
  drawn directly on the slide.
- This is **self-study**, not a graded exam. For **multiple-choice** and **free-text** questions
  there is no auto-grading at all — **Göster** only reveals the correct option or model answer for
  a visual self-compare, nothing is scored. For **annotation** and **navigation** questions,
  **Göster** additionally appends one measurement-only score line below the reference/target
  overlay: IoU % plus a hit/miss verdict, where a hit is "IoU > 0.3 or containment" (annotation:
  your drawn outline vs. the reference geometry; navigation: your viewport at reveal time vs. the
  target geometry). This score is a geometric measurement, not a clinical judgement, and it is
  **display-only**: it is never persisted, never written back into the quiz-pack, and disappears
  like everything else in the reveal area as soon as you move on. Nothing is saved anywhere:
  the quiz-pack is a single portable file you're free to email or hand out, and anything you draw
  while answering an annotation or navigation question is transient — it's cleared again as soon as
  you move to the next/previous question or close the window, so it never ends up saved in the
  project.
- **No QuPath? No problem.** [`web-tour-player/`](web-tour-player/) is a single self-contained
  HTML page that plays the same quiz/tour packs in a plain web browser — see its
  [README](web-tour-player/README.md) for deployment and CORS notes.

---

## Compare a case's stains

**Extensions → Patoloji Atlası → Karşılaştır → Bu vakanın boyalarını karşılaştır…** opens every stain of the case shown in the
active viewer — H&E plus any IHC / special stains — into QuPath's native multi-viewer grid, with
pan/zoom linked across all of them (QuPath's built-in **synchronize viewers** behavior), so you can
scroll one panel and have the others follow to the same field. The grid size (1×2 up to 2×3) is
picked to fit the number of stains; cases with more than six stains only show the first six. If the
active viewer isn't showing a cataloged atlas slide, or the slide's case has no other stains, you
get a message instead of a grid.

**Extensions → Patoloji Atlası → Karşılaştır → Tek görünüme dön** turns synchronization off and collapses the grid back to a
single viewer, closing the other panels (prompting to save first if any of them have unsaved
edits, exactly like QuPath's own close-viewer action).

---

## Bench-side reference

Open an atlas case in a **second viewer beside your own slide** — handy for comparing your own
case against a known reference while you work, without losing what's already open. Two ways to
launch it:

- **Browser right-click** — in **Slaytlara göz at…**, right-click a case and choose **Referans
  olarak yanında aç**.
- **Extensions → Patoloji Atlası → Referans → Referans slayt aç…** — a search-and-pick dialog
  (filter by title, organ, or stain) with a **Yanında aç** button (or double-click a row).

Either way, the reference slide streams into a new viewer added next to your active one; if
nothing is open yet, it opens directly into that single viewer instead (there's nothing to be
"beside" yet). When both slides carry a known pixel size (µm/px), the reference viewer's zoom is
matched automatically to show the same on-screen scale as yours. A small floating **Referans**
window appears alongside it with:

- **Büyütmeyi eşle** — re-match magnification on demand.
- **Kaydırmayı da eşle (tam senkron)** — toggle full pan/zoom sync between the two viewers
  (QuPath's built-in synchronize-viewers behavior).
- **Referansı kapat** — closes the reference viewer (prompting to save first if it has unsaved
  edits) and collapses the grid back to a single viewer.

---

## Automatic sweep (autoview)

**Extensions → Otomatik tarama…** opens a small control panel that pans the slide for you in a
serpentine — across, down a row, back, down again — the way you would screen a slide under a
microscope, so you can watch rather than drag.

- **Hız** is set in fields of view per second and read back as seconds per field. It is adjustable
  while the sweep runs. Deliberately not µm/s: atlas slides open uncalibrated, so a physical unit
  would be made up.
- **Yön** sweeps in rows (horizontal) or columns (vertical), and **Başlangıç** picks which corner to
  start from — all eight serpentine variants.
- **Boş alanları atla** skips blank glass. A coarse tissue map is built from the slide thumbnail and
  empty fields are dropped from the route, so a sweep does not spend minutes crossing background.
  **Doku duyarlılığı** decides how faint a region still counts as tissue. Background polarity is
  detected rather than assumed, so a dark-background image is handled by the same logic — though
  only RGB bright-field slides have actually been exercised.
- **Select an annotation first** to sweep only its bounding box; with nothing selected the whole
  slide is swept. The sweep runs at whatever magnification you are already at.

Because tiles stream over HTTP, the sweep **paces itself against the tile cache**: it checks how
much of the view ahead has actually arrived and eases off when it hasn't, so it never glides across
un-rendered grey. The progress bar and *alan i / N* readout track the route.

The sweep stops on its own when you click or scroll in the viewer, change slides, switch viewers,
rotate the image, or close the window. It refuses to start on a rotated image. Keyboard panning is
*not* watched, so press **Durdur** before panning with the arrow keys. While it runs, focus-heatmap
and navigation recording are **suppressed**, so an automated sweep is not recorded as if you had
looked there yourself.

Controls, the tile-pacing mechanism, the tissue-mask thresholds, the suppression contract every
viewer-driving tool must honour, and the diagnostics that tell a working pacer from a stalled one:
**[docs/autoview.md](docs/autoview.md)**.

---

## Related-content navigator

**Extensions → Patoloji Atlası → İlgili içerik…** opens a companion window that, for the atlas
slide currently open in the active viewer, shows two thumbnail filmstrips:

- **Bu vakanın diğer boyaları** — the same case's other stains (H&E plus any IHC / special
  stains), captioned by stain name.
- **Aynı kategoriden vakalar** — other cases from the same category, one representative thumbnail
  per case (its H&E stain if it has one, otherwise its first stain).

The window **auto-follows the active viewer** — switch slides, open a different one, or close it,
and both strips rebuild for whatever's now open, with no need to reopen the window. If the active
viewer isn't showing a cataloged atlas slide, it shows a hint instead of strips. A **Yenile**
button rebuilds on demand.

**Click a thumbnail to swap the active viewer to that slide.** Because
`QuPathViewer.setImageData` bypasses QuPath's own save prompt, the navigator checks first: if the
slide you're leaving has unsaved changes, you're asked to confirm before it's replaced.

The swap targets the **active** viewer. If you have a Case-Compare grid open, only the active panel
changes — use the navigator with a single viewer for the intended jump-to-related experience.

---

## Collections & favorites

Build a selection in the browser (right-click a slide → **Add to selection**, or the **Add to
selection** button), then:

- **Koleksiyonu kaydet…** writes the current selection to a small, shareable `.json` file — send
  it to a colleague, or keep it as your own case list. Refuses (with a status hint) if the
  selection is empty.
- **Koleksiyon yükle…** opens a `.json` collection and re-resolves each entry against the
  currently-loaded catalog, adding whatever matches into the selection basket. The status line
  reports how many slides loaded and how many are **no longer in the catalog** (e.g. renamed or
  removed since the file was saved) — that part is safely ignored rather than failing the whole
  load.
- Right-click a slide → **★ Favori (aç/kapat)** to mark or unmark it as a favorite. Favorited
  slides show a ★ prefix in the tree. Favorites persist automatically to
  `~/QuPath-atlas-collections/favorites.json`, independent of any saved collection file.
- **Favorileri yükle** adds every currently-catalogued favorite into the selection basket.

Collections are portable: the `.json` file only needs the slide's DZI URL plus a bit of display
metadata, so it resolves correctly even against a refreshed catalog — share it with a colleague
running the same extension.

---

## Requirements

- **QuPath 0.6 or newer** (built against the 0.6 API; QuPath 0.6 runs on Java 21).
- Internet access at runtime (slides stream from `images.patolojiatlasi.com`).

---

## Install

Two ways to install, both needing only **QuPath 0.6 or newer**. **Method A is recommended** — you
add the catalog once and QuPath installs the extension and offers future updates for you. Method B
is a one-time manual download if you'd rather not add a catalog.

### Method A — add the catalog to QuPath (recommended)

You add the catalog **once**; afterwards QuPath installs and updates the extension from it.

1. In QuPath, open **Extensions → Manage extensions** and click the **Manage extension catalogs**
   button in that window.
2. Click **Add**, paste this repository URL, and confirm:
   ```
   https://github.com/sbalci/patolojiatlasi-QuPath
   ```
   QuPath finds the `catalog.json` in the repository for you.
3. Open **Extensions → Manage extensions**. Under the catalog you just added you'll see
   **QuPath Patoloji Atlası extension** — click **Install**. QuPath downloads the matching
   release JAR for you (no manual file handling).
4. When prompted, **restart QuPath**. After it reopens, the extension lives under
   **Extensions → Patoloji Atlası** (start with **Slaytlara göz at…** to browse the slides).

**Updating later.** When a newer version is released, open **Extensions → Manage extensions** again
and click **Update** next to the extension. If the update doesn't seem to take effect, fully quit
and reopen QuPath — QuPath re-reads the catalog and loads the new JAR on the next launch.

### Method B — download the JAR from Releases (manual)

1. Go to the **[latest release](https://github.com/sbalci/patolojiatlasi-QuPath/releases/latest)**
   and download the attached `qupath-extension-atlas-<version>.jar` (under **Assets**).
2. Start QuPath 0.6+.
3. **Drag the `.jar` onto the QuPath window** and confirm when asked to install it. (Alternatively,
   copy it into QuPath's extensions directory: **Extensions → Installed extensions →
   open extensions directory**, drop the JAR there.)
4. **Restart QuPath** when prompted. The extension then appears under
   **Extensions → Patoloji Atlası → Slaytlara göz at…**.

> To update with Method B, download the newer JAR and repeat — replace the old JAR in the
> extensions directory (or just drag the new one on and let QuPath overwrite it).

---

## Build (optional)

Pre-built JARs are attached to every [GitHub release](https://github.com/sbalci/patolojiatlasi-QuPath/releases),
so most users never need to build. To build from source (JDK 21 required):

```bash
./gradlew build          # macOS / Linux
gradlew.bat build        # Windows
```

The extension jar is written to `build/libs/qupath-extension-atlas-<version>.jar`.
QuPath's own APIs are resolved from the SciJava Maven repository at build time, so an internet
connection is needed for the first build.

---

## Notes & limitations

- **Pixel-size calibration is now usually automatic.** The `.dzi` descriptor itself carries no
  microns-per-pixel, but `vips dzsave` writes a **`vips-properties.xml` sidecar inside the
  `<name>_files/` directory**, and that sidecar keeps the scanner's real calibration
  (`openslide.mpp-x`, `aperio.MPP`, `xres`, plus `aperio.AppMag` and `ScannerType`). The extension
  reads it on open — over HTTP for atlas slides and from disk for local ones — so most slides now
  open **already calibrated**, with QuPath's scale bar working and measurements in µm. Verified
  against `lymphocytic-gastritis/HE`: `aperio.MPP = 0.263018` on a GT450 DX at 40×.

  Precedence, highest first: (1) an explicit `…/HE.dzi?mpp=0.25` in the URL; (2) a per-image
  `"mpp"` or catalog-wide `"defaultMpp"` in the catalog; (3) the `vips-properties.xml` sidecar;
  (4) nothing — the slide opens uncalibrated, as before. A wrong calibration is never guessed:
  if no source supplies one, none is applied.

  Note `xres` is pixels per **millimetre**, so µm/px is `1000 / xres`. Because vips computes it
  for the image it actually wrote, it stays correct even for a slide that was downsampled on
  export — no per-case export ratio has to be recovered.

  **In-app helper, for the slides that still need it:** **Patoloji Atlası → *Piksel boyutu ayarla…***
  shows whether the open image is calibrated, computes `mpp_export = mpp_original × (width_original / width_export)` from the scanner
  preset and the export ratio (the formula in [docs/pixel-size-mpp.md](docs/pixel-size-mpp.md)), and
  then either applies it **for the session** or builds the durable `?mpp=` URL — the two are labelled
  separately because only the URL survives a reopen.

  This matters more than a missing scale bar. An uncalibrated image still reports
  `getAveragedPixelSize() == 1.0`, and µm-based tools that read it without first checking
  `hasPixelSizeMicrons()` silently treat one pixel as one micron. The WSInfer extension is a verified
  example: it computes `downsample = spacing_um_px / getAveragedPixelSize()`, so a model trained at
  0.5 µm/px runs at roughly twice the intended magnification and the run completes with no error.
  Cell detection fails differently again (it checks, and returns `NaN`). Calibrate before analysing.
- **Image type is set on open when recognised.** H&E → *Brightfield (H&E)* and a known
  special/histochemical stain → *Brightfield (other)*, so color deconvolution works without setting
  it by hand. Any other stain (including IHC markers) is left **unset** — the extension only assigns
  a type it is confident about and never guesses IHC/DAB; set those in the Image tab.
- **Streaming, not downloaded.** Tiles are fetched on demand into QuPath's tile cache; a live
  connection is needed while panning into new regions.
- **Category coverage depends on the list metadata.** Images are grouped from the `speciality`
  and `organEN` fields, falling back to the title/slug. Entries whose list record has none of
  these (currently a fair number, many with blank titles) land under **Uncategorized** — filling
  in `organEN`/`titleEN` in `list.yaml` will automatically improve grouping on the next refresh.
- **Respecting the source.** The images belong to patolojiatlasi.com; this tool is for viewing
  and study. Avoid bulk-downloading the tile pyramids.

---

## How it works (for developers)

| Piece | File |
|-------|------|
| DZI image reader (`AbstractTileableImageServer`) | `dzi/DziImageServer.java` |
| Registers `.dzi` URLs with QuPath | `dzi/DziImageServerBuilder.java` + `META-INF/services/qupath.lib.images.servers.ImageServerBuilder` |
| Catalogue (bundled snapshot + live `list.yaml`) | `AtlasCatalog.java`, `AtlasCase.java`, `catalog.json` |
| Browser window | `AtlasBrowser.java` |
| Bench-side reference (second viewer + magnification match + control window) | `BenchReference.java` |
| Reference picker dialog | `ReferencePickerDialog.java` |
| Coverage & QC matrix (pure) + best-effort DZI link check | `CoverageStats.java`, `LinkCheck.java` |
| Coverage & QC dashboard | `CoverageDashboard.java` |
| Case-stain compare (multi-viewer grid) | `CaseCompare.java` |
| Related-content list building (pure) + navigator window | `RelatedContent.java`, `RelatedContentNavigator.java` |
| Menu entry point | `AtlasExtension.java` |

**Catalogue source.** The atlas maintains `lists/list.yaml`, one record per stain, with fields
`reponame`, `stainname`, `titleEN/TR`, `organEN`, `speciality`, `type`, `url` and `screenshot`.
The DZI URL is derived from `url` by swapping `.html → .dzi`; the viewer page is the `.html`.
`AtlasCatalog` reads the bundled JSON snapshot instantly and can re-fetch and parse the live YAML
(a small purpose-built parser, no extra dependencies) via **Refresh list**. Records are deduped by
`reponame/stain`, preferring `published`.

**DZI tiling.** The `.dzi` descriptor gives full size, `TileSize` (254 here), `Overlap` (1) and
tile `Format` (jpeg). QuPath resolution level *i* (downsample 2^*i*) maps to DZI level
`maxLevel − i`; tiles live at `<base>_files/<level>/<col>_<row>.<format>`, and the 1-pixel overlap
on interior tiles is cropped so each tile lands exactly on QuPath's grid.

### Regenerating the bundled snapshot

`src/main/resources/catalog.json` is a snapshot of `list.yaml` (deduped). To refresh it, re-export
from the current `list.yaml`. The live **Refresh list** button always overrides it at runtime.

**Optional calibration fields.** Each case object may carry a numeric `"mpp"` (microns per pixel),
and the catalog root may carry a `"defaultMpp"` applied to any case without its own `"mpp"`. When
present these are applied automatically on open (see *Notes & limitations*). Omit them to leave
slides uncalibrated — only add real values (a wrong pixel size makes every measurement wrong).

```jsonc
{
  "defaultMpp": 0.25,          // optional; applied to cases with no "mpp"
  "cases": [
    { "reponame": "…", "image": "HE", "dzi": "…/HE.dzi", "mpp": 0.2456 /* optional per-image */ }
  ]
}
```

> **Two files named `catalog.json` — don't confuse them.** The one at
> `src/main/resources/catalog.json` is the bundled **image list** described above (it ships inside
> the JAR). The one at the **repo root** (`catalog.json`) is the **QuPath extension catalog** that
> the extension manager reads (Method A above) — it lists the extension's releases, not images.

---

## Releasing a new version

1. Bump `version` in [`build.gradle`](build.gradle) (and `version` / `date-released` in
   [`CITATION.cff`](CITATION.cff)).
2. Prepend a new release entry to the root [`catalog.json`](catalog.json) — copy the newest block,
   set `name` to `vX.Y.Z`, and point `main_url` at the matching release asset
   (`.../releases/download/vX.Y.Z/qupath-extension-atlas-X.Y.Z.jar`). Keep older entries so prior
   versions stay installable. Use `vX.Y.Z` or `vX.Y.Z-rcN` only — QuPath silently drops other
   suffixes.
3. Commit, then tag and push:
   ```bash
   git tag vX.Y.Z
   git push origin master
   git push origin vX.Y.Z
   ```
   The [Release workflow](.github/workflows/release.yml) builds the JAR and publishes a GitHub
   release with it attached. `-rc`/`-alpha`/`-beta` tags are marked as pre-releases, so only a
   clean `vX.Y.Z` becomes the "Latest" that the catalog's install URL resolves to.

---

## Focus heatmap

**Extensions → Araştırma → Odak ısı haritası** adds a dwell/attention heatmap that records where you
look on a slide. This lives in the **"Araştırma"** menu (a top-level sibling of "Patoloji Atlası" in
Extensions), together with image rotation and the "flag any project" action below — these tools are
atlas-independent and work on **any** open slide, not just ones opened from the atlas catalogue.
While tracking is on, the active viewer's visible region is sampled a few times a second and
accumulated into a per-slide grid shown as a translucent overlay — focused high-magnification viewing
heats an area far faster than a zoomed-out browse, so the map doubles as a *"did I review the whole
slide?"* check and as a way to study where readers focus.

Menu items:

- **Slayt üzerinde göster (ısı katmanı)** — toggle the translucent heatmap overlay on the active viewer.
- **Ayrı pencerede göster** — toggle a separate floating window showing the same heatmap.
- **Temizle** — reset the current slide's map.
- **Kaydet…** — save the current map now to a folder you pick.
- **Araştırmaya katkıda bulun…** — save an **anonymised** contribution (no user name; a random
  session id + stable slide key + date) under `~/QuPath-atlas-focus-maps/contributions/`, for the
  planned per-slide *crowd attention map*. **Uploading is disabled** until the atlas website has a
  receiver — until then the file is only written locally and can be shared manually.
- **Oturumdan sonra sakla (kalıcı)** — when **off** (default), maps live only for the session and
  are discarded; when **on**, each slide's map is auto-saved (on slide change, close, or stopping) to
  `~/QuPath-atlas-focus-maps/` so it can be analysed later.
- **Gezinme kaydı (araştırma) — sessizce kaydeder, ısı haritası gösterilmez** — the blinded-recording
  toggle; see *Blinded research recording* below.

Each saved map is a `<slide>__<user>__<timestamp>.json` (plus a `.png` preview). The JSON carries the
slide name/URI, the user (OS login), image and grid dimensions, sample count, and the row-major
`grid` of dwell values — enough to aggregate focus across readers offline. The plan for pooling
contributions into a website overlay is in [docs/focus-aggregation-plan.md](docs/focus-aggregation-plan.md).

### Blinded research recording

For studies that need real, unbiased dwell-time data — where seeing a live heatmap of your own
viewing could change how you look — the same focus tracker has a **blinded** mode: it silently
records which regions of the slide you looked at and for how long, with **no overlay, no window,
and no on-screen indication of any kind** while it's active. It can't be toggled visible; the
**Slayt üzerinde göster (ısı katmanı)** / **Ayrı pencerede göster** / **Temizle** / **Kaydet…** /
**Araştırmaya katkıda bulun…** menu items are all disabled for the duration, so a session can't
accidentally surface a heatmap or leak one to a file.

You can turn it on for a single session from **Extensions → Araştırma → Odak ısı haritası →
Gezinme kaydı (araştırma)**, or make it the default for an entire study. There are two ways to do
that:

- **Building a project from the atlas browser:** check **"Araştırma projesi — gezinme kaydı
  (blinded)"** in the *Create project* dialog.
- **Any other project — local slides, a server/PACS project, or one you already have open:**
  **Extensions → Araştırma → Mevcut projeyi araştırma projesi yap (gezinme kaydı)…** flags the
  **currently open project** in one click, no atlas involvement required. This is the same sidecar
  mechanism, so it's how a researcher sets up a double-blind spatial/temporal/directional viewing
  study on their own SVS files.

Either way, this writes a small `atlas-research.json` sidecar next to the project's `.qpproj` file;
every time the project is opened afterwards, blinded recording starts automatically — after a
**one-time consent notice** explaining that anonymised viewing data (regions viewed + dwell time,
no identity) is being recorded for research. (The "flag current project" action asks for that same
consent immediately, since you're opting in right there, and starts recording at once rather than
waiting for the next reopen.) Declining leaves recording off and the notice reappears next time the
project opens; accepting is remembered so later sessions start recording immediately, no re-prompt.

**Where the data goes.** When a project is open, every blinded write for that session goes into
`<project>/atlas-focus/` (captured once when recording starts, so a later project switch can't
misattribute a still-finishing session); with no project open it falls back to
`~/QuPath-atlas-focus-maps/contributions/`. While recording, the current slide's map is
checkpointed to a `session-<id>__<slide-start>.partial.json` file roughly every **30 seconds**, so a crash or
force-quit loses at most that much data — not the whole session. Switching slides or stopping
promotes the checkpoint into a final per-slide JSON fragment and removes that `.partial.json` only
after the final write succeeds. A failed final write leaves the checkpoint for recovery.
Closing or switching away from the project stops recording, writes the last slide's fragment, and
bundles every fragment from the session into a single
`atlas-focus_<timestamp>_<session>.zip` in the project folder (or the fallback dir) — that one zip
is what you hand to the study coordinator. Every artifact in this pipeline (checkpoint, fragment,
zip) is JSON-only and anonymised: no PNG, no username, ever.

**Running a study?** See **[SHARING.md](SHARING.md)** for the end-to-end guide to preparing a
blinded-research project, packaging it (with the extension) for researchers, the consent /
observer-effect tradeoff, and getting the data back — and **[analysis/](analysis/README.md)** for
the Python/R analysis toolkits.

### Pathology-CoT demo recording

Blinded recording answers "how does an unaware reader actually navigate?". The **authoring
recorder** answers the opposite question — "how would you *show* someone your reasoning on this
slide?" — and turns the answer into Pathology-CoT training data.

**Extensions → Araştırma → Pathology-CoT → CoT demo kaydı — başlat / durdur**
(<kbd>Shortcut</kbd>+<kbd>Shift</kbd>+<kbd>G</kbd>). A short notice explains what is recorded, then
a red **KAYIT** indicator appears in the top-left of the viewer with the elapsed time and point
count. Navigate the slide the way you would talk a trainee through it. Press the shortcut again and
the draft is built immediately — each inspect/peek you made becomes a stop with its viewport and
highlight box, ready for you to type the "why I looked here / what I saw" rationale in the tour
author.

This is the deliberate counterpart to blinded recording, and the two differ in every respect that
matters:

| | Blinded research recording | CoT demo recording |
|---|---|---|
| Scope | whole project, every time it opens | one take, one slide |
| On screen | nothing, by design | **KAYIT** indicator |
| Who it describes | an **unaware** reader (naturalistic) | an **aware** author (demonstration) |
| Slide identity | anonymised hash only | the real slide URI (see below) |
| Where it lands | `<project>/atlas-focus/` | `~/QuPath-atlas-cot/<slide>__<timestamp>/` |

**The two can never run at once.** Starting either one while the other is recording is refused with
a message rather than silently taking over — an awareness cue during a blinded session would
compromise that study, and blinded recording starting mid-take would mix a demonstration into the
study cohort.

**Where the data goes, and why not in the project.** A take is written to
`~/QuPath-atlas-cot/<slide-slug>__<yyyyMMdd-HHmmss>/recording.json`, checkpointed every ~30 seconds
and flushed on quit, with schema `atlas-cot-authored/1`. That schema is a deliberately *new* family,
so the blinded analysis toolkits — which accept only `atlas-focus-contribution/…` — reject an
authored take automatically and demonstration data can never be scored as if it were naturalistic.
Unlike a blinded fragment, a take records the **real slide path** (the draft has to reopen the
slide), which is why it is kept outside the project folder: [SHARING.md](SHARING.md) asks study
participants to send their whole `atlas-focus/` folder, and nothing authored should ever travel with
it.

Design notes, verified facts and what is deliberately not built yet are in
[docs/superpowers/2026-10-11-cot-authoring-recorder.md](docs/superpowers/2026-10-11-cot-authoring-recorder.md).

---

## Coverage & QC dashboard

**Extensions → Patoloji Atlası → Katalog kapsamı ve QC…** opens a read-only **category x stain**
matrix computed from the bundled catalogue snapshot — for every category, how many slides and
distinct cases fall into each of the four stain buckets (H&E / IHC / special stain / other), plus
per-category **published%** and **mpp-known%** (pixel-size calibration coverage). A bold TOTAL
strip under the table sums the whole catalogue.

- **Bağlantıları denetle** — an opt-in, best-effort reachability check of every distinct DZI URL in
  the catalogue (a `HEAD` request per URL, run off the UI thread with a progress bar). Any
  unreachable slide is listed by title and URL underneath — nothing is checked automatically, since
  this makes a batch of network calls.
- **Drill down.** Double-click a category row to seed the project builder (the same dialog the
  browser's selection basket uses) with every case in that category, ready to review and turn into
  a project.
- **Export.** Copy or save the matrix as **CSV** or **Markdown** — handy for pasting a
  data-availability statement or tracking catalogue gaps over time.

The classification (which stain bucket a slide falls into) is keyword-based, so the **Diğer**
("other") / **Uncategorized** buckets are honest catch-alls rather than a guarantee of correctness
— see `stainBucket()`/`normalizeCategory()` if you need to extend the keyword lists.

---

## Provenance & citation

Beyond citing the extension itself (see **Citation** below), the atlas menu can generate
ready-to-use citations and export files for the slides you actually used — image + extension +
QuPath references together, so a figure or methods section always carries full provenance.

- **Cite a slide.** Right-click a case in **Slaytlara göz at…** and choose **Bu slaytı alıntıla…**,
  or use **Extensions → Patoloji Atlası → Atıf → Açık slaytı alıntıla…** with the slide open in the
  active viewer. Produces BibTeX / RIS / plain-text citations for the atlas image, this extension,
  and QuPath (Bankhead et al. 2017), with copy-to-clipboard and save-to-file actions.
- **Export a cohort manifest.** In the project-builder dialog (from the browser's selection
  basket), click **Künye / manifest dışa aktar…** and pick a folder — writes `atlas-manifest.csv`,
  `atlas-manifest.md`, and `atlas-methods.txt` for every slide in the current selection. This does
  **not** create a project; it only records provenance for the slides you've gathered.
- **Cite a region.** Select an annotation on an open atlas slide, then use
  **Extensions → Patoloji Atlası → Atıf → Bu bölgeyi alıntıla…**. Produces a figure-citation card —
  the slide citation, the viewport framing (downsample + center), an editable caption, and the
  region's geometry as GeoJSON — with the same copy/save actions.

All three add a best-effort catalogue commit SHA (from a lightweight, unauthenticated GitHub API
call) and this extension's version to the exported provenance, without blocking the UI while that
network lookup runs.

---

## Citation

If you use this software, please cite it — GitHub renders a **"Cite this repository"** button from
[`CITATION.cff`](CITATION.cff). The archive is on Zenodo under a **concept DOI that always resolves
to the latest release** (cite this — it stays the same across versions):

**[10.5281/zenodo.21443833](https://doi.org/10.5281/zenodo.21443833)**

> Balcı, S. *QuPath Patoloji Atlası Extension (qupath-extension-atlas)* [Software]. Zenodo.
> https://doi.org/10.5281/zenodo.21443833

---

## License

MIT — see [LICENSE](LICENSE).
