# -*- coding: utf-8 -*-
"""WoR: FFI'li, WSE2 uyumlu lua51.dll (LuaJIT 2.1, x86) derleyicisi.

Oyunun lua51.dll'i LuaJIT f73e649 (relver 1734355927) + WSE2 yamalari:
  * lua_set_sandboxed_path_callback(L, cb): cb(const char*) -> malloc'li yol / NULL
    io.open/io.lines/io.input/output, loadfile, dofile, os.remove, os.rename,
    package.searchpath / require bu callback'ten gecer, sonuc free edilir.
  * os.execute, os.tmpname, io.popen, package.loadlib kaldirilmis.
  * FFI kapali.  <- bizim farkimiz: FFI acik ve package.preload.ffi kayitli.

Kullanim:  py -3 build_luajit_ffi.py   -> out\\lua51.dll
Kaynak:  %USERPROFILE%\\tools\\dl_luajit\\LuaJIT-f73e649...\\  (degistirilmez)
Derleme: %USERPROFILE%\\tools\\luajit_wor\\  (her seferinde bastan kopyalanir)
"""
import os, re, shutil, subprocess, sys

HOME = os.path.expanduser("~")
SRC_ROOT = os.path.join(HOME, "tools", "dl_luajit", "LuaJIT-f73e649a954b599fc184726c376476e7a5c439ca")
ZIG = os.path.join(HOME, "tools", "dl_zig", "zig-x86_64-windows-0.17.1", "zig.exe")
WORK = os.path.join(HOME, "tools", "luajit_wor")
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
TARGET = "x86-windows-gnu"


def run(args, cwd):
    print(">", " ".join(os.path.basename(a) if i == 0 else a for i, a in enumerate(args)))
    r = subprocess.run(args, cwd=cwd)
    if r.returncode:
        sys.exit("FAILED: %s" % args[0])


def patch(path, old, new, count=1):
    s = open(path, encoding="latin-1").read()
    n = s.count(old)
    assert n == count, "%s: anchor found %d times: %r" % (path, n, old[:60])
    open(path, "w", encoding="latin-1", newline="\n").write(s.replace(old, new))


def drop_cf(path, name):
    s = open(path, encoding="latin-1").read()
    i = s.index("LJLIB_CF(%s)\n{" % name)
    j = s.index("\n}\n", i) + 3
    open(path, "w", encoding="latin-1", newline="\n").write(s[:i] + s[j:])


SANDBOX_H = r'''/* WoR: WSE2 uyumlu yol sandbox'i. */
#ifndef _LJ_WOR_SANDBOX_H
#define _LJ_WOR_SANDBOX_H
#include <string.h>
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include "lj_obj.h"
typedef char *(*lua_SandboxPathCB)(const char *path);
/* Exe'nin (statik CRT, process heap) malloc'ladigi yolu dondurur; NULL = izin yok. */
static char *wor_sandbox(lua_State *L, const char *p)
{
  lua_SandboxPathCB cb = (lua_SandboxPathCB)G(L)->wor_sandbox_cb;
  if (cb) return cb(p);
  if (!p) return NULL;
  {
    size_t n = strlen(p) + 1;
    char *r = (char *)HeapAlloc(GetProcessHeap(), 0, n);
    if (r) memcpy(r, p, n);
    return r;
  }
}
static void wor_sandbox_free(char *p)
{
  if (p) HeapFree(GetProcessHeap(), 0, p);
}
#endif
'''


def apply_patches(src):
    P = lambda f: os.path.join(src, f)
    open(P("lj_wor_sandbox.h"), "w", newline="\n").write(SANDBOX_H)

    # callback global_State'te tutulur (tum thread/coroutine'ler icin ortak)
    patch(P("lj_obj.h"), "  GCRef gcroot[GCROOT_MAX];  /* GC roots. */\n} global_State;",
          "  GCRef gcroot[GCROOT_MAX];  /* GC roots. */\n  void *wor_sandbox_cb;\t/* WoR: WSE2 path sandbox callback. */\n} global_State;")
    patch(P("lj_api.c"), "/* -- Common helper functions --",
          "LUA_API void lua_set_sandboxed_path_callback(lua_State *L, void *cb)\n"
          "{\n  G(L)->wor_sandbox_cb = cb;\n}\n\n/* -- Common helper functions --")

    # io
    patch(P("lib_io.c"), '#include "lj_lib.h"\n', '#include "lj_lib.h"\n#include "lj_wor_sandbox.h"\n')
    patch(P("lib_io.c"),
          "  IOFileUD *iof = io_file_new(L);\n  iof->fp = fopen(fname, mode);\n  if (iof->fp == NULL)",
          "  IOFileUD *iof = io_file_new(L);\n  char *real = wor_sandbox(L, fname);\n"
          "  iof->fp = real ? fopen(real, mode) : NULL;\n  wor_sandbox_free(real);\n  if (iof->fp == NULL)")
    patch(P("lib_io.c"),
          "  IOFileUD *iof = io_file_new(L);\n  iof->fp = fopen(fname, mode);\n  return iof->fp",
          "  IOFileUD *iof = io_file_new(L);\n  char *real = wor_sandbox(L, fname);\n"
          "  iof->fp = real ? fopen(real, mode) : NULL;\n  wor_sandbox_free(real);\n  return iof->fp")
    drop_cf(P("lib_io.c"), "io_popen")

    # base: loadfile / dofile
    patch(P("lib_base.c"), '#include "lj_buf.h"\n', '#include "lj_buf.h"\n#include "lj_wor_sandbox.h"\n')
    patch(P("lib_base.c"),
          "  lua_settop(L, 3);  /* Ensure env arg exists. */\n"
          "  status = luaL_loadfilex(L, fname ? strdata(fname) : NULL,\n"
          "\t\t\t  mode ? strdata(mode) : NULL);\n",
          "  char *real;\n  lua_settop(L, 3);  /* Ensure env arg exists. */\n"
          "  real = wor_sandbox(L, fname ? strdata(fname) : NULL);\n"
          "  if (fname && !real) {\n    lua_pushnil(L);\n"
          "    lua_pushfstring(L, \"cannot open %s: access denied\", strdata(fname));\n    return 2;\n  }\n"
          "  status = luaL_loadfilex(L, real, mode ? strdata(mode) : NULL);\n  wor_sandbox_free(real);\n")
    patch(P("lib_base.c"),
          "  if (luaL_loadfile(L, fname ? strdata(fname) : NULL) != LUA_OK)\n    lua_error(L);\n",
          "  char *real = fname ? wor_sandbox(L, strdata(fname)) : NULL;\n  int st;\n"
          "  if (fname && !real)\n    lj_err_callermsg(L, \"cannot open file: access denied\");\n"
          "  st = luaL_loadfile(L, real);\n  wor_sandbox_free(real);\n"
          "  if (st != LUA_OK)\n    lua_error(L);\n")

    # os
    patch(P("lib_os.c"), '#include "lj_lib.h"\n', '#include "lj_lib.h"\n#include "lj_wor_sandbox.h"\n')
    patch(P("lib_os.c"),
          "  const char *filename = luaL_checkstring(L, 1);\n"
          "  return luaL_fileresult(L, remove(filename) == 0, filename);\n",
          "  const char *filename = luaL_checkstring(L, 1);\n"
          "  char *real = wor_sandbox(L, filename);\n"
          "  int ok = real && remove(real) == 0;\n  wor_sandbox_free(real);\n"
          "  return luaL_fileresult(L, ok, filename);\n")
    patch(P("lib_os.c"),
          "  const char *toname = luaL_checkstring(L, 2);\n"
          "  return luaL_fileresult(L, rename(fromname, toname) == 0, fromname);\n",
          "  const char *toname = luaL_checkstring(L, 2);\n"
          "  char *rf = wor_sandbox(L, fromname), *rt = wor_sandbox(L, toname);\n"
          "  int ok = rf && rt && rename(rf, rt) == 0;\n"
          "  wor_sandbox_free(rf); wor_sandbox_free(rt);\n"
          "  return luaL_fileresult(L, ok, fromname);\n")
    drop_cf(P("lib_os.c"), "os_execute")
    drop_cf(P("lib_os.c"), "os_tmpname")

    # package: searchpath sandbox, loadlib yok, ffi preload
    patch(P("lib_package.c"), '#include "lj_lib.h"\n', '#include "lj_lib.h"\n#include "lj_wor_sandbox.h"\n')
    patch(P("lib_package.c"),
          "    lua_remove(L, -2);  /* remove path template */\n"
          "    if (readable(filename))  /* does file exist and is readable? */\n"
          "      return filename;  /* return that file name */\n",
          "    lua_remove(L, -2);  /* remove path template */\n"
          "    {\n      char *real = wor_sandbox(L, filename);\n"
          "      if (real && readable(real)) {\n"
          "\tlua_pop(L, 1);\n\tlua_pushstring(L, real);\n\twor_sandbox_free(real);\n"
          "\treturn lua_tostring(L, -1);\n      }\n      wor_sandbox_free(real);\n    }\n")
    patch(P("lib_package.c"), '  { "loadlib",\tlj_cf_package_loadlib },\n', "")
    patch(P("lib_package.c"),
          '  luaL_findtable(L, LUA_REGISTRYINDEX, "_PRELOAD", 4);\n',
          '  luaL_findtable(L, LUA_REGISTRYINDEX, "_PRELOAD", 4);\n'
          '#if LJ_HASFFI\n  lua_pushcfunction(L, luaopen_ffi);\n  lua_setfield(L, -2, LUA_FFILIBNAME);\n#endif\n')


def main():
    for p in (SRC_ROOT, ZIG):
        assert os.path.exists(p), p
    if os.path.exists(WORK):
        shutil.rmtree(WORK)
    shutil.copytree(SRC_ROOT, WORK)
    src = os.path.join(WORK, "src")
    apply_patches(src)

    zcc = [ZIG, "cc"]
    # 1) minilua (yerel x64) -> dynasm
    run(zcc + ["-O1", "-o", "minilua.exe", "host/minilua.c"], src)
    run([os.path.join(src, "minilua.exe"), "../dynasm/dynasm.lua", "-LN",
         "-D", "WIN", "-D", "JIT", "-D", "FFI", "-D", "ENDIAN_LE", "-D", "FPU",
         "-o", "host/buildvm_arch.h", "vm_x86.dasc"], src)
    shutil.copy(os.path.join(WORK, ".relver"), os.path.join(src, "luajit_relver.txt"))
    run([os.path.join(src, "minilua.exe"), "host/genversion.lua"], src)

    # 2) buildvm hedef x86 olarak (yapi ofsetleri x86 olmali); WOW64'te calisir
    hosts = sorted(f for f in os.listdir(os.path.join(src, "host")) if f.startswith("buildvm") and f.endswith(".c"))
    run(zcc + ["-target", TARGET, "-O1", "-I.", "-I../dynasm", "-o", "buildvm.exe"]
        + ["host/" + f for f in hosts], src)
    libs = ["lib_base.c", "lib_math.c", "lib_bit.c", "lib_string.c", "lib_table.c", "lib_io.c",
            "lib_os.c", "lib_package.c", "lib_debug.c", "lib_jit.c", "lib_ffi.c", "lib_buffer.c"]
    bv = os.path.join(src, "buildvm.exe")
    run([bv, "-m", "peobj", "-o", "lj_vm.obj"], src)
    for mode, out in (("bcdef", "lj_bcdef.h"), ("ffdef", "lj_ffdef.h"), ("libdef", "lj_libdef.h"),
                      ("recdef", "lj_recdef.h"), ("vmdef", "jit/vmdef.lua")):
        run([bv, "-m", mode, "-o", out] + libs, src)
    run([bv, "-m", "folddef", "-o", "lj_folddef.h", "lj_opt_fold.c"], src)

    # 3) DLL
    cfiles = sorted(f for f in os.listdir(src) if f.endswith(".c") and (f.startswith("lj_") or f.startswith("lib_")))
    cflags = ["-target", TARGET, "-O2", "-fomit-frame-pointer", "-fno-stack-protector",
              "-fno-sanitize=all", "-march=pentium4", "-msse", "-msse2", "-mfpmath=sse",
              "-DLUA_BUILD_AS_DLL", "-D_CRT_SECURE_NO_DEPRECATE", "-U_FORTIFY_SOURCE",
              "-Wno-unused-function"]
    run(zcc + cflags + ["-shared", "-o", "lua51.dll"] + cfiles + ["lj_vm.obj"], src)

    os.makedirs(OUT, exist_ok=True)
    shutil.copy(os.path.join(src, "lua51.dll"), os.path.join(OUT, "lua51.dll"))
    jit_out = os.path.join(OUT, "jit")
    if os.path.exists(jit_out):
        shutil.rmtree(jit_out)
    shutil.copytree(os.path.join(src, "jit"), jit_out)
    print("OK ->", os.path.join(OUT, "lua51.dll"))


if __name__ == "__main__":
    main()
