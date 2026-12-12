#!/usr/bin/env python3
"""dom_fd.py — служба хоста не верит дому: открыть, прочитать, создать и отдать файл в доме Милы только через дескрипторы.

Для кого: службы, которые работают НАД домами (от root или от служебного пользователя) и трогают файлы внутри них: читают
заявки, кладут ответы, сигналы, журналы. Дом в руках того, кто в нём живёт: любой путь внутри может оказаться ссылкой на
чужой файл, жёсткой ссылкой, каналом (FIFO) или подменяться между проверкой и открытием. Поэтому:
  • дом открывается один раз как папка (без перехода по ссылке), дальше всё — от её дескриптора;
  • путь внутри дома проходится по частям, каждая часть — без перехода по ссылке; «..», абсолютный путь и пустая часть — отказ;
  • заявка читается только из обычного файла с одной жёсткой ссылкой, не больше предела; канал не подвешивает службу;
  • новый файл создаётся только новым (O_EXCL), владелец задаётся по дескриптору файла — владельцем папки дома, не root;
  • замена файла — через новый временный рядом и переименование внутри той же папки;
  • исполнять файл из дома на хосте нельзя вовсе: команда дома — только внутри его контейнера.
Любой отказ — исключение Otkaz со словом причины (без содержимого файлов).

    with Dom("/home/mila-ivan") as d:                      # папка дома; владелец — d.uid, d.gid (root владельцем не бывает)
        data = d.prochitat("work/outbox/zayavka.json", 64 * 1024)
        d.sozdat("work/inbox/otvet.json", b"...")           # новый файл 0600, владелец — владелец дома
        d.zamenit("work/state/chislo.json", b"...")         # замена через временный рядом
        d.udalit("work/outbox/zayavka.json")
    ne_iz_doma(["/usr/bin/podman", "exec", ...], ["/home"]) # команда не из дома — иначе Otkaz
"""
import errno
import os
import re
import stat
import string

MAX_CHASTEJ = 32
MAX_IMYA = 255
_DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC


class Otkaz(Exception):
    """Дом предложил то, чему служба не верит. args[0] — слово причины из PRICHINY."""


PRICHINY = ("put", "ssylka", "ne_papka", "ne_fajl", "zhestkaya_ssylka", "bolshoj", "vladelec_root", "est", "net", "iz_doma", "spisok", "oshibka")


def chasti(rel):
    """Путь внутри дома → части. Абсолютный, пустой, с «..», «.», пустой частью или нулём — Otkaz('put')."""
    if not isinstance(rel, str) or not rel or rel.startswith("/") or "\x00" in rel:
        raise Otkaz("put")
    ch = rel.split("/")
    if len(ch) > MAX_CHASTEJ or any(c in ("", ".", "..") or len(c.encode("utf-8", "surrogateescape")) > MAX_IMYA for c in ch):
        raise Otkaz("put")
    return ch


def _otkaz_po_oshibke(e, name=None, dir_fd=None):
    """Ошибка открытия → слово причины. Ссылка на папку при O_DIRECTORY|O_NOFOLLOW даёт ENOTDIR — называем её ссылкой
    (смотрим саму запись, без перехода); отказ уже состоялся, это только слово для журнала."""
    if e.errno in (errno.ELOOP, errno.EMLINK):
        return Otkaz("ssylka")
    if e.errno == errno.ENOTDIR and name is not None:
        try:
            if stat.S_ISLNK(os.stat(name, dir_fd=dir_fd, follow_symlinks=False).st_mode):
                return Otkaz("ssylka")
        except OSError:
            pass
    if e.errno == errno.ENOTDIR:
        return Otkaz("ne_papka")
    if e.errno == errno.ENOENT:
        return Otkaz("net")
    if e.errno == errno.EEXIST:
        return Otkaz("est")
    return Otkaz("oshibka")


class Dom:
    """Дом, открытый как папка. Все пути — относительно неё и только через дескрипторы."""
    def __init__(self, path, fchown=os.fchown):
        self._fchown = fchown
        try:
            self.fd = os.open(path, _DIR)
        except OSError as e:
            raise _otkaz_po_oshibke(e, path)
        st = os.fstat(self.fd)
        if st.st_uid == 0:
            os.close(self.fd); self.fd = -1
            raise Otkaz("vladelec_root")
        self.uid, self.gid = st.st_uid, st.st_gid

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.zakryt()

    def zakryt(self):
        if self.fd >= 0:
            os.close(self.fd); self.fd = -1

    # ── путь ──
    def _papka(self, ch, sozdat=False, mode=0o700):
        """Пройти части-папки от дома. → дескриптор последней папки (закрыть — дело вызвавшего)."""
        fd = os.dup(self.fd)
        try:
            for c in ch:
                try:
                    nfd = os.open(c, _DIR, dir_fd=fd)
                except OSError as e:
                    if not (sozdat and e.errno == errno.ENOENT):
                        raise _otkaz_po_oshibke(e, c, fd)
                    try:
                        os.mkdir(c, mode, dir_fd=fd)
                    except FileExistsError:
                        pass                               # появилась между делом — откроем как есть, со всеми проверками
                    except OSError as e2:
                        raise _otkaz_po_oshibke(e2)
                    try:
                        nfd = os.open(c, _DIR, dir_fd=fd)
                    except OSError as e2:
                        raise _otkaz_po_oshibke(e2, c, fd)
                    self._otdat(nfd)
                os.close(fd); fd = nfd
            return fd
        except BaseException:
            os.close(fd)
            raise

    def _otdat(self, fd):
        """Владелец — как у дома; по дескриптору, не по имени. Служба не root — менять нечего и нельзя."""
        st = os.fstat(fd)
        if (st.st_uid, st.st_gid) != (self.uid, self.gid):
            try:
                self._fchown(fd, self.uid, self.gid)
            except OSError:
                raise Otkaz("oshibka")

    # ── чтение ──
    def prochitat(self, rel, max_bytes):
        """Заявка из дома: обычный файл, одна жёсткая ссылка, не больше max_bytes. → bytes."""
        ch = chasti(rel); d = self._papka(ch[:-1])
        try:
            try:
                fd = os.open(ch[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=d)   # NONBLOCK: канал не подвесит
            except OSError as e:
                raise _otkaz_po_oshibke(e)
            try:
                st = os.fstat(fd)
                if not stat.S_ISREG(st.st_mode):
                    raise Otkaz("ne_fajl")
                if st.st_nlink != 1:
                    raise Otkaz("zhestkaya_ssylka")
                if st.st_size > max_bytes:
                    raise Otkaz("bolshoj")
                data = b""
                while len(data) <= max_bytes:              # размер мог вырасти после fstat — читаем не больше предела + 1
                    k = os.read(fd, max_bytes + 1 - len(data))
                    if not k:
                        break
                    data += k
                if len(data) > max_bytes:
                    raise Otkaz("bolshoj")
                return data
            finally:
                os.close(fd)
        finally:
            os.close(d)

    def est(self, rel):
        """Есть ли по пути обычный файл (без перехода по ссылкам)."""
        try:
            ch = chasti(rel); d = self._papka(ch[:-1])
        except Otkaz:
            return False
        try:
            st = os.stat(ch[-1], dir_fd=d, follow_symlinks=False)
            return stat.S_ISREG(st.st_mode)
        except OSError:
            return False
        finally:
            os.close(d)

    # ── запись ──
    def sozdat(self, rel, data, mode=0o600, papki=False):
        """Новый файл в доме (только новый), владелец — владелец дома. papki=True — недостающие папки создаются так же."""
        ch = chasti(rel); d = self._papka(ch[:-1], sozdat=papki)
        try:
            self._novyj(d, ch[-1], data, mode)
        finally:
            os.close(d)

    def _novyj(self, d, name, data, mode):
        try:
            fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, mode, dir_fd=d)
        except OSError as e:
            raise _otkaz_po_oshibke(e)
        try:
            self._otdat(fd)
            os.fchmod(fd, mode)                            # маска службы не решает, какие права у файла в доме
            view = memoryview(data)
            while view:
                view = view[os.write(fd, view):]
        except BaseException:
            os.close(fd)
            try: os.unlink(name, dir_fd=d)
            except OSError: pass
            raise
        os.close(fd)

    def zamenit(self, rel, data, mode=0o600, papki=False):
        """Записать файл целиком: новый временный рядом и переименование в той же папке. Старое имя-ссылка заменяется самой
        записью в папке, а не тем, на что она указывала."""
        ch = chasti(rel); d = self._papka(ch[:-1], sozdat=papki)
        tmp = ".%s.%d.%s.tmp" % (ch[-1][:100], os.getpid(), os.urandom(4).hex())
        try:
            self._novyj(d, tmp, data, mode)
            try:
                st = os.stat(ch[-1], dir_fd=d, follow_symlinks=False)
                if stat.S_ISDIR(st.st_mode):
                    raise Otkaz("ne_fajl")
            except FileNotFoundError:
                pass
            except Otkaz:
                os.unlink(tmp, dir_fd=d); raise
            try:
                os.replace(tmp, ch[-1], src_dir_fd=d, dst_dir_fd=d)
            except OSError as e:
                try: os.unlink(tmp, dir_fd=d)
                except OSError: pass
                raise _otkaz_po_oshibke(e)
        finally:
            os.close(d)

    def udalit(self, rel):
        """Убрать запись из папки дома (файл или ссылку — саму запись, не то, на что она указывает). Папку — отказ."""
        ch = chasti(rel); d = self._papka(ch[:-1])
        try:
            try:
                st = os.stat(ch[-1], dir_fd=d, follow_symlinks=False)
            except OSError as e:
                raise _otkaz_po_oshibke(e)
            if stat.S_ISDIR(st.st_mode):
                raise Otkaz("ne_fajl")
            try:
                os.unlink(ch[-1], dir_fd=d)
            except OSError as e:
                raise _otkaz_po_oshibke(e)
        finally:
            os.close(d)

    def spisok(self, rel, limit=1000):
        """Имена в папке дома (не больше limit), без перехода по ссылкам. Только имена — что это, решает prochitat."""
        ch = chasti(rel); d = self._papka(ch)
        try:
            out = []
            with os.scandir(d) as it:
                for e in it:
                    out.append(e.name)
                    if len(out) >= limit:
                        break
            return sorted(out)
        finally:
            os.close(d)


_INTERPRETATORY = ("sh", "bash", "dash", "zsh", "ksh", "busybox", "python", "node", "nodejs", "bun", "deno", "perl", "ruby", "php", "lua", "awk", "gawk")
_KOD_V_STROKE = ("-c", "-e", "-m", "--eval", "--exec", "--command", "-p", "--print", "-r", "--require", "-i", "--import")
_OBERTKI = ("env", "nice", "ionice", "timeout", "stdbuf", "setsid", "nohup", "chrt", "taskset")
_PUTI_OKRUZHENIYA = ("PATH", "PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP", "NODE_PATH", "NODE_OPTIONS", "PERL5LIB", "PERL5OPT", "RUBYLIB", "RUBYOPT",
                     "LD_LIBRARY_PATH", "LD_PRELOAD", "LD_AUDIT", "BASH_ENV", "ENV", "ZDOTDIR", "LUA_PATH", "LUA_CPATH", "GIT_CONFIG_GLOBAL", "HOME")


def _korni(korni_domov):
    return [os.path.realpath(k).rstrip("/") for k in korni_domov if isinstance(k, str) and k]


def _v_dome(put, korni):
    """Лежит ли путь (после раскрытия ссылок) в доме."""
    if not isinstance(put, str) or not put:
        return False
    r = os.path.realpath(put)
    return any(r == k or r.startswith(k + "/") for k in korni)


def _upominaet_dom(arg, korni):
    """Аргумент — путь в дом, «ключ=путь в дом», или строка, в которой назван путь дома (сам дом тоже)."""
    if _v_dome(arg, korni) if os.path.isabs(arg) else False:
        return True
    if "=" in arg and os.path.isabs(arg.split("=", 1)[1]) and _v_dome(arg.split("=", 1)[1], korni):
        return True
    return _stroka_s_domom(arg, korni)


_KRAJ_PUTI = re.compile(r"[\s:;,'\"=()<>|&]")
_PROB_PREDEL = 4000                                        # сколько кусков одной строки раскрываем, не больше


def _stroka_s_domom(s, korni):
    """Назван ли в строке путь дома — в любом написании. Сверка текстом с раскрытым путём дома ловит только одно написание:
    дом, названный через ссылку на пути (/var → /private/var на macOS, /home → /data/home), и ссылка извне на файл дома
    проходили мимо. Поэтому куски строки, похожие на путь, раскрываются и сверяются как пути: от каждого «/» в начале
    куска (первый «/» слова — путь может быть приклеен к ключу: «-o/путь», «@/путь») до каждого знака-границы дальше
    (пробел, кавычка, скобка, «:», «=»…) и до конца строки — так находится и дом, в имени которого есть пробел или скобка. Строка, в которой кусков больше предела, — отказ: проверить её нечем."""
    if any((k + "/") in s or s.endswith(k) or (k + " ") in s or (k + ":") in s for k in korni):
        return True
    kraya = [m.start() for m in _KRAJ_PUTI.finditer(s)] + [len(s)]
    # кусок начинается с ПЕРВОГО «/» каждого слова, а не только сразу за границей: путь бывает приклеен к ключу или знаку
    # («-o/путь», «-I/путь», «@/путь» у curl)
    nachala, v_slove = [], False
    for n, ch in enumerate(s):
        if _KRAJ_PUTI.match(ch):
            v_slove = False
        elif ch == "/" and not v_slove:
            nachala.append(n); v_slove = True
    prob = 0
    for n in nachala:
        for k in kraya:
            if k <= n:
                continue
            prob += 1
            if prob > _PROB_PREDEL:
                return True
            if _v_dome(s[n:k], korni):
                return True
    return False


def _programma(argv):
    """Что на деле запустится: пропускаем обёртки (env, nice, timeout…) с их ключами и «ИМЯ=значение». → (номер, имя программы)."""
    i = 0
    while i < len(argv):
        b = os.path.basename(argv[i])
        if b in _OBERTKI:
            i += 1
            while i < len(argv) and (argv[i].startswith("-") or ("=" in argv[i] and not argv[i].startswith("/")) or (b == "timeout" and argv[i][:1].isdigit())
                                     or (b in ("nice", "ionice", "chrt", "taskset") and argv[i].lstrip("-").isdigit())):
                i += 1
            continue
        return i, b
    return len(argv), ""


def _zapis_nadezhna(put, korni):
    """Запись списка программ службы заслуживает доверия, только если подменить её может лишь root: сама запись, каждая
    папка на пути к ней и всё, куда ведут ссылки, принадлежат root и не пишутся группой и всеми; настоящий путь — вне домов.
    Чего ещё нет на диске — не страшно: создать его в такой папке сможет только root."""
    if not isinstance(put, str) or not os.path.isabs(put) or _v_dome(put, korni):
        return False
    ocheredj, videno = [os.path.normpath(put), os.path.realpath(put)], 0
    while ocheredj:
        p = ocheredj.pop(0); videno += 1
        if videno > 40:
            return False                                   # кольцо ссылок
        tek = "/"
        for ch in [""] + [c for c in p.split("/") if c]:
            tek = os.path.join(tek, ch)
            try:
                st = os.lstat(tek)
            except FileNotFoundError:
                break
            except OSError:
                return False
            if st.st_uid != 0:
                return False
            if stat.S_ISLNK(st.st_mode):
                if tek == p:
                    ocheredj.append(os.path.normpath(os.path.join(os.path.dirname(tek), os.readlink(tek))))
            elif st.st_mode & 0o022:
                return False
    return True


def ne_iz_doma(argv, korni_domov, env=None, cwd=None, razresheno=None):
    """Команда, которую служба собирается исполнить НА ХОСТЕ, не должна исполнять ничего из дома. Отказ Otkaz('iz_doma'), если:
      • программа названа не полным путём (найдётся по PATH или текущей папке — а они могут вести в дом) или лежит в доме,
        в том числе по ссылке извне;
      • любой аргумент — путь в дом, «ключ=путь в дом» или строка с путём дома: интерпретатор исполнит скрипт, а
        программа прочтёт настройку, которую положил жилец;
      • программа (сама или за обёрткой env, nice, timeout…) — интерпретатор с кодом в строке (-c, -e, -m, --eval…):
        служба зовёт свою программу, а не строку кода;
      • в окружении (если передано) путь из дома: PATH, PYTHONPATH, NODE_PATH, LD_PRELOAD, BASH_ENV, HOME…; или текущая
        папка (если передана) — в доме.
    Команда внутри контейнера дома (podman exec <имя> …) этими правилами не ограничена: там исполняется дом в своей клетке —
    но имя контейнера и сама podman проверяются как обычные аргументы. korni_domov — папки, под которыми живут дома.
    razresheno — список программ службы полными путями: тогда запускать можно ТОЛЬКО их (сама программа и та, что стоит за
    обёрткой env, nice, timeout…), всё остальное — отказ. Это главный рубеж: список интерпретаторов выше закрытый, и чего в
    нём нет (awk с system(), xargs sh, find -exec) — пройдёт; служба, назвавшая свои программы, от этого не зависит.
    Сам список тоже проверяется: каждая запись — полный путь вне домов, и подменить её может только root (запись, папки на
    пути и цели ссылок принадлежат root и не пишутся группой и всеми). Иначе Otkaz('spisok') на любую команду."""
    if not isinstance(argv, (list, tuple)) or not argv or not all(isinstance(a, str) and a for a in argv) or not os.path.isabs(argv[0]):
        raise Otkaz("iz_doma")
    korni = _korni(korni_domov)
    if not korni:
        raise Otkaz("iz_doma")                             # без списка домов проверять нечем — не разрешаем молча
    if _v_dome(argv[0], korni) or any(_upominaet_dom(a, korni) for a in argv[1:]):
        raise Otkaz("iz_doma")
    i, prog = _programma(list(argv))
    if razresheno is not None:
        if not all(_zapis_nadezhna(p, korni) for p in razresheno):
            raise Otkaz("spisok")                          # запись списка может подменить не только root — список не годится целиком
        mozhno = {os.path.realpath(p) for p in razresheno}
        zapuskaet = [argv[0]] + ([argv[i]] if 0 < i < len(argv) else [])
        if any(not os.path.isabs(p) or os.path.realpath(p) not in mozhno for p in zapuskaet):
            raise Otkaz("iz_doma")                         # не из списка службы — не запускаем (пустой список не разрешает ничего)
    if i < len(argv):
        if i > 0 and (not os.path.isabs(argv[i]) or _v_dome(argv[i], korni)):
            raise Otkaz("iz_doma")                         # за обёрткой — тоже только полный путь и не из дома
        osnova = prog.rstrip(string.digits + ".")          # python3.12 → python
        if osnova in _INTERPRETATORY:
            for a in argv[i + 1:]:
                if a in _KOD_V_STROKE or (a.startswith("-") and not a.startswith("--") and any(f[1:] in a[1:] for f in ("-c", "-e", "-m")) and len(a) <= 6):
                    raise Otkaz("iz_doma")
                if not a.startswith("-"):
                    break                                  # дальше — скрипт и его аргументы: скрипт уже проверен как путь
    if cwd is not None and _v_dome(cwd, korni):
        raise Otkaz("iz_doma")
    if env is not None:
        for name in _PUTI_OKRUZHENIYA:
            v = env.get(name)
            if isinstance(v, str) and any(_v_dome(ch, korni) for ch in v.replace(" ", ":").split(":") if ch.startswith("/")):
                raise Otkaz("iz_doma")
        if any(isinstance(v, str) and (v in korni or _stroka_s_domom(v, korni)) for v in env.values()):
            raise Otkaz("iz_doma")
    return list(argv)


def okruzhenie(dop=None):
    """Чистое окружение для команды службы: системный PATH и язык; ничего из окружения самой службы и ничего из дома."""
    env = {"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8"}
    env.update({k: v for k, v in (dop or {}).items() if isinstance(k, str) and isinstance(v, str)})
    return env
