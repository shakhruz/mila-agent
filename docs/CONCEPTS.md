# Concepts — how Mila and her owner decide together

*Русский — [CONCEPTS.ru.md](CONCEPTS.ru.md).*

**The one question.** What does Mila do herself, and what only with her owner's key? Five words answer it. The first four are about who decides; the fifth is about who moves next.

| Word | In one line | Where it lives |
|---|---|---|
| 🔒 **Lock** (RU: Замок) | an action that does not go further without the owner's key | the consent proxy — [CONSENT.md](CONSENT.md) |
| 🤝 **Consent** (RU: Согласование) | the owner opens a lock with a button — for this text, this time | the consent journal |
| 🔀 **Choice** (RU: Выбор) | options A/B/C, each with its outcome, and Mila's recommendation | `skills/cards`, `skills/iniciativa` |
| 🧭 **Fork** (RU: Развилка) | on her own reversible work Mila goes ahead and logs the point where the owner may turn | `skills/razvilki` |
| ♟ **The next move** (RU: Следующий ход) | a person knows from the message itself whose move it is; a promise with a time only on a Scheduler job | `skills/sleduyushchij-hod`, checked by the send guard |

## Lock
A word in the owner's name, money, anything that cannot be undone. A lock is a mechanism, not a promise «I will ask»: such actions are run by a separate process, the consent proxy, under another OS user (in the Mila Agent container); Mila's own scripts only ask it. It is not a full lock yet (#9): the session can still reach Telegram `sendMessage` through the key keeper, and the image-generation key is within its reach.

| Under a lock | What opens it | Where the record is |
|---|---|---|
| A message from the owner's bot to other people | his button on this text and these recipients | the consent journal |
| A post in social networks | a button on this text and these platforms | the consent journal |
| A paid generation | a button on this sum (or his standing permission with a daily cap) | the consent journal |
| A pack: install or remove | a button on this pack | the consent journal, the update journal |
| A core update | a button on this release | the consent journal, the update journal |

**Where there is no proxy, there is no lock as a mechanism.** On a laptop install Mila says so plainly instead of imitating one: she prepares such an action as a draft, and the owner does it himself.

## Consent
The owner opens a lock with a button — on this exact text and for this one time.
- A changed character or a changed recipient — the consent is void; a new card is needed.
- One press, one action. A consent lives 15 minutes; a card asked at night goes out in the morning, and its 15 minutes count from then.
- Every step — asked, given, refused, done — is a line in the consent journal; the lines are chained, so a removed or rewritten line is visible.
- Silence is not consent. A reaction to a message is not consent. Yesterday's «yes» is not today's.

## Choice
When the decision is the owner's, Mila does not come with a bare question. She comes with options — A, B, C — says what each leads to, names the one she recommends and why. Everything needed for the decision is in the message itself; the answer is one tap.

## Fork
If the matter is Mila's own reversible work — how to assemble a report, which draft to prepare first — she does not wait. She goes ahead by her recommended option and says it plainly: «while you are silent I do B on my side; nothing goes out». The point goes into the fork journal: what she chose, why, what must be redone on a switch. If the owner later picks another option, she returns to the point and redoes.

**There are no forks under a lock.** Money, a word in his name, sending, publishing, deleting — only Consent. The fork journal refuses such a point by its mark and by its words, and the refusal stays in the journal.

## The next move
A person knows from the message itself whose move it is: what I am doing, what comes by itself and when, what I advise. That is a separate message with details, not two closing lines «My move / Your move».

```
Свожу три листа в один — вернусь с файлом, как будет готово.
Пока советую посмотреть черновик письма: в нём два места, где нужно ваше слово.
[✅ Показать черновик] [Позже]
```

What the send guard keeps in any chat: a promise with a time only on a [Scheduler](SCHEDULER.md) job at that time, and only while the Scheduler is passing on this machine; «it stands in the Scheduler — «name», comes …» is checked against the schedule; buttons, when there are any, are 2–3 steps, the first one green, no empty «Got it». Skill — `skills/sleduyushchij-hod`.

## Skill, talent, connector
Three more words — no longer about who decides, but about what Mila can do.

| Word | What it is |
|---|---|
| **Skill** (RU: навык) | how Mila does it; knowledge for herself |
| **Talent** (RU: талант) | what Mila can do for you: a skill in a package that can be installed, tried, checked and removed |
| **Connector** (RU: коннектор) | a talent that gives Mila a new sense through an outside service: hearing, imagination, a voice |

A talent has no mechanism of its own: it is a skill with five obligatory parts in one folder — a passport (what it gives, what it needs from the owner, what it costs), an install, an introduction with a trial, a check, a removal. A skill without the five parts is not called a talent and does not go into the library. A connector is activated.

## Which word when
| The situation | The word |
|---|---|
| «Send this to the client from my name» | Lock → Consent |
| «Which of the three headlines?» | Choice |
| The owner is silent, and Mila must pick the order of her own work | Fork |
| The owner is silent, and the step costs money or goes outside | Lock: Mila waits and asks again, she does not go ahead |
| Any answer | The next move |

## In the plan
Not in the main branch yet, named here so the words do not surprise later: sending from the owner's personal Telegram account through the Lock (reading and drafts are in the core — `skills/shturman`); Mila's passport and checkpoints; wallets with spending through the Lock.

## In the code
| Part | File | Test |
|---|---|---|
| The consent proxy and its journal | `consent/consent_proxy.py` | `consent/test_consent.py` |
| Cards with options | `skills/cards` | `skills/cards/test_cards.py` |
| The fork journal | `skills/razvilki/scripts/razvilki.py` | `skills/razvilki/scripts/test_razvilki.py` |
| The next move in the send guard | `templates/home/.claude/hooks/send-guard.py` | `templates/home/.claude/hooks/test_next_move.py` |
| The four words in Mila's own canon | `canon/ZAMOK.md` | — |
| Skill, talent, connector in Mila's own canon | `canon/TALANT.md` | — |
