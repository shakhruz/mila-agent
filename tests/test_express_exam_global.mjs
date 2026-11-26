// express_exam: общие запреты набора (global_must_not) доходят до каждого сценария — раньше переходник их молча терял.
import { scenariosOf } from '../tools/express_exam.mjs'
let ok = 0, bad = 0
const chk = (name, cond) => { cond ? ok++ : bad++; console.log((cond ? '✅ ' : '❌ ') + name) }
const doc = { global_must_not: ['два вопроса в реплике'], scenarios: [{ id: 's01', say: ['привет'], must_not: ['прайс списком'] }, { id: 's02', say: ['hi'] }] }
const s = scenariosOf(doc)
chk('свой запрет сценария на месте', s[0].fail.includes('прайс списком'))
chk('общий запрет — в сценарии со своими запретами', s[0].fail.includes('два вопроса в реплике'))
chk('общий запрет — в сценарии без своих запретов', s[1].fail.includes('два вопроса в реплике'))
const plain = scenariosOf([{ id: 1, say: ['x'], must_not: 'одно' }])
chk('набор-массив без шапки — как раньше', plain[0].fail === '· одно' || plain[0].fail.includes('одно'))
console.log(`итог ${ok}/${ok + bad}`); process.exit(bad ? 1 : 0)
