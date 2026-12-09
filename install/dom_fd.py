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
import stat

MAX_CHASTEJ = 32
MAX_IMYA = 255
_DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC


class Otkaz(Exception):
    """Дом предложил то, чему служба не верит. args[0] — слово причины из PRICHINY."""


PRICHINY = ("put", "ssylka", "ne_papka", "ne_fajl", "zhestkaya_ssylka", "bolshoj", "vladelec_root", "est", "net", "iz_doma", "oshibka")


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


def ne_iz_doma(argv, korni_domov):
    """Команда, которую служба собирается исполнить на хосте, не должна лежать в доме: ни сама программа, ни путь к ней через
    ссылку. korni_domov — папки, под которыми живут дома. Лежит в доме или путь не полный — Otkaz('iz_doma')."""
    if not isinstance(argv, (list, tuple)) or not argv or not isinstance(argv[0], str) or not os.path.isabs(argv[0]):
        raise Otkaz("iz_doma")                             # относительное имя найдётся по PATH/cwd — а они могут вести в дом
    prog = os.path.realpath(argv[0])
    for k in korni_domov:
        root = os.path.realpath(k)
        if prog == root or prog.startswith(root.rstrip("/") + "/"):
            raise Otkaz("iz_doma")
    return list(argv)
