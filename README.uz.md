<p align="center">
  <a href="https://milaagent.com"><img src="assets/readme/hero.png" alt="Mila Agent — o‘sayotgan jamoalar uchun ochiq kodli AI-agent" width="830"></a>
</p>

<h1 align="center">Mila Agent</h1>

<p align="center"><b>O‘sayotgan jamoalar uchun ochiq kodli AI-agent.</b><br>
Mila jamoa a’zosidek ishlaydi: ish chatida unga vazifa berasiz, u oxirigacha yetkazadi va muhim ishdan oldin so‘raydi.<br>
Vazifalarni taqsimlaydi, kimning navbati ekanini kuzatadi, rahbarga ertalabki reja va kechki yakunni beradi.</p>

<p align="center">
  <a href="#tez-boshlash"><b>▶ O‘zim o‘rnataman</b></a> &nbsp;·&nbsp;
  <a href="https://t.me/mila_gpt_bot?start=diag_site_uz"><b>Mila bilan gaplashish</b></a> &nbsp;·&nbsp;
  <a href="https://milaagent.com"><b>milaagent.com</b></a>
</p>

<p align="center">
  <a href="#tez-boshlash"><b>O‘rnatish</b></a> ·
  <a href="docs/THREAT-MODEL.md"><b>Tahdid modeli</b></a> ·
  <a href="docs/README.md"><b>Hujjatlar</b></a> ·
  <a href="https://github.com/shakhruz/mila-agent/discussions"><b>Hamjamiyat</b></a> ·
  <a href="https://milaagent.com">milaagent.com</a>
</p>

<p align="center">
  <a href="https://github.com/shakhruz/mila-agent/tags"><img src="https://img.shields.io/github/v/tag/shakhruz/mila-agent?sort=semver&label=version" alt="Latest version"></a>
  <a href="https://github.com/shakhruz/mila-agent/actions/workflows/tests.yml"><img src="https://github.com/shakhruz/mila-agent/actions/workflows/tests.yml/badge.svg" alt="tests"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue" alt="Apache-2.0"></a>
</p>

<p align="center"><a href="README.md">English</a> · <a href="README.zh-CN.md">中文</a> · <a href="README.ru.md">Русский</a> · <b>Oʻzbekcha</b></p>

---

## Nega o‘sayotgan jamoalarga

Jamoa o‘sganda hamma narsa baribir rahbar orqali o‘tadi: savollar, kelishuvlar, «tez ko‘rib bering», yangi odamni ishga kiritish. Mila bu ishning raqamli qismini o‘z zimmasiga oladi.

## Bugun nima ishlaydi

- **Hammuassislar.** Biznesning bir nechta egasi bo‘lishi mumkin; kelishuv kartochkasi hammasiga boradi, birinchi bosgan hal qiladi.
- **Guruh chatidagi jamoa.** Rahbar odamlarni Telegram id bo‘yicha qo‘shadi; rejim har bir chat uchun belgilanadi — Mila chatni olib boradi, eslatilganda javob beradi yoki faqat kuzatadi. Begonalarga — ko‘pi bilan asboblarsiz alohida yo‘lakdan qisqa javob.
- **Aniq matnga kelishuv.** Sizning nomingizdan ketadigan yoki pul sarflaydigan har bir narsa shu matnga bitta «ha» bosishni kutadi; har bir qadam kelishuvlar jurnalida.
- **Va’dalar jurnali.** Har bir vazifa va va’da dalili bilan yoziladi; «bajarildi» — faqat isbot bilan.
- **Rahbarning kun pulti.** Ertalabki reja, kim kimni kutyapti, kechki yakun — rahbarning shaxsiy chatida.
- **O‘z serveringizda.** Docker obrazi: sessiya, kalitlar va Telegram qabul qiluvchisi — alohida foydalanuvchilar ostida ([izolyatsiya](docs/ISOLATION.md)); kod Apache-2.0 ostida.
- **Qoidalar bo‘yicha Claude.** Bitta Claude obunasiga kirish bitta odamga tegishli ([xavfsizlik](SECURITY.md)); jamoa uchun — o‘z Anthropic API kalitingiz.

## Ikki tahrir

- **Mila Agent** — ochiq yadro, Apache-2.0, shu yerda. Ochiq yadroda har bir jamoa uchun bo‘ladi (hozir ishlaydigani — «Bugun nima ishlaydi» bo‘limida, har bir qismning holati — rejada): Umumiy ko‘rinish (raqamlar, maqsadlar,
  jamoa) · Jurnal (kim, nima, qachon, dalil bilan) · Qarorlar (variantli savollar, bir bosishda «ha») · Topshiriqlar va
  nazorat · Mijozlar (kartochkalar, voronka, to‘lovlar — asosiy) · Hafta hisobotlari · Jamoa va huquqlar · Mila bilan chat
  va jarayonlarni ishga tushirish (harakatlar — chatdagi tugmalar, shakllarsiz).
- **Mila Enterprise** — kompaniyalar uchun buyurtma asosida: buxgalteriya, ombor, loyihalar, soha modullari, tashqi CRM
  va hisob tizimlari bilan bog‘lanish, SSO, mijoz ishiga mos modullar va joriy etishning o‘zi.

## Reja

Yadro modullari tartibi CTO bilan kelishilgan. Bugungi holat:

1. **Jamoa xotirasi** — har bir chat uchun kontekst va kartochka, tarixni kartochkaga siqish, har kimning seyfi — *ishlanmoqda*
2. **Chat bo‘yicha xarajat hisobi** — har bir yurish: chat, model, tokenlar, narx — *ishlanmoqda*
3. **Yagona kirish va veb-chat** — ilova va veb-chat uchun bitta hisob — *ishlanmoqda*
4. **Qarorlar** — variantli savollar, bir bosishda «ha» — *bugun ishlaydi* Telegramda; panel ko‘rinishi — keyingisi
5. **Topshiriqlar** — ijrochi (odam yoki AI-agent), muddat va holat bilan — *qisman bugun*; ijrochilar — keyingisi
6. **Jurnal** — kim nima qildi, dalil bilan — *qisman bugun*; yagona ko‘rinish — keyingisi
7. **Mijozlar** — kartochkalar, voronka, to‘lovlar — *keyingisi*
8. **Umumiy ko‘rinish va hisobotlar** — *qisman bugun* (kun pulti); qolgani — keyingisi
9. **Jamoa va huquqlar** — ega, administrator, a’zo, kuzatuvchi — *keyingisi*
10. **Yangi a’zoni ishga kiritish** — taklif, rol, tanishuv, chek-list — *keyingisi*

Keyinroq: kompyuter ilovasi — bir bosishda ishga tushirish va kirish.

## Mijozingiz tilida gapiradi

Qutidan 3 ta til — **inglizcha, ruscha, o‘zbekcha**; o‘zingiznikini bitta fayl bilan qo‘shasiz. Mila mijoz qaysi tilda yozsa, o‘sha tilda javob beradi.

## Tez boshlash

≈ 5 daqiqa. Kerak: Claude Code (Claude obunasi bilan), [Bun](https://bun.sh), `@BotFather`dan bot tokeni.

```sh
curl -fsSL https://github.com/shakhruz/mila-agent/releases/latest/download/get.sh | bash
```

Buyruq Claude Code, Bun va git’ni tekshiradi, to‘plamni `~/mila` ga yuklaydi va Telegram plaginini `mila-telegram` o‘rnatadi.

Keyin `mila` ni ishga tushiring: Mila tug‘ilmaguncha u kompyuteringizda tug‘ilish sahifasini ochadi (xuddi shu sahifa — `mila birth`): Telegram’da botini bir bosishda yaratib, tug‘ilish kodini qo‘yasiz (bot ota-bot orqali yaratiladi, shuning uchun uning tokeni bir marta bizning serverimizdan o‘tadi; o‘z BotFather tokeningiz ham mos va faqat sizda qoladi), Claude’ga kirasiz, juftlash uchun botingizni ochasiz — sahifa uning guvohnomasini ko‘rsatadi. Sahifa faqat `127.0.0.1` da, bir martalik manzilda ishlaydi va ish tugagach o‘zi yopiladi. `mila onboard` xuddi shuni terminalda bajarish yo‘li bo‘lib qoladi. Uch qadam, har biri tekshiriladi:

```sh
mila onboard
```

1. **Bot tokeni** — yashirin kiritasiz, Telegram tasdiqlaydi, 600 huquqli faylga yoziladi.
2. **Claude** — kirmagan bo‘lsangiz, Anthropic’ning o‘z kirish sahifasi ochiladi; Mila uni ko‘rmaydi.
3. **Juftlash** — 6 belgili kod olasiz va uni botingizga yuborasiz; siz — egasiz (allowlist va `OWNER_ID`).

Keyin — `mila`. Tug‘ilgandan keyin Mila o‘zi, fonda ishlaydi: terminal oynasini yopsangiz bo‘ladi. Kompyuter qayta yoqilgach, u siz tizimga qayta kirganingizda ishga tushadi. Linux-serverda u kirishsiz ham ishlashi uchun: `loginctl enable-linger <ism>`. To‘xtatish — `mila stop`. `mila onboard --check` hech narsani o‘zgartirmasdan uch qadamni ko‘rsatadi. Bot jim bo‘lsa — `mila doctor`.

**Milaga nima kerak.** Telegram bot: Mila Telegram’da yashaydi — shaxsiy xabarlar, guruhlar va sizning ochiq botingiz. Claude Code va o‘z Claude obunangiz yoki API kalitingiz: Mila Claude bilan yaratilgan. O‘chmaydigan kompyuter yoki server: Mila u ishlab turganda ishlaydi. macOS va Linux; Windows’da — WSL orqali. Claude Code’dagi kanallar — yangilik, shuning uchun ishga tushirgich hozircha ularni ishlab chiqish bayrog‘i bilan yoqadi.

## Claude — Anthropic qoidalari bo‘yicha

- Mila oddiy, o‘zgartirilmagan Claude Code’da ishlaydi — Anthropic chiqargan holida.
- Siz o‘zingiz, faqat Anthropic sahifasida kirasiz: o‘z Claude rejangiz yoki o‘z Anthropic API kalitingiz bilan. Mila kirish ma’lumotlari va tokenni nusxalamaydi va saqlamaydi; OAuth-tokenni o‘zingiz ham hech qayerga nusxalamang.
- Rejangiz — o‘zingiz uchun. Botingizga yozgan mijoz va mehmonlarga faqat API kalit orqali, kalit egasi hisobidan javob berish mumkin. Bu versiyada bot begonalarga shaxsiy yozishmada hozircha javob bermaydi.
- Milani sizga sozlab beradigan hamkor sizni o‘z obunasida yuritmaydi, Claude uchun to‘lamaydi, uni qayta sotmaydi va kirish ma’lumotlarini yig‘maydi.

Manba: [Claude Code — legal and compliance](https://code.claude.com/docs/en/legal-and-compliance).

## Hamjamiyat

<!-- Discord: badge + invite link go here when the invite is ready -->
Savollar, g‘oyalar, Milangiz nima qilayotganini ko‘rsating: [GitHub Discussions](https://github.com/shakhruz/mila-agent/discussions). Xatolar — [Issues](https://github.com/shakhruz/mila-agent/issues).

To‘liq ma’lumot — [English README](README.md), [docs/README.md](docs/README.md) va [docs/REFERENCE.md](docs/REFERENCE.md).

Mila Agentni MILAGPT yaratadi — [milagpt.io](https://milagpt.io)
