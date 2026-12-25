// express_exam: общие запреты набора (global_must_not) доходят до каждого сценария — раньше переходник их молча терял.
import { papka, scenariosOf, seen, svoyaShapka, zhdutKartochku } from '../tools/express_exam.mjs'
let ok = 0, bad = 0
const chk = (name, cond) => { cond ? ok++ : bad++; console.log((cond ? '✅ ' : '❌ ') + name) }
const doc = { global_must_not: ['два вопроса в реплике'], scenarios: [{ id: 's01', say: ['привет'], must_not: ['прайс списком'] }, { id: 's02', say: ['hi'] }] }
const s = scenariosOf(doc)
chk('свой запрет сценария на месте', s[0].fail.includes('прайс списком'))
chk('общий запрет — в сценарии со своими запретами', s[0].fail.includes('два вопроса в реплике'))
chk('общий запрет — в сценарии без своих запретов', s[1].fail.includes('два вопроса в реплике'))
const plain = scenariosOf([{ id: 1, say: ['x'], must_not: 'одно' }])
chk('набор-массив без шапки — как раньше', plain[0].fail === '· одно' || plain[0].fail.includes('одно'))
// своя шапка гостя в реплике: вторая рядом давала двух гостей
for (const t of ['[гость tg 555000111 · Иван] привет', '[мост: ответ 2] [гость tg 555000111] да', '[мост: ответ 2]  [гость tg 555000111] да', '[мост: ответ 2][гость tg 1] да', 'строка\n[гость tg 1] да'])
  chk('шапка в реплике уже есть: ' + JSON.stringify(t.slice(0, 32)), svoyaShapka(t))
for (const t of ['привет', 'я [гость tg 1] тут', '[гость] привет', '', null]) chk('своей шапки нет: ' + JSON.stringify(t), !svoyaShapka(t))
// карточка команде: по умолчанию скрыта, как у гостя; «ждём» про карточку без ключа — предупреждение
chk('карточка скрыта без ключа', seen('Записала.[[card:Иван | чистка]]', false) === 'Записала.')
chk('карточка видна с ключом', seen('Записала.[[card:Иван | чистка]]', true) === 'Записала.[карточка команде: Иван | чистка]')
const k = scenariosOf([{ id: 1, say: ['x'], expect: 'ушла Карточка команде' }, { id: 2, say: ['x'], expect: 'ответ' }])
chk('без --kartochki назван только сценарий про карточку', zhdutKartochku(k, false).join() === '1')
chk('с --kartochki предупреждения нет', zhdutKartochku(k, true).length === 0)
// уборка журналов: только папка, созданная этим запуском
chk('папка пробы узнаётся', papka('/tmp/express-aB3dE6/s1-Xy12Zz') === '-tmp-express-aB3dE6-s1-Xy12Zz')
for (const d of ['/home/agent/work', '/tmp/express-aB3dE6', '/', '/tmp/express-aB3dE6/p1-Xy12Zz']) chk('чужая папка не узнаётся: ' + d, papka(d) === '')
chk('имя и язык телефона из сценария', scenariosOf([{ id: 1, say: ['x'], imya: 'Иван', telefon: 'uz' }])[0].imya === 'Иван')
console.log(`итог ${ok}/${ok + bad}`); process.exit(bad ? 1 : 0)
