<p align="center">
  <a href="https://milaagent.com"><img src="assets/readme/hero.png" alt="Mila Agent — ösayotgan jamoalar uçun oçiq kodli AI-agent" width="830"></a>
</p>

<h1 align="center">Mila Agent</h1>

<p align="center"><b>Ösayotgan jamoalar uçun oçiq kodli AI-agent.</b><br>
Mila jamoa a’zosidek işlaydi: iş çatida unga vazifa berasiz, u oxirigaça yetkazadi va muhim işdan oldin söraydi.<br>
Vazifalarni taqsimlaydi, kimning navbati ekanini kuzatadi, rahbarga ertalabki reja va keçki yakunni beradi.</p>

<p align="center">
  <a href="#tez-boshlash"><b>▶ Özim örnataman</b></a> &nbsp;·&nbsp;
  <a href="https://t.me/mila_gpt_bot?start=diag_site_uz"><b>Mila bilan gaplaşiş</b></a> &nbsp;·&nbsp;
  <a href="https://milaagent.com"><b>milaagent.com</b></a>
</p>

<p align="center">
  <a href="docs/THREAT-MODEL.md">Tahdid modeli</a> ·
  <a href="docs/README.md">Hujjatlar</a> ·
  <a href="https://github.com/shakhruz/mila-agent/discussions">Hamjamiyat</a>
</p>

<p align="center">
  <a href="https://github.com/shakhruz/mila-agent/tags"><img src="https://img.shields.io/github/v/tag/shakhruz/mila-agent?sort=semver&label=version" alt="Latest version"></a>
  <a href="https://github.com/shakhruz/mila-agent/actions/workflows/tests.yml"><img src="https://github.com/shakhruz/mila-agent/actions/workflows/tests.yml/badge.svg" alt="tests"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue" alt="Apaçe-2.0"></a>
</p>

<p align="center"><a href="README.md">English</a> · <a href="README.zh-CN.md">中文</a> · <a href="README.ru.md">Русский</a> · <b>Özbekça</b></p>

---

## Nega ösayotgan jamoalarga

Jamoa ösganda hamma narsa baribir rahbar orqali ötadi: savollar, kelişuvlar, «tez körib bering», yangi odamni işga kiritiş. Mila bu işning raqamli qismini öz zimmasiga oladi.

## Bugun nima işlaydi

- **Hammuassislar.** Biznesning bir neçta egasi bölişi mumkin; kelişuv kartoçkasi hammasiga boradi, birinçi bosgan hal qiladi.
- **Guruh çatidagi jamoa.** Rahbar odamlarni Telegram id böyiça qöşadi; rejim har bir çat uçun belgilanadi — Mila çatni olib boradi, eslatilganda javob beradi yoki faqat kuzatadi. Guruhdagi begonaga — köpi bilan asboblarsiz alohida yölakdan qisqa javob; bot şaxsiy çatida begonalarga hozirça javob berilmaydi.
- **Aniq matnga kelişuv.** Ommaviy xabar yoki pullik generatsiyadan oldin Mila aynan şu matnga bitta «ha» bosişni söraydi. Kompyuterga örnatilganda bu könikma qoidasi. Mila Agent konteynerida kartani alohida jarayon çizadi: u faqat sizning bosişingizni qabul qiladi va jurnal yuritadi. Pullik generatsiyalar uçun u yerda doimiy ruxsat oçiş mumkin: 7 kungaça va kuniga $10 gaça. Töliq kod qulfi hozirça ikkalasida ham yöq (#9). Siz ulagan çatlardagi oddiy javoblar sörovsiz ketadi.
- **Va’dalar jurnali.** Har bir vazifa va va’da dalili bilan yoziladi; «bajarildi» — faqat isbot bilan.
- **Rahbarning kun pulti.** Ertalabki reja, kim kimni kutyapti, keçki yakun — rahbarning şaxsiy çatida.
- **Tiklaşni özi maşq qiladigan nusxa.** Har keça `mila backup` boşqa yöl bilan tiklab bölmaydigan narsalarni saqlaydi; yakşanba kunlari nusxa vaqtinçalik uyga haqiqatan yoyiladi, boşqa keçalari — yengil tekşiruv. `mila doctor` oxirgi töliq maşq qaçon ötganini bir qatorda aytadi. Yaşirilgan şaxsiy ma’lumotlar kaliti alohida nusxalanadi, heç qaçon arxiv yonida emas.
- **Xotirada şaxsiy ma’lumotlar yaşirilgan.** Telefon, karta raqamlari va şunga öxşaşlar belgi sifatida saqlanadi; kalit xotiradan alohida ([pd-vault](skills/pd-vault/)).
- **Bir neçta qurilmada bitta xotira — birinçi işlaydigan versiya.** Kartoçkalar — manbasi körsatilgan voqealar; `mila memory sync` ularni almaşadi, egasi istalgan kartoçkani yozadi va unutadi, xodim ustidan yozmaydi, yoniga qöşadi, `mila memory find` qidiradi.
- **Öz serveringizda.** Docker obrazi: sessiya, kalitlar va Telegram qabul qiluvçisi — alohida foydalanuvçilar ostida ([izolyatsiya](docs/ISOLATION.md)); kod Apache-2.0 ostida.
- **Qoidalar böyiça Claude.** Bitta Claude obunasiga kiriş bitta odamga tegişli ([xavfsizlik](SECURITY.md)); jamoa uçun — öz Anthropic API kalitingiz.

## Ikki tahrir

- **Mila Agent** — oçiq yadro, Apache-2.0, şu yerda. Oçiq yadroda har bir jamoa uçun böladi (hozir işlaydigani — «Bugun nima işlaydi» bölimida, har bir qismning holati — rejada): Umumiy köriniş (raqamlar, maqsadlar,
  jamoa) · Jurnal (kim, nima, qaçon, dalil bilan) · Qarorlar (variantli savollar, bir bosişda «ha») · Topşiriqlar va
  nazorat · Mijozlar (kartoçkalar, voronka, tölovlar — asosiy) · Hafta hisobotlari · Jamoa va huquqlar · Mila bilan çat
  va jarayonlarni işga tuşiriş (harakatlar — çatdagi tugmalar, şakllarsiz).
- **Mila Enterprise** — kompaniyalar uçun buyurtma asosida: buxgalteriya, ombor, loyihalar, soha modullari, taşqi CRM
  va hisob tizimlari bilan boğlaniş, SSO, mijoz işiga mos modullar va joriy etişning özi.

## Reja

Yadro modullari tartibi CTO bilan kelişilgan. Bugungi holat:

1. **Jamoa xotirasi** — har bir çat uçun kontekst va kartoçka, tarixni kartoçkaga siqiş, har kimning seyfi — *işlanmoqda* (birinçi işlaydigan versiya: bir neçta qurilmada bitta xotira, v1.7.16)
2. **Çat böyiça xarajat hisobi** — har bir yuriş: çat, model, tokenlar, narx — *işlanmoqda*
3. **Yagona kiriş va veb-çat** — ilova va veb-çat uçun bitta hisob — *işlanmoqda*
4. **Qarorlar** — variantli savollar, bir bosişda «ha» — *bugun işlaydi* Telegramda; panel körinişi — keyingisi
5. **Topşiriqlar** — ijroçi (odam yoki AI-agent), muddat va holat bilan — *qisman bugun*; ijroçilar — keyingisi
6. **Jurnal** — kim nima qildi, dalil bilan — *qisman bugun*; yagona köriniş — keyingisi
7. **Mijozlar** — kartoçkalar, voronka, tölovlar — *keyingisi*
8. **Umumiy köriniş va hisobotlar** — *qisman bugun* (kun pulti); qolgani — keyingisi
9. **Jamoa va huquqlar** — ega, administrator, a’zo, kuzatuvçi — *keyingisi*
10. **Yangi a’zoni işga kiritiş** — taklif, rol, tanişuv, çek-list — *keyingisi*

Keyinroq: kompyuter ilovasi — bir bosişda işga tuşiriş va kiriş.

## Mijozingiz tilida gapiradi

Qutidan 3 ta til — **inglizça, rusça, özbekça**; özingiznikini bitta fayl bilan qöşasiz. Mila mijoz qaysi tilda yozsa, öşa tilda javob beradi.

<a id="tez-boshlash"></a>

## Tez boşlaş

≈ 5 daqiqa. Kerak: Claude Code (Claude obunasi yoki API kaliti bilan), [Bun](https://bun.sh), git. Bot tokeni şart emas — bot tuğiliş sahifasida bir bosişda yaratiladi.

```sh
curl -fsSL https://github.com/shakhruz/mila-agent/releases/latest/download/get.sh | bash
```

Buyruq Claude Code, Bun va git’ni tekşiradi, töplamni `~/mila` ga yuklaydi va Telegram plaginini `mila-telegram` örnatadi.

Keyin `mila` ni işga tuşiring: Mila tuğilmagunça u kompyuteringizda tuğiliş sahifasini oçadi (xuddi şu sahifa — `mila birth`): Telegram’da botini bir bosişda yaratib, tuğiliş kodini qöyasiz (bot ota-bot orqali yaratiladi, şuning uçun uning tokeni bir marta bizning serverimizdan ötadi; öz BotFather tokeningiz ham mos va faqat sizda qoladi), Claude’ga kirasiz, juftlaş uçun botingizni oçasiz — sahifa uning guvohnomasini körsatadi. Sahifa faqat `127.0.0.1` da, bir martalik manzilda işlaydi va iş tugagaç özi yopiladi. `mila onboard` xuddi şuni terminalda bajariş yöli bölib qoladi. Uç qadam, har biri tekşiriladi:

```sh
mila onboard
```

1. **Bot tokeni** — yaşirin kiritasiz, Telegram tasdiqlaydi, 600 huquqli faylga yoziladi.
2. **Claude** — kirmagan bölsangiz, Anthropic’ning öz kiriş sahifasi oçiladi; Mila uni körmaydi.
3. **Juftlaş** — 6 belgili kod olasiz va uni botingizga yuborasiz; siz — egasiz (allowlist va `OWNER_ID`).

Keyin — `mila`. Tuğilgandan keyin Mila özi, fonda işlaydi: terminal oynasini yopsangiz böladi. Kompyuter qayta yoqilgaç, u siz tizimga qayta kirganingizda işga tuşadi. Linux-serverda u kirişsiz ham işlaşi uçun: `loginctl enable-linger <ism>`. Töxtatiş — `mila stop`. `mila onboard --check` heç narsani özgartirmasdan uç qadamni körsatadi. Bot jim bölsa — `mila doctor`.

**Milaga nima kerak.** Telegram bot: Mila Telegram’da yaşaydi — şaxsiy xabarlar, guruhlar va sizning oçiq botingiz. Claude Code va öz Claude obunangiz yoki API kalitingiz: Mila Claude bilan yaratilgan. Öçmaydigan kompyuter yoki server: Mila u işlab turganda işlaydi. macOS va Linux; Windows’da — WSL orqali. Claude Code’dagi kanallar — yangilik, şuning uçun işga tuşirgiç hozirça ularni işlab çiqiş bayroği bilan yoqadi.

## Claude — Anthropic qoidalari böyiça

- Mila oddiy, özgartirilmagan Claude Code’da işlaydi — Anthropic çiqargan holida.
- Siz özingiz, faqat Anthropic sahifasida kirasiz: öz Claude rejangiz yoki öz Anthropic API kalitingiz bilan. Mila kiriş ma’lumotlari va tokenni nusxalamaydi va saqlamaydi; OAuth-tokenni özingiz ham heç qayerga nusxalamang.
- Rejangiz — özingiz uçun. Botingizga yozgan mijoz va mehmonlarga faqat API kalit orqali, kalit egasi hisobidan javob beriş mumkin. Bu versiyada bot begonalarga şaxsiy yozişmada hozirça javob bermaydi.
- Milani sizga sozlab beradigan hamkor sizni öz obunasida yuritmaydi, Claude uçun tölamaydi, uni qayta sotmaydi va kiriş ma’lumotlarini yiğmaydi.

Manba: [Claude Code — legal and compliance](https://code.claude.com/docs/en/legal-and-compliance).

## Hamjamiyat

<!-- Discord: badge + invite link go here when the invite is ready -->
Savollar, ğoyalar, Milangiz nima qilayotganini körsating: [GitHub Discussions](https://github.com/shakhruz/mila-agent/discussions). Xatolar — [Issues](https://github.com/shakhruz/mila-agent/issues).

Töliq ma’lumot — [English README](README.md), [docs/README.md](docs/README.md) va [docs/REFERENCE.md](docs/REFERENCE.md).

Mila Agentni MILAGPT yaratadi — [milagpt.io](https://milagpt.io)
