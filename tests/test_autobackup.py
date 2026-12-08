"""Pruebas de las copias automaticas (AppCloner Plus).

Lo que se comprueba es lo que convierte una copia en algo de lo que fiarse: que
lo guardado se restaura, que un clon abierto no se copia a medias, que rotar no
borra lo que no es suyo, que un corte no deja un archivo con nombre de copia
buena, y que nada de esto escribe en `clones.json`.
"""
import ctypes
import json
import os
import sys
import threading
import zipfile
from ctypes import wintypes
from datetime import datetime, timedelta
from xml.etree import ElementTree

import pytest

from appcloner.core import autobackup as ab
from appcloner.core import backup, links, paths
from appcloner.core.model import Clone, CloneStore

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="solo Windows")


class FakeSettings:
    def __init__(self, **data):
        self.data = dict(data)

    def get(self, key):
        return self.data.get(key)

    def set(self, key, value):
        self.data[key] = value


def make_clone(notepad, name="Cuenta", session=True) -> Clone:
    """Un clon con una sesion parecida a la de un Chromium (sin guardarlo)."""
    c = Clone.new(name, notepad)
    if session:
        prof = paths.profile_path(c.id) / "profile"
        (prof / "Default").mkdir(parents=True, exist_ok=True)
        (prof / "Local State").write_text('{"os_crypt": {}}', encoding="utf-8")
        (prof / "Default" / "Cookies").write_bytes(b"SQLite format 3\x00" + b"c" * 4000)
        (prof / "lockfile").write_text("host-1234", encoding="utf-8")
        (prof / "Default" / "Cache").mkdir()
        (prof / "Default" / "Cache" / "data_0").write_bytes(b"x" * 50_000)
    return c


@pytest.fixture()
def clock(monkeypatch):
    """Reloj que avanza un minuto por consulta: cada copia tiene su nombre."""
    state = {"t": datetime(2026, 12, 2, 13, 0, 0).astimezone()}

    def tick():
        state["t"] += timedelta(minutes=1)
        return state["t"]
    monkeypatch.setattr(ab, "_now", tick)
    return state


def hold_exclusive(path):
    """Abre `path` SIN compartir, como hace una app con su cerrojo de perfil."""
    k32 = ctypes.windll.kernel32
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    handle = k32.CreateFileW(str(path), 0xC0000000, 0, None, 3, 0x80, None)
    assert handle and handle != wintypes.HANDLE(-1).value, "no se pudo abrir en exclusiva"
    return handle


def release(handle):
    ctypes.windll.kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    ctypes.windll.kernel32.CloseHandle(handle)


# ----------------------------------------------------------------- una copia ---
def test_a_backup_holds_the_session_and_restores_with_the_free_restore(tmp_path, notepad, clock):
    c = make_clone(notepad, "WhatsApp Trabajo")
    # Un junction a la «instalacion» de la app: no es sesion y no debe viajar.
    real = tmp_path / "instalacion"
    real.mkdir()
    (real / "programa.bin").write_bytes(b"p" * 10_000)
    assert links.create(paths.profile_path(c.id) / "AppData", real)

    rep = ab.run([c], tmp_path / "copias", keep=3)
    assert not rep.errors and not rep.skipped and len(rep.saved) == 1
    saved = rep.saved[0]
    assert saved["name"] == "WhatsApp Trabajo" and saved["unreadable"] == 0
    assert saved["file"].endswith(".acbackup") and os.path.exists(saved["file"])
    assert f"WhatsApp Trabajo [{c.id}]" in saved["file"]

    with zipfile.ZipFile(saved["file"]) as z:
        names = set(z.namelist())
    assert {"clone.json", "profile/profile/Local State",
            "profile/profile/Default/Cookies"} <= names
    assert not any("lockfile" in n for n in names)       # el cerrojo no viaja
    assert not any("/Cache/" in n for n in names)        # la cache tampoco
    assert not any("programa.bin" in n for n in names)   # ni la instalacion de la app

    # Y se restaura con la restauracion de siempre, la gratuita.
    store = CloneStore()
    restored = backup.restore_clone(saved["file"], store)
    assert restored is not None and restored.id != c.id
    back = paths.profile_path(restored.id) / "profile" / "Default" / "Cookies"
    assert back.read_bytes().startswith(b"SQLite format 3")
    store.remove(restored.id)


def test_an_open_clone_is_skipped_instead_of_half_copied(tmp_path, notepad, clock):
    c = make_clone(notepad, "Abierto")
    handle = hold_exclusive(paths.profile_path(c.id) / "profile" / "lockfile")
    try:
        assert ab.is_open(c)
        rep = ab.run([c], tmp_path / "copias")
    finally:
        release(handle)
    assert rep.saved == [] and rep.skipped == [{"name": "Abierto", "reason": ab.SKIP_OPEN,
                                                "last": ""}]
    assert not list((tmp_path / "copias").rglob("*.acbackup"))
    # Cerrado, la siguiente pasada si lo copia.
    assert not ab.is_open(c)
    saved = ab.run([c], tmp_path / "copias").saved
    assert len(saved) == 1
    # Abierto otra vez: el salto dice de cuando es su ultima copia buena.
    handle = hold_exclusive(paths.profile_path(c.id) / "profile" / "lockfile")
    try:
        rep = ab.run([c], tmp_path / "copias")
    finally:
        release(handle)
    stamp = os.path.basename(saved[0]["file"])[:17]
    assert rep.skipped[0]["last"] == datetime.strptime(stamp, "%Y-%m-%d_%H%M%S").isoformat(
        timespec="minutes")


def test_a_clone_that_is_always_open_gets_noticed_once_a_week(tmp_path):
    now = datetime(2026, 12, 10, 13, 0)
    rep = ab.Report(skipped=[
        {"name": "WhatsApp", "reason": ab.SKIP_OPEN, "last": "2026-12-01T13:00"},   # 9 dias
        {"name": "Correo", "reason": ab.SKIP_OPEN, "last": "2026-12-08T13:00"},     # 2 dias
        {"name": "Nuevo", "reason": ab.SKIP_OPEN, "last": ""},                      # ninguna
        {"name": "Con zona", "reason": ab.SKIP_OPEN, "last": "2026-12-09T18:00:00+00:00"},
        {"name": "Invitado", "reason": ab.SKIP_GUEST}])
    assert ab.stale_open(rep, now=now) == ["WhatsApp", "Nuevo"]
    # Tambien con el informe guardado en disco (un dict).
    assert ab.stale_open(json.loads(json.dumps(rep.__dict__)), now=now) == ["WhatsApp", "Nuevo"]
    assert ab.stale_open(ab.Report(), now=now) == []

    try:
        ab._notices_file().unlink()
    except OSError:
        pass
    assert ab.notice_due("open", now=now) is True
    assert ab.notice_due("open", now=now + timedelta(days=3)) is False    # no cada dia
    assert ab.notice_due("open", now=now + timedelta(days=7)) is True
    # Un reloj atrasado no calla el aviso para siempre.
    assert ab.notice_due("open", now=now - timedelta(days=30)) is True
    ab._notices_file().write_text("{roto", encoding="utf-8")
    assert ab.notice_due("open", now=now) is True


def test_clones_with_nothing_to_keep_are_skipped_with_a_reason(tmp_path, notepad, clock):
    empty = make_clone(notepad, "Sin sesion", session=False)
    guest = make_clone(notepad, "Invitado")
    guest.ephemeral = True
    locked = make_clone(notepad, "Cifrado")
    locked.encrypted = True
    good = make_clone(notepad, "Normal")
    rep = ab.run([empty, guest, locked, good], tmp_path / "copias")
    assert {s["name"]: s["reason"] for s in rep.skipped} == {
        "Sin sesion": ab.SKIP_EMPTY, "Invitado": ab.SKIP_GUEST, "Cifrado": ab.SKIP_ENCRYPTED}
    assert [s["name"] for s in rep.saved] == ["Normal"]


def test_a_locked_file_inside_the_profile_is_counted_not_fatal(tmp_path, notepad, clock):
    c = make_clone(notepad, "Con archivo bloqueado")
    extra = paths.profile_path(c.id) / "profile" / "Default" / "History"
    extra.write_bytes(b"h" * 1000)
    handle = hold_exclusive(extra)            # no es un cerrojo de perfil: no cuenta como «abierto»
    try:
        rep = ab.run([c], tmp_path / "copias")
    finally:
        release(handle)
    assert len(rep.saved) == 1 and rep.saved[0]["unreadable"] == 1
    with zipfile.ZipFile(rep.saved[0]["file"]) as z:
        assert "profile/profile/Default/Cookies" in z.namelist()


# ------------------------------------------------------------------- rotacion ---
def test_rotation_keeps_the_newest_and_never_touches_foreign_files(tmp_path, notepad, clock):
    c = make_clone(notepad, "Rotado")
    dest = tmp_path / "copias"
    first = ab.run([c], dest, keep=2).saved[0]["file"]
    folder = os.path.dirname(first)
    # Cosas que el usuario dejo en la misma carpeta: no son nuestras.
    manual = os.path.join(folder, "antes-de-formatear.acbackup")
    note = os.path.join(folder, "leeme.txt")
    stale = os.path.join(folder, "2026-01-01_000000.acbackup.part")
    for path in (manual, note, stale):
        with open(path, "wb") as fh:
            fh.write(b"x")
    made = [first] + [ab.run([c], dest, keep=2).saved[0]["file"] for _ in range(3)]
    left = sorted(p.name for p in ab.list_backups(ab.clone_folder(dest, c)))
    assert left == sorted(os.path.basename(p) for p in made[-2:])
    assert os.path.exists(manual) and os.path.exists(note)
    assert not os.path.exists(stale)          # resto de una pasada cortada
    assert ab.prune(ab.clone_folder(dest, c), keep=0) == 1   # nunca se queda en cero copias


def test_renaming_a_clone_keeps_its_backup_history_in_one_folder(tmp_path, notepad, clock):
    c = make_clone(notepad, "Nombre viejo")
    dest = tmp_path / "copias"
    ab.run([c], dest)
    c.name = 'Nombre: nuevo / con "simbolos"?'
    rep = ab.run([c], dest)
    folders = [d.name for d in dest.iterdir() if d.is_dir()]
    assert len(folders) == 1 and folders[0].endswith(f"[{c.id}]")
    assert "Nombre_ nuevo" in folders[0] and "viejo" not in folders[0]
    assert len(ab.list_backups(dest / folders[0])) == 2
    assert rep.saved[0]["file"].startswith(str(dest / folders[0]))


# ------------------------------------------------------------ cortes y fallos ---
def test_cancelling_leaves_no_file_that_looks_like_a_good_backup(tmp_path, notepad, clock):
    c = make_clone(notepad, "Cancelado")
    prof = paths.profile_path(c.id) / "profile" / "Default"
    for i in range(30):
        (prof / f"archivo_{i}").write_bytes(b"d" * 500)
    cancel = threading.Event()
    seen = []

    class TripWire:
        """Cancela cuando la copia ya esta a medias."""
        def is_set(self_inner):
            seen.append(1)
            if len(seen) == 12:
                cancel.set()
            return cancel.is_set()

    rep = ab.run([c], tmp_path / "copias", cancel=TripWire())
    assert rep.cancelled and rep.saved == []
    assert list((tmp_path / "copias").rglob("*.acbackup")) == []
    assert list((tmp_path / "copias").rglob("*.part")) == []


def test_one_failing_clone_does_not_stop_the_others(tmp_path, notepad, clock, monkeypatch):
    a, b, c = (make_clone(notepad, n) for n in ("Uno", "Dos", "Tres"))
    real = ab.write_backup

    def flaky(clone, zip_path, cancel=None):
        if clone.name == "Dos":
            raise OSError("disco desconectado")
        return real(clone, zip_path, cancel)
    monkeypatch.setattr(ab, "write_backup", flaky)
    rep = ab.run([a, b, c], tmp_path / "copias")
    assert [s["name"] for s in rep.saved] == ["Uno", "Tres"]
    assert rep.errors == [{"name": "Dos", "error": "disco desconectado"}]


def test_no_room_on_the_disk_is_an_error_not_a_truncated_zip(tmp_path, notepad, clock, monkeypatch):
    c = make_clone(notepad, "Sin sitio")
    monkeypatch.setattr(ab.shutil, "disk_usage", lambda _p: type("U", (), {"free": 1024})())
    rep = ab.run([c], tmp_path / "copias")
    assert rep.saved == [] and rep.errors == [{"name": "Sin sitio", "error": "disk"}]
    assert list((tmp_path / "copias").rglob("*.acbackup*")) == []


def test_an_unusable_destination_is_reported(tmp_path, notepad, clock):
    c = make_clone(notepad, "Destino roto")
    blocker = tmp_path / "soy-un-archivo"
    blocker.write_text("x")
    rep = ab.run([c], blocker / "copias")
    assert rep.saved == [] and len(rep.errors) == 1 and rep.finished


def test_two_runs_in_the_same_process_do_not_overlap(tmp_path, notepad, clock):
    # Dos clics seguidos en «Copiar ahora»: la segunda pasada no entra mientras
    # la primera sigue (antes, el propio PID del cerrojo la dejaba pasar).
    c = make_clone(notepad, "Ocupado")
    assert ab._RUN_LOCK.acquire(blocking=False)
    try:
        rep = ab.run([c], tmp_path / "copias")
        assert rep.busy and rep.saved == []
    finally:
        ab._RUN_LOCK.release()
    rep = ab.run([c], tmp_path / "copias")
    assert not rep.busy and len(rep.saved) == 1


_HOLDER = r"""
import msvcrt, sys
fh = open(sys.argv[1], "a+b")
fh.seek(0)
msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
print("LOCKED", flush=True)
sys.stdin.readline()
"""


def _hold_lock_in_another_process():
    import subprocess
    proc = subprocess.Popen([sys.executable, "-c", _HOLDER, str(ab._lock_file())],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                            creationflags=0x08000000)
    assert proc.stdout.readline().strip() == "LOCKED"
    return proc


def test_another_process_holding_the_lock_makes_the_run_wait(tmp_path, notepad, clock):
    c = make_clone(notepad, "Otro proceso")
    holder = _hold_lock_in_another_process()          # como la tarea programada a mitad
    try:
        rep = ab.run([c], tmp_path / "copias")
        assert rep.busy and rep.saved == []
    finally:
        holder.stdin.write("\n")
        holder.stdin.flush()
        holder.wait(timeout=10)
    assert len(ab.run([c], tmp_path / "copias").saved) == 1


def test_a_lock_left_by_a_killed_process_does_not_block_forever(tmp_path, notepad, clock):
    # Un gestor cerrado a mitad de copia, o una tarea que Windows mata: el
    # sistema suelta el bloqueo al morir el proceso. Con un PID escrito en un
    # archivo, otro programa que heredase ese PID dejaba las copias paradas.
    c = make_clone(notepad, "Huerfano")
    holder = _hold_lock_in_another_process()
    holder.kill()
    holder.wait(timeout=10)
    assert ab._lock_file().exists()                    # el archivo se queda; el bloqueo no
    rep = ab.run([c], tmp_path / "copias")
    assert not rep.busy and len(rep.saved) == 1


# ------------------------------------------------------- la pasada con ajustes ---
def test_run_from_settings_saves_the_report_and_never_writes_clones_json(tmp_path, notepad, clock):
    store = CloneStore()
    c = make_clone(notepad, "Desde ajustes")
    store.add(c)
    try:
        clones_file = paths.clones_file()
        before = (clones_file.read_bytes(), clones_file.stat().st_mtime_ns)
        s = FakeSettings(autobackup_dir=str(tmp_path / "donde yo diga"), autobackup_keep="3")
        rep = ab.run_from_settings(s)          # sin `clones`: lee el almacen, como la tarea
        assert any(x["name"] == "Desde ajustes" for x in rep.saved)
        assert (clones_file.read_bytes(), clones_file.stat().st_mtime_ns) == before
        last = ab.last_report()
        assert last["dest"] == str(tmp_path / "donde yo diga")
        assert any(x["name"] == "Desde ajustes" for x in last["saved"])
        assert last["finished"] and last["cancelled"] is False
    finally:
        store.remove(c.id)


def test_settings_fall_back_to_sane_values(tmp_path, monkeypatch):
    assert ab.dest_dir(FakeSettings(autobackup_dir="  ")) == ab.default_dir()
    # Por defecto, una carpeta local de AppCloner: nada se sube a la nube sin elegirlo.
    assert ab.default_dir() == paths.data_dir() / "Backups"
    assert ab.clean_time("7:5") == "13:00" and ab.clean_time("25:00") == "13:00"
    assert ab.clean_time(None) == "13:00" and ab.clean_time(" 07:05 ") == "07:05"
    assert ab.clean_time("23:59") == "23:59"


# ------------------------------------------------------------------- la tarea ---
NS = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}


def test_task_definition_runs_on_battery_and_catches_up(tmp_path):
    xml = ab.task_xml(r"C:\Apps & Cosas\AppCloner.exe", "--backup-all", r"C:\Apps & Cosas",
                      "WEEKLY", "07:30", start=datetime(2026, 12, 2, 9, 0))
    root = ElementTree.fromstring(xml.split("?>", 1)[1])      # sin la declaracion UTF-16
    def text(path):
        return root.find(path, NS).text
    # Un portatil pasa media vida desenchufado: sin esto la copia casi nunca corre.
    assert text("t:Settings/t:DisallowStartIfOnBatteries") == "false"
    assert text("t:Settings/t:StopIfGoingOnBatteries") == "false"
    # Y la otra media apagado a la hora programada.
    assert text("t:Settings/t:StartWhenAvailable") == "true"
    assert text("t:Triggers/t:CalendarTrigger/t:StartBoundary") == "2026-12-02T07:30:00"
    assert text("t:Triggers/t:CalendarTrigger/t:ScheduleByDay/t:DaysInterval") == "7"
    assert text("t:Actions/t:Exec/t:Command") == r"C:\Apps & Cosas\AppCloner.exe"
    assert text("t:Actions/t:Exec/t:Arguments") == "--backup-all"
    assert text("t:Principals/t:Principal/t:RunLevel") == "LeastPrivilege"
    daily = ab.task_xml("a.exe", "", "C:\\", "DAILY", "hora rara")
    assert "<DaysInterval>1</DaysInterval>" in daily and "T13:00:00" in daily


def test_windows_accepts_the_task_definition():
    """Registra la tarea de verdad (con otro nombre y una orden inocua) y la borra.

    El XML solo lo juzga el Programador de tareas: un elemento fuera de orden y
    `schtasks` lo rechaza, que en la app seria «active la copia y no pasa nada».
    """
    task = f"AppCloner_AutoBackup_Prueba_{os.getpid()}"
    cmd = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "cmd.exe")
    try:
        assert ab.schedule("DAILY", "03:17", task=task, command=(cmd, "/c exit", "C:\\"))
        assert ab.is_scheduled(task)
        # Lo que quedo REGISTRADO, no lo que se pidio: el Programador reescribe la
        # definicion, y lo que importa es que conserve estas tres cosas.
        stored = ab._schtasks(["/Query", "/TN", task, "/XML"]).stdout
        assert "<DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>" in stored
        assert "<StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>" in stored
        assert "<StartWhenAvailable>true</StartWhenAvailable>" in stored
        assert "T03:17:00" in stored and "/c exit" in stored
        # Reemplazar la que ya existe (cambiar la hora) tambien tiene que valer.
        assert ab.schedule("WEEKLY", "04:00", task=task, command=(cmd, "/c exit", "C:\\"))
    finally:
        ab.unschedule(task)
    assert not ab.is_scheduled(task)


def test_sync_schedule_follows_settings_and_plus_state(monkeypatch):
    calls = []
    state = {"scheduled": False}

    def fake_schedule(when, hhmm, anchor=None):
        calls.append(("schedule", when, hhmm, anchor))
        state["scheduled"] = True
        return True

    def fake_unschedule():
        calls.append(("unschedule",))
        state["scheduled"] = False
        return True
    monkeypatch.setattr(ab, "schedule", fake_schedule)
    monkeypatch.setattr(ab, "unschedule", fake_unschedule)
    monkeypatch.setattr(ab, "is_scheduled", lambda: state["scheduled"])

    on = FakeSettings(autobackup_enabled=True, autobackup_when="WEEKLY", autobackup_time="7:00",
                      autobackup_anchor="2026-12-02")
    assert ab.sync_schedule(on, plus_active=True) is True
    # Hora invalida -> por defecto; y el ancla guardada, no «hoy».
    assert calls[-1] == ("schedule", "WEEKLY", "13:00", "2026-12-02")
    # Se acabo la prueba de Plus: la tarea desaparece, los ajustes se quedan.
    assert ab.sync_schedule(on, plus_active=False) is False
    assert calls[-1] == ("unschedule",) and on.get("autobackup_enabled") is True
    # Apagado y sin tarea: no se llama a schtasks para nada.
    calls.clear()
    assert ab.sync_schedule(FakeSettings(autobackup_enabled=False), plus_active=True) is False
    assert calls == []


def test_only_the_installed_exe_with_its_usual_data_uses_the_fixed_task_name(monkeypatch, tmp_path):
    # Desde fuente o con otros datos (estas pruebas), la tarea lleva otro nombre:
    # nada de lo que se haga aqui puede tocar la tarea real del `.exe` instalado.
    assert ab.task_name() != ab.TASK_NAME
    assert ab.task_name().startswith(ab.TASK_NAME + "_") and ab.task_name() == ab.task_name()
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert ab.task_name() != ab.TASK_NAME            # congelado, con datos en otro sitio
    monkeypatch.setattr(ab.paths, "data_dir", lambda: ab.default_data_dir())
    assert ab.task_name() == ab.TASK_NAME            # el `.exe` normal
    # Un `.exe` portatil (datos junto al `.exe`) no pisa la tarea del instalado.
    monkeypatch.setattr(ab.paths, "data_dir", lambda: tmp_path / "portable" / "data")
    assert ab.task_name() != ab.TASK_NAME


def test_the_task_command_carries_its_data_folder():
    exe, args, workdir = ab.backup_command()
    assert args.startswith(("-m appcloner --backup-all", "--backup-all"))
    assert "--data" in args and str(paths.data_dir()) in args.replace('"', "")


def test_schedule_keeps_the_weekly_anchor_instead_of_today(monkeypatch):
    seen = {}

    class Done:
        returncode = 0
        stdout = ""

    def fake_schtasks(args):
        xml_path = args[args.index("/XML") + 1]
        seen["xml"] = open(xml_path, encoding="utf-16").read()
        return Done()
    monkeypatch.setattr(ab, "_schtasks", fake_schtasks)
    assert ab.schedule("WEEKLY", "07:30", anchor="2026-11-30")
    assert "<StartBoundary>2026-11-30T07:30:00</StartBoundary>" in seen["xml"]
    assert "<DaysInterval>7</DaysInterval>" in seen["xml"]
    assert "--backup-all" in seen["xml"] and "--data" in seen["xml"]
    # Sin ancla (o con una rota) se usa el dia de hoy.
    assert ab.schedule("DAILY", "07:30", anchor="ayer")
    assert datetime.now().strftime("%Y-%m-%d") + "T07:30:00" in seen["xml"]


def test_cloud_synced_folders_are_recognised(monkeypatch, tmp_path):
    onedrive = tmp_path / "OneDrive - Personal"
    monkeypatch.setenv("OneDrive", str(onedrive))
    monkeypatch.delenv("OneDriveConsumer", raising=False)
    monkeypatch.delenv("OneDriveCommercial", raising=False)
    assert ab.cloud_service(onedrive / "Documents" / "AppCloner Backups") == "OneDrive"
    assert ab.cloud_service(onedrive) == "OneDrive"
    assert ab.cloud_service(tmp_path / "OneDrive - Personal (copia)") == ""   # no es su carpeta
    assert ab.cloud_service(tmp_path / "Dropbox" / "copias") == "Dropbox"
    assert ab.cloud_service(tmp_path / "Google Drive" / "x") == "Google Drive"
    assert ab.cloud_service(tmp_path / "copias") == ""
    assert ab.cloud_service(ab.default_dir()) == ""


def test_default_task_calls_never_name_the_real_task(monkeypatch):
    seen = []

    class Done:
        returncode = 0
        stdout = ""
    monkeypatch.setattr(ab, "_schtasks", lambda args: seen.append(list(args)) or Done())
    ab.schedule("DAILY", "10:00")
    ab.is_scheduled()
    ab.unschedule()
    names = [a[a.index("/TN") + 1] for a in seen]
    assert len(names) == 3 and all(n == ab.task_name() != ab.TASK_NAME for n in names)


# ------------------------------------------------------- la orden --backup-all ---
def test_backup_all_command_does_nothing_if_its_data_folder_is_gone(monkeypatch, tmp_path):
    from appcloner import __main__ as cli

    monkeypatch.setattr(ab, "run_from_settings", lambda s: pytest.fail("no debe copiar"))
    monkeypatch.setattr(ab, "unschedule", lambda: pytest.fail("no debe tocar la tarea"))
    monkeypatch.setattr(sys, "argv", ["appcloner", "--backup-all", "--data",
                                      str(tmp_path / "disco-desconectado")])
    assert cli.main() == 8


def test_backup_all_command_uses_the_data_folder_it_was_given(monkeypatch, tmp_path):
    from appcloner import __main__ as cli
    from appcloner.core import license as lic
    from appcloner.core.settings import Settings

    monkeypatch.setenv("APPCLONER_DATA", os.environ.get("APPCLONER_DATA", ""))   # se restaura
    s = Settings()
    monkeypatch.setitem(s.data, "plus_trial_started", lic._today().isoformat())
    monkeypatch.setattr("appcloner.core.settings.Settings", lambda: s)
    monkeypatch.setattr(ab, "run_from_settings", lambda settings: ab.Report())
    target = tmp_path / "otros-datos"
    target.mkdir()
    monkeypatch.setattr(sys, "argv", ["appcloner", "--backup-all", "--data", str(target)])
    assert cli.main() == 0
    assert os.environ["APPCLONER_DATA"] == str(target)


def test_backup_all_command_stands_down_without_plus(monkeypatch):
    from appcloner import __main__ as cli
    from appcloner.core import license as lic
    from appcloner.core.settings import Settings

    calls = []
    monkeypatch.setattr(ab, "unschedule", lambda: calls.append("unschedule") or True)
    monkeypatch.setattr(ab, "run_from_settings", lambda s: pytest.fail("sin Plus no se copia"))
    s = Settings()
    monkeypatch.setitem(s.data, "plus_trial_started", "2020-01-01")     # prueba agotada
    monkeypatch.setattr("appcloner.core.settings.Settings", lambda: s)
    assert not lic._file().exists(), "la prueba supone que la tanda no tiene licencia guardada"
    monkeypatch.setattr(sys, "argv", ["appcloner", "--backup-all"])
    assert cli.main() == 6
    assert calls == ["unschedule"]         # y quita la tarea: no despertar cada dia para nada


def test_backup_all_command_runs_and_reports(monkeypatch, tmp_path):
    from appcloner import __main__ as cli
    from appcloner.core import license as lic
    from appcloner.core.settings import Settings

    s = Settings()
    monkeypatch.setitem(s.data, "plus_trial_started", lic._today().isoformat())
    monkeypatch.setitem(s.data, "notifications", True)
    monkeypatch.setattr("appcloner.core.settings.Settings", lambda: s)
    toasts = []
    monkeypatch.setattr("appcloner.core.winextra.toast", lambda *a: toasts.append(a))
    monkeypatch.setattr(sys, "argv", ["appcloner", "--backup-all"])

    monkeypatch.setattr(ab, "run_from_settings", lambda settings: ab.Report(saved=[{"name": "a"}]))
    assert cli.main() == 0 and toasts == []
    # Con errores: codigo distinto de cero y un aviso (si las notificaciones estan activas).
    monkeypatch.setattr(ab, "run_from_settings",
                        lambda settings: ab.Report(errors=[{"name": "a", "error": "disk"}]))
    assert cli.main() == 7 and len(toasts) == 1
    # Otra pasada ya en marcha: no es un fallo.
    monkeypatch.setattr(ab, "run_from_settings", lambda settings: ab.Report(busy=True))
    assert cli.main() == 0 and len(toasts) == 1
    # Un clon abierto a esa hora todos los dias: aviso al pasar una semana sin
    # copia, y no otra vez al dia siguiente.
    try:
        ab._notices_file().unlink()
    except OSError:
        pass
    stale = ab.Report(skipped=[{"name": "WhatsApp", "reason": ab.SKIP_OPEN, "last": ""}])
    monkeypatch.setattr(ab, "run_from_settings", lambda settings: stale)
    assert cli.main() == 0 and len(toasts) == 2 and "WhatsApp" in toasts[-1][1]
    assert cli.main() == 0 and len(toasts) == 2


def test_report_file_survives_garbage(tmp_path):
    ab._report_file().write_text("{no es json", encoding="utf-8")
    assert ab.last_report() is None
    ab.save_report(ab.Report(dest="x", saved=[{"name": "a", "mb": 1.25}, {"name": "b", "mb": 2.0}]))
    assert ab.last_report()["dest"] == "x"
    assert ab.Report(saved=[{"mb": 1.26}, {"mb": 2.0}]).total_mb == 3.3
    assert json.loads(ab._report_file().read_text(encoding="utf-8"))["busy"] is False
