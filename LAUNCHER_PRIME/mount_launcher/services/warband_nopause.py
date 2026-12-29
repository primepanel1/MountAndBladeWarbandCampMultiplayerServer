"""Keep Warband campaign running when the window is not focused.

WM_ACTIVATEAPP / WM_ACTIVATE / WM_KILLFOCUS are *sent* to the window
procedure by user32 — they often never go through PeekMessage/DispatchMessage.
The previous IAT-only hook therefore left the Pause overlay in place.

This patches the *running process only* (not the exe on disk):
  1. Subclass the main window (eats deactivate before the game WndProc)
  2. IAT-hook DefWindowProcA/W as a second line
  3. IAT-hook Peek/Get/Dispatch in case some path is queued

Re-apply subclass from the controller watchdog; SkinMagic/Steam can reset it.
"""

from __future__ import annotations

import ctypes
import struct
from ctypes import wintypes
from pathlib import Path

PROCESS_VM_OPERATION = 0x0008
PROCESS_VM_READ = 0x0010
PROCESS_VM_WRITE = 0x0020
PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_CREATE_THREAD = 0x0002
SYNCHRONIZE = 0x00100000

PAGE_EXECUTE_READWRITE = 0x40
PAGE_READWRITE = 0x04
MEM_COMMIT = 0x1000
MEM_RESERVE = 0x2000

WM_ACTIVATE = 0x0006
WM_KILLFOCUS = 0x0008
WM_ACTIVATEAPP = 0x001C
WM_NCACTIVATE = 0x0086

GWL_WNDPROC = -4
TH32CS_SNAPPROCESS = 0x00000002

MAGIC = b"RPNP"

HOOK_FUNCS = (
    "GetWindowLongA",
    "SetWindowLongA",
)

WARBAND_EXE_NAMES = {
    "mb_warband.exe",
    "mb_warband_p5a.exe",
    "mb_warband_p5b.exe",
    "mb_warband_p4b.exe",
}

kernel32 = ctypes.windll.kernel32
user32 = ctypes.windll.user32
psapi = ctypes.windll.psapi
psapi.EnumProcessModulesEx.restype = wintypes.BOOL
psapi.GetModuleBaseNameA.restype = wintypes.DWORD
kernel32.VirtualAllocEx.restype = ctypes.c_void_p
kernel32.VirtualAllocEx.argtypes = [
    wintypes.HANDLE,
    ctypes.c_void_p,
    ctypes.c_size_t,
    wintypes.DWORD,
    wintypes.DWORD,
]
kernel32.CreateRemoteThread.restype = wintypes.HANDLE
kernel32.CreateRemoteThread.argtypes = [
    wintypes.HANDLE,
    ctypes.c_void_p,
    ctypes.c_size_t,
    ctypes.c_void_p,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD),
]
kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel32.ReadProcessMemory.argtypes = [
    wintypes.HANDLE,
    ctypes.c_void_p,
    ctypes.c_void_p,
    ctypes.c_size_t,
    ctypes.POINTER(ctypes.c_size_t),
]
kernel32.WriteProcessMemory.argtypes = [
    wintypes.HANDLE,
    ctypes.c_void_p,
    ctypes.c_void_p,
    ctypes.c_size_t,
    ctypes.POINTER(ctypes.c_size_t),
]
user32.IsWindowUnicode.restype = wintypes.BOOL
user32.IsWindowVisible.restype = wintypes.BOOL
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetWindowRect.restype = wintypes.BOOL
user32.GetClassNameA.restype = ctypes.c_int
user32.SetWindowLongW.restype = ctypes.c_long
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
user32.SetWindowLongA.restype = ctypes.c_long
user32.SetWindowLongA.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
user32.GetWindowLongW.restype = ctypes.c_long
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongA.restype = ctypes.c_long
user32.GetWindowLongA.argtypes = [wintypes.HWND, ctypes.c_int]

WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

# pid -> cave layout for CreateRemoteThread subclass
_pid_state: dict[int, dict] = {}
_subclass_stubs: dict[int, int] = {}


class PROCESSENTRY32(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", ctypes.c_char * 260),
    ]


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class Asm:
    def __init__(self) -> None:
        self.buf = bytearray()
        self.labels: dict[str, int] = {}
        self.rel8: list[tuple[int, str]] = []

    def emit(self, data: bytes) -> None:
        self.buf.extend(data)

    def db(self, *vals: int) -> None:
        self.buf.extend(v & 0xFF for v in vals)

    def label(self, name: str) -> None:
        self.labels[name] = len(self.buf)

    def _rel8(self, op: int, name: str) -> None:
        self.db(op, 0)
        self.rel8.append((len(self.buf) - 1, name))

    def jmp(self, name: str) -> None:
        self._rel8(0xEB, name)

    def jz(self, name: str) -> None:
        self._rel8(0x74, name)

    def jnz(self, name: str) -> None:
        self._rel8(0x75, name)

    def je(self, name: str) -> None:
        self.jz(name)

    def fix(self) -> bytes:
        for pos, name in self.rel8:
            rel = self.labels[name] - (pos + 1)
            if rel < -128 or rel > 127:
                raise RuntimeError(f"rel8 overflow {name} {rel}")
            self.buf[pos] = rel & 0xFF
        return bytes(self.buf)


def _eat_check(a: Asm) -> None:
    """ecx=message, edx=wParam. Jump to eaten or ok."""
    a.db(0x83, 0xF9, WM_ACTIVATEAPP)
    a.je("chk_wp")
    a.db(0x83, 0xF9, WM_ACTIVATE)
    a.je("chk_wp_lo")
    a.db(0x83, 0xF9, WM_KILLFOCUS)
    a.je("eaten")
    a.db(0x81, 0xF9, 0x86, 0x00, 0x00, 0x00)
    a.je("chk_wp")
    a.jmp("ok")
    a.label("chk_wp")
    a.db(0x85, 0xD2)  # test edx, edx
    a.jnz("ok")
    a.jmp("eaten")
    a.label("chk_wp_lo")
    a.db(0x0F, 0xB7, 0xD2)  # movzx edx, dx
    a.db(0x85, 0xD2)
    a.jnz("ok")
    a.jmp("eaten")


def _load_msg_regs(a: Asm, lpmsg_off: int) -> None:
    a.db(0x8B, 0x5D, lpmsg_off)
    a.db(0x85, 0xDB)
    a.jz("ok")
    a.db(0x8B, 0x4B, 0x04)
    a.db(0x8B, 0x53, 0x08)


def _call_imm(a: Asm, addr: int) -> None:
    a.db(0xB8, *struct.pack("<I", addr & 0xFFFFFFFF))
    a.db(0xFF, 0xD0)


def assemble_peek_stub(orig: int) -> bytes:
    a = Asm()
    a.db(0x55, 0x8B, 0xEC, 0x53)
    a.label("retry")
    for off in (0x18, 0x14, 0x10, 0x0C, 0x08):
        a.db(0xFF, 0x75, off)
    _call_imm(a, orig)
    a.db(0x85, 0xC0)
    a.jz("ret0")
    _load_msg_regs(a, 0x08)
    _eat_check(a)
    a.label("eaten")
    a.db(0x8B, 0x45, 0x18)
    a.db(0xA8, 0x01)
    a.jnz("retry")
    a.db(0x6A, 0x01)
    for off in (0x14, 0x10, 0x0C, 0x08):
        a.db(0xFF, 0x75, off)
    _call_imm(a, orig)
    a.jmp("retry")
    a.label("ok")
    a.db(0xB8, 0x01, 0x00, 0x00, 0x00)
    a.db(0x5B, 0x5D, 0xC2, 0x14, 0x00)
    a.label("ret0")
    a.db(0x33, 0xC0, 0x5B, 0x5D, 0xC2, 0x14, 0x00)
    return a.fix()


def assemble_getmessage_stub(orig: int) -> bytes:
    a = Asm()
    a.db(0x55, 0x8B, 0xEC, 0x53)
    a.label("retry")
    for off in (0x14, 0x10, 0x0C, 0x08):
        a.db(0xFF, 0x75, off)
    _call_imm(a, orig)
    a.db(0x83, 0xF8, 0x00)
    a.jz("done")
    a.db(0x83, 0xF8, 0xFF)
    a.jz("done")
    _load_msg_regs(a, 0x08)
    _eat_check(a)
    a.label("eaten")
    a.jmp("retry")
    a.label("ok")
    a.db(0xB8, 0x01, 0x00, 0x00, 0x00)
    a.label("done")
    a.db(0x5B, 0x5D, 0xC2, 0x10, 0x00)
    return a.fix()


def assemble_dispatch_stub(orig: int) -> bytes:
    a = Asm()
    a.db(0x55, 0x8B, 0xEC, 0x53)
    _load_msg_regs(a, 0x08)
    _eat_check(a)
    a.label("eaten")
    a.db(0x33, 0xC0, 0x5B, 0x5D, 0xC2, 0x04, 0x00)
    a.label("ok")
    a.db(0xFF, 0x75, 0x08)
    _call_imm(a, orig)
    a.db(0x5B, 0x5D, 0xC2, 0x04, 0x00)
    return a.fix()


def assemble_wndproc_stub(orig: int) -> bytes:
    """stdcall WndProc/DefWindowProc: eat deactivate, else call orig.

    Prologue bytes 55 8B EC 8B 45 0C are the magic used to detect an
    already-installed stub (user32 DefWindowProc does not start this way).
    """
    a = Asm()
    a.db(0x55, 0x8B, 0xEC)  # push ebp; mov ebp, esp
    a.db(0x8B, 0x45, 0x0C)  # mov eax, [ebp+12] msg
    a.db(0x83, 0xF8, WM_ACTIVATEAPP)
    a.je("chk_wp")
    a.db(0x83, 0xF8, WM_ACTIVATE)
    a.je("chk_lo")
    a.db(0x83, 0xF8, WM_KILLFOCUS)
    a.je("ret0")
    a.db(0x3D, 0x86, 0x00, 0x00, 0x00)  # cmp eax, WM_NCACTIVATE
    a.je("chk_nc")
    a.label("call_orig")
    a.db(0xFF, 0x75, 0x14)  # push lParam
    a.db(0xFF, 0x75, 0x10)  # push wParam
    a.db(0xFF, 0x75, 0x0C)  # push msg
    a.db(0xFF, 0x75, 0x08)  # push hwnd
    _call_imm(a, orig)
    a.db(0x5D, 0xC2, 0x10, 0x00)
    a.label("chk_wp")
    a.db(0x83, 0x7D, 0x10, 0x00)  # cmp dword [ebp+16], 0
    a.jnz("call_orig")
    a.jmp("ret0")
    a.label("chk_lo")
    a.db(0x0F, 0xB7, 0x45, 0x10)  # movzx eax, word [ebp+16]
    a.db(0x85, 0xC0)
    a.jnz("call_orig")
    a.jmp("ret0")
    a.label("chk_nc")
    a.db(0x83, 0x7D, 0x10, 0x00)
    a.jnz("call_orig")
    a.db(0xB8, 0x01, 0x00, 0x00, 0x00)  # return TRUE: keep caption active
    a.db(0x5D, 0xC2, 0x10, 0x00)
    a.label("ret0")
    a.db(0x33, 0xC0, 0x5D, 0xC2, 0x10, 0x00)
    return a.fix()


def assemble_wndproc_mem(saved_orig_addr: int) -> bytes:
    """WndProc that calls orig from [saved_orig_addr] after eating deactivate."""
    a = Asm()
    a.db(0x55, 0x8B, 0xEC)
    a.db(0x8B, 0x45, 0x0C)
    a.db(0x83, 0xF8, WM_ACTIVATEAPP)
    a.je("chk_wp")
    a.db(0x83, 0xF8, WM_ACTIVATE)
    a.je("chk_lo")
    a.db(0x83, 0xF8, WM_KILLFOCUS)
    a.je("ret0")
    a.db(0x3D, 0x86, 0x00, 0x00, 0x00)
    a.je("chk_nc")
    a.label("call_orig")
    a.db(0xFF, 0x75, 0x14)
    a.db(0xFF, 0x75, 0x10)
    a.db(0xFF, 0x75, 0x0C)
    a.db(0xFF, 0x75, 0x08)
    a.db(0xA1, *struct.pack("<I", saved_orig_addr & 0xFFFFFFFF))
    a.db(0xFF, 0xD0)
    a.db(0x5D, 0xC2, 0x10, 0x00)
    a.label("chk_wp")
    a.db(0x83, 0x7D, 0x10, 0x00)
    a.jnz("call_orig")
    a.jmp("ret0")
    a.label("chk_lo")
    a.db(0x0F, 0xB7, 0x45, 0x10)
    a.db(0x85, 0xC0)
    a.jnz("call_orig")
    a.jmp("ret0")
    a.label("chk_nc")
    a.db(0x83, 0x7D, 0x10, 0x00)
    a.jnz("call_orig")
    a.db(0xB8, 0x01, 0x00, 0x00, 0x00)
    a.db(0x5D, 0xC2, 0x10, 0x00)
    a.label("ret0")
    a.db(0x33, 0xC0, 0x5D, 0xC2, 0x10, 0x00)
    return a.fix()


def assemble_getwindowlong_hook(orig: int, hwnd_addr: int, saved_orig_addr: int) -> bytes:
    a = Asm()
    a.db(0x55, 0x8B, 0xEC)
    a.db(0x83, 0x7D, 0x0C, 0xFC)
    a.jnz("pass")
    a.db(0xA1, *struct.pack("<I", hwnd_addr & 0xFFFFFFFF))
    a.db(0x3B, 0x45, 0x08)
    a.jnz("pass")
    a.db(0xA1, *struct.pack("<I", saved_orig_addr & 0xFFFFFFFF))
    a.db(0x5D, 0xC2, 0x08, 0x00)
    a.label("pass")
    a.db(0xFF, 0x75, 0x0C)
    a.db(0xFF, 0x75, 0x08)
    _call_imm(a, orig)
    a.db(0x5D, 0xC2, 0x08, 0x00)
    return a.fix()


def assemble_setwindowlong_hook(
    orig: int, hwnd_addr: int, saved_orig_addr: int, our_wndproc: int
) -> bytes:
    a = Asm()
    a.db(0x55, 0x8B, 0xEC)
    a.db(0x83, 0x7D, 0x0C, 0xFC)
    a.jnz("pass")
    a.db(0xA1, *struct.pack("<I", hwnd_addr & 0xFFFFFFFF))
    a.db(0x3B, 0x45, 0x08)
    a.jnz("pass")
    a.db(0x8B, 0x45, 0x10)
    a.db(0x3D, *struct.pack("<I", our_wndproc & 0xFFFFFFFF))
    a.je("pass")
    a.db(0xA3, *struct.pack("<I", saved_orig_addr & 0xFFFFFFFF))
    a.db(0xC7, 0x45, 0x10, *struct.pack("<I", our_wndproc & 0xFFFFFFFF))
    a.label("pass")
    a.db(0xFF, 0x75, 0x10)
    a.db(0xFF, 0x75, 0x0C)
    a.db(0xFF, 0x75, 0x08)
    _call_imm(a, orig)
    a.db(0x5D, 0xC2, 0x0C, 0x00)
    return a.fix()


def assemble_install(
    hwnd_addr: int, saved_orig_addr: int, our_wndproc: int, get_orig: int, set_orig: int
) -> bytes:
    a = Asm()
    a.db(0x55, 0x8B, 0xEC)
    a.db(0x6A, 0xFC)
    a.db(0xFF, 0x35, *struct.pack("<I", hwnd_addr & 0xFFFFFFFF))
    _call_imm(a, get_orig)
    a.db(0xA3, *struct.pack("<I", saved_orig_addr & 0xFFFFFFFF))
    a.db(0x68, *struct.pack("<I", our_wndproc & 0xFFFFFFFF))
    a.db(0x6A, 0xFC)
    a.db(0xFF, 0x35, *struct.pack("<I", hwnd_addr & 0xFFFFFFFF))
    _call_imm(a, set_orig)
    a.db(0x5D, 0xC2, 0x04, 0x00)
    return a.fix()


def _rva_to_off(data: bytes, rva: int) -> int:
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    nsec = struct.unpack_from("<H", data, pe + 6)[0]
    szopt = struct.unpack_from("<H", data, pe + 20)[0]
    sec = pe + 24 + szopt
    for i in range(nsec):
        off = sec + i * 40
        vsz, va, rsz, raw = struct.unpack_from("<IIII", data, off + 8)
        if va <= rva < va + max(vsz, rsz):
            return raw + (rva - va)
    raise RuntimeError(f"RVA not in image: {rva:#x}")


def iat_slots(exe_path: Path) -> dict[str, int]:
    data = exe_path.read_bytes()
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    opt = pe + 24
    imp_rva = struct.unpack_from("<I", data, opt + 96 + 8)[0]
    off = _rva_to_off(data, imp_rva)
    slots: dict[str, int] = {}
    i = 0
    while True:
        orig, _td, _fw, name_rva, first = struct.unpack_from("<IIIII", data, off + i * 20)
        if orig == 0 and name_rva == 0 and first == 0:
            break
        dll = data[_rva_to_off(data, name_rva) :].split(b"\x00")[0].lower()
        if dll == b"user32.dll":
            thunk = orig or first
            t = 0
            while True:
                val = struct.unpack_from("<I", data, _rva_to_off(data, thunk + t * 4))[0]
                if val == 0:
                    break
                if not (val & 0x80000000):
                    nm = data[_rva_to_off(data, val) + 2 :].split(b"\x00")[0].decode("ascii")
                    if nm in HOOK_FUNCS:
                        slots[nm] = first + t * 4
                t += 1
        i += 1
    return slots


def _module_base(handle: int, exe_name: str) -> int:
    LIST_MODULES_32BIT = 0x01
    LIST_MODULES_ALL = 0x03
    needed = wintypes.DWORD()
    hmods = (ctypes.c_void_p * 1024)()
    ok = psapi.EnumProcessModulesEx(
        handle,
        hmods,
        ctypes.sizeof(hmods),
        ctypes.byref(needed),
        LIST_MODULES_32BIT,
    )
    if not ok:
        ok = psapi.EnumProcessModulesEx(
            handle,
            hmods,
            ctypes.sizeof(hmods),
            ctypes.byref(needed),
            LIST_MODULES_ALL,
        )
    if not ok:
        raise OSError(f"EnumProcessModulesEx failed ({ctypes.GetLastError()})")
    count = min(int(needed.value) // ctypes.sizeof(ctypes.c_void_p), 1024)
    want = exe_name.lower()
    buf = ctypes.create_string_buffer(520)
    for i in range(count):
        hmod = hmods[i]
        if not hmod:
            continue
        psapi.GetModuleBaseNameA(handle, ctypes.c_void_p(hmod), buf, 520)
        name = buf.value.decode("ascii", "replace").lower()
        if name == want:
            return int(hmod)
        psapi.GetModuleFileNameExA(handle, ctypes.c_void_p(hmod), buf, 520)
        path = buf.value.decode("ascii", "replace").lower().replace("/", "\\")
        if path.endswith("\\" + want):
            return int(hmod)
    raise OSError(f"module not found: {exe_name}")


def _open_process(pid: int) -> int:
    access = (
        PROCESS_VM_OPERATION
        | PROCESS_VM_READ
        | PROCESS_VM_WRITE
        | PROCESS_QUERY_INFORMATION
        | PROCESS_QUERY_LIMITED_INFORMATION
        | PROCESS_CREATE_THREAD
        | SYNCHRONIZE
    )
    handle = kernel32.OpenProcess(access, False, pid)
    if not handle:
        raise OSError(f"OpenProcess pid {pid} failed ({ctypes.GetLastError()})")
    return handle


def _read_u32(handle: int, addr: int) -> int:
    buf = ctypes.c_uint32()
    n = ctypes.c_size_t()
    if not kernel32.ReadProcessMemory(
        handle, ctypes.c_void_p(addr), ctypes.byref(buf), 4, ctypes.byref(n)
    ):
        raise OSError(f"ReadProcessMemory {addr:#x} failed")
    return int(buf.value)


def _read_bytes(handle: int, addr: int, size: int) -> bytes:
    buf = ctypes.create_string_buffer(size)
    n = ctypes.c_size_t()
    if not kernel32.ReadProcessMemory(
        handle, ctypes.c_void_p(addr), buf, size, ctypes.byref(n)
    ):
        raise OSError(f"ReadProcessMemory {addr:#x} failed")
    return buf.raw[: int(n.value)]


def _write(handle: int, addr: int, data: bytes) -> None:
    n = ctypes.c_size_t()
    raw = ctypes.create_string_buffer(data, len(data))
    if not kernel32.WriteProcessMemory(
        handle, ctypes.c_void_p(addr), raw, len(data), ctypes.byref(n)
    ):
        raise OSError(f"WriteProcessMemory {addr:#x} failed")


def _protect(handle: int, addr: int, size: int, prot: int) -> int:
    old = wintypes.DWORD()
    if not kernel32.VirtualProtectEx(
        handle, ctypes.c_void_p(addr), size, prot, ctypes.byref(old)
    ):
        raise OSError("VirtualProtectEx failed")
    return int(old.value)


def _align4(n: int) -> int:
    return (n + 3) & ~3


def find_main_hwnd(pid: int) -> int:
    found: list[tuple[int, int]] = []
    skip_classes = {
        b"consolewindowclass",
        b"ime",
        b"msctfime ui",
        b"tooltips_class32",
        b"#32770",  # Play/module dialog
    }

    def _cb(hwnd, _lparam):
        wpid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
        if int(wpid.value) != int(pid):
            return True
        if not user32.IsWindowVisible(hwnd):
            return True
        cls = ctypes.create_string_buffer(256)
        user32.GetClassNameA(hwnd, cls, 256)
        if cls.value.lower() in skip_classes:
            return True
        rc = RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rc)):
            return True
        area = max(0, rc.right - rc.left) * max(0, rc.bottom - rc.top)
        if area < 640 * 400:
            return True
        title = ctypes.create_string_buffer(512)
        user32.GetWindowTextA(hwnd, title, 512)
        low = title.value.lower()
        if b"blade" not in low and b"warband" not in low:
            return True
        found.append((area, int(hwnd)))
        return True

    cb = WNDENUMPROC(_cb)
    user32.EnumWindows(cb, 0)
    if not found:
        return 0
    found.sort(reverse=True)
    return found[0][1]


def _get_wndproc(hwnd: int) -> int:
    if user32.IsWindowUnicode(hwnd):
        return int(user32.GetWindowLongW(hwnd, GWL_WNDPROC)) & 0xFFFFFFFF
    return int(user32.GetWindowLongA(hwnd, GWL_WNDPROC)) & 0xFFFFFFFF


def _set_wndproc(hwnd: int, proc: int) -> int:
    val = proc & 0xFFFFFFFF
    if val >= 0x80000000:
        signed = val - 0x100000000
    else:
        signed = val
    if user32.IsWindowUnicode(hwnd):
        old = user32.SetWindowLongW(hwnd, GWL_WNDPROC, signed)
    else:
        old = user32.SetWindowLongA(hwnd, GWL_WNDPROC, signed)
    return int(old) & 0xFFFFFFFF


def _is_our_wndproc(handle: int, addr: int) -> bool:
    if not addr:
        return False
    try:
        head = _read_bytes(handle, addr, 6)
    except OSError:
        return False
    return head == bytes([0x55, 0x8B, 0xEC, 0x8B, 0x45, 0x0C])


def _run_remote(handle: int, start: int) -> None:
    tid = wintypes.DWORD()
    th = kernel32.CreateRemoteThread(
        handle,
        None,
        0,
        ctypes.c_void_p(start),
        None,
        0,
        ctypes.byref(tid),
    )
    if not th:
        raise OSError(f"CreateRemoteThread failed ({ctypes.GetLastError()})")
    kernel32.WaitForSingleObject(th, 4000)
    kernel32.CloseHandle(th)


def apply_subclass(pid: int, stub_addr: int | None = None) -> str:
    """Install WndProc from inside the 32-bit process. 64-bit SetWindowLong is ignored."""
    hwnd = find_main_hwnd(pid)
    if not hwnd:
        return f"pid {pid} no main hwnd yet"
    st = _pid_state.get(pid)
    if st is None:
        return f"pid {pid} hwnd={hwnd:#x} waiting for IAT cave"
    handle = _open_process(pid)
    try:
        _write(handle, st["hwnd_addr"], struct.pack("<I", hwnd & 0xFFFFFFFF))
        _run_remote(handle, st["install"])
        return f"pid {pid} hwnd={hwnd:#x} subclass rt wndproc={st['wndproc']:#x}"
    finally:
        kernel32.CloseHandle(handle)


def reapply_subclass(pid: int) -> str:
    return apply_subclass(pid)


def iter_warband_processes() -> list[tuple[int, Path]]:
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snap == -1 or snap == 0xFFFFFFFF:
        return []
    out: list[tuple[int, Path]] = []
    try:
        pe = PROCESSENTRY32()
        pe.dwSize = ctypes.sizeof(PROCESSENTRY32)
        if not kernel32.Process32First(snap, ctypes.byref(pe)):
            return []
        while True:
            name = pe.szExeFile.decode("ascii", "replace").lower()
            if name in WARBAND_EXE_NAMES:
                pid = int(pe.th32ProcessID)
                path = _query_exe_path(pid)
                if path is not None:
                    out.append((pid, path))
            if not kernel32.Process32Next(snap, ctypes.byref(pe)):
                break
    finally:
        kernel32.CloseHandle(snap)
    return out


def _query_exe_path(pid: int) -> Path | None:
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        handle = kernel32.OpenProcess(PROCESS_QUERY_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        buf = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(32768)
        kernel32.QueryFullProcessImageNameW.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            ctypes.c_wchar_p,
            ctypes.POINTER(wintypes.DWORD),
        ]
        kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return Path(buf.value)
    finally:
        kernel32.CloseHandle(handle)
    return None


def patch_pid(pid: int, exe_path: Path) -> str:
    """Disabled. WndProc subclass turned the 3D window black and the process exited."""
    return f"pid {pid} nopause disabled (subclass crashed Warband)"


def patch_warband_process(pid: int, exe_path: Path) -> str:
    return patch_pid(pid, Path(exe_path))
