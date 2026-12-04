"""
Motor de drops multiples para Yu-Gi-Oh! Forbidden Memories (SLUS-01411).

DISEÑO "MINIMAMENTE INVASIVO" (modelado sobre el Vanilla X5, que funciona):

  * El juego original sortea UNA carta al terminar el duelo (jal 0x80021810 en 0x80021C60)
    y la guarda en el baúl al salir de la pantalla de stats (jal 0x80021894 en 0x80021F14).
  * Este motor reemplaza SOLO esas dos instrucciones por saltos (j) a dos rutinas fijas:
      - Rutina 1: llama N veces al sorteo original y guarda los N resultados en un array.
                  Devuelve en $v0 la última carta (la que muestra la pantalla de stats).
      - Rutina 2: llama N veces a la función original de depósito, una por cada carta del array.
  * Las rutinas y sus datos viven en una zona de RAM que el vanilla deja en cero y que el juego
    no usa (la misma que usa el Vanilla X5): RAM 0x801AAC40.., archivo 0x19B440...
  * No hay código auto-modificable, ni despachador, ni flags de estado, ni se toca ninguna
    otra dirección del ejecutable (no se escribe en 0x801D5708, ni en strings, ni en tablas).

El motor anterior (despachador en 0x801DB430) tenía tres defectos que causaban cuelgues:
  1. Devolvía el control con $v0 pisado (0x800119B0 en lugar de la carta sorteada), con lo que
     la pantalla de stats recibía la "carta" 6576.
  2. Copiaba código en tiempo de ejecución a 0x80011B60 y lo ejecutaba (frágil en dynarec).
  3. Su código y su array estaban en 0x801DB430-0x801DBF30, una zona que el juego usa como buffer.
"""

import base64
import hashlib
import struct
import zlib
from typing import Dict, List, Optional

# --- Dirección RAM <-> offset en el archivo SLUS (cabecera PS-X EXE de 0x800 bytes) ---
LOAD_ADDRESS = 0x80010000
HEADER_SIZE = 0x800


def ram_to_off(ram: int) -> int:
    return ram - LOAD_ADDRESS + HEADER_SIZE


# --- Puntos de enganche del juego original ---
HOOK1_OFF = 0x012460            # RAM 0x80021C60: jal 0x80021810 (sortear carta)
HOOK1_VANILLA = (0x0C008604, 0x00008021)   # jal 0x80021810 ; addu $s0,$zero,$zero
HOOK1_RETURN_RAM = 0x80021C68   # instrucción siguiente al jal original
HOOK2_OFF = 0x012714            # RAM 0x80021F14: jal 0x80021894 (depositar carta en el baúl)
HOOK2_VANILLA = (0x0C008625, 0x00000000)   # jal 0x80021894 ; nop
HOOK2_RETURN_RAM = 0x8002209C   # epílogo de la función (lo que hacía "j 0x8002209C" tras el jal)
ROLL_FN_RAM = 0x80021810
DEPOSIT_FN_RAM = 0x80021894
STARCHIP_OFF = 0x0126DC         # nop en vanilla (+N starchips por duelo, opcional)

# --- Zona de RAM libre usada por el motor (la misma del Vanilla X5) ---
ENGINE_RAM = 0x801AAC40
FN1_RAM = ENGINE_RAM
FN2_RAM = ENGINE_RAM + 0x60
SCRATCH_RAM = ENGINE_RAM + 0xC0         # +0: $a0 guardado, +4: multiplicador (byte)
ARRAY_RAM = SCRATCH_RAM + 0x10          # hasta 100 cartas * 2 bytes
MAX_DROPS = 100
ENGINE_SPAN = (ARRAY_RAM + MAX_DROPS * 2) - ENGINE_RAM   # 0x1A8 bytes

# El ejecutable NO es el unico duenio de la zona 0x801AAC40: al empezar un duelo el juego carga el bloque de
# la arena (WA_MRG) sobre esa zona de RAM y pisa el motor. Vanilla X5 lo resuelve copiando su motor dentro de
# las 7 arenas (mismo contenido, +0x40 desde 0xBC1C00). La suite hace lo mismo.
ARENA_ENGINE_OFF = 0x0BC1C40
ARENA_STEP = 0x75800
NUM_ARENAS = 7
MULT_OFF = ram_to_off(SCRATCH_RAM + 4)

# Contenido que el WA_MRG vanilla (y BellzMod 1.2/1.3) trae en esa zona de cada arena (301 bytes distintos de cero,
# identicos en las 7 arenas). Vanilla X5 lo sobrescribe con su motor y funciona, asi que es una zona segura.
# Si la zona tiene cualquier otra cosa (datos de otro mod, otro motor), la suite NO la pisa y avisa.
VANILLA_ARENA_ZONE_SHA1 = "b198fece28b36f4b409007e73428a018597aeb9a"
# Bytes originales (vanilla) de esa zona, comprimidos. Sirven para QUITAR el motor de una base que ya lo trae.
# Se verifica con el sha1 de arriba; si no coincide no se usa.
_VANILLA_ARENA_ZONE_B64 = ""

# --- Motor del Vanilla X5 (GA36-MB), copiado tal cual, SOLO para x5 -------------------------------------------
# Es el motor que se ha jugado mucho en ReARMed r26. La suite no lo modifica: aplica exactamente los mismos bytes que
# el X5 cambia respecto al juego original (5 puntos del SLUS + zona 0x19B440..0x19B6DC + copia en las 7 arenas desde
# WA 0xBC1C00). Para poder quitarlo guarda tambien los bytes vanilla de esos mismos rangos.
# Credito del codigo del motor: autor del Vanilla X5 (GA36-MB).
X5_SLUS_RUNS = [(0x12034, 0x1203C), (0x12044, 0x12048), (0x1246C, 0x12474), (0x12710, 0x12718),
                (0x285FC, 0x28607), (0x19B440, 0x19B6DC)]
X5_ARENA_OFF = 0x0BC1C00
X5_ARENA_SPAN = 0x2F0
X5_MULTIPLIER = 5
# El X5 tambien cambia 1 byte suelto en el WA_MRG (arena 1, script): (offset, valor vanilla, valor X5). Se replica para que
# el resultado sea identico al X5 original; su funcion exacta no esta documentada.
X5_WA_BYTES = [(0x0BC17E4, 0x00, 0x06)]
_X5_BLOB_B64 = ""
_X5_CACHE: dict = {}

# Zona de RAM libre que se limpia al quitar el motor de la suite (el vanilla la deja en cero hasta 0x400 bytes).
ENGINE_ZONE_LIMIT = 0x400


def _x5_data() -> dict:
    """{'runs': [(off, vanilla_bytes, x5_bytes)], 'arena_vanilla': bytes, 'arena_x5': bytes}"""
    if not _X5_CACHE:
        blob = zlib.decompress(base64.b64decode(_X5_BLOB_B64))
        pos = 0
        runs = []
        for a, b in X5_SLUS_RUNS:
            n = b - a
            runs.append((a, blob[pos:pos + n], blob[pos + n:pos + 2 * n]))
            pos += 2 * n
        _X5_CACHE['runs'] = runs
        _X5_CACHE['arena_vanilla'] = blob[pos:pos + X5_ARENA_SPAN]
        _X5_CACHE['arena_x5'] = blob[pos + X5_ARENA_SPAN:pos + 2 * X5_ARENA_SPAN]
        assert len(_X5_CACHE['arena_x5']) == X5_ARENA_SPAN
    return _X5_CACHE


# Registros
_AT, _V0, _V1, _A0, _A1, _S0 = 1, 2, 3, 4, 5, 16


def _i(op: int, rs: int, rt: int, imm: int) -> int:
    return (op << 26) | (rs << 21) | (rt << 16) | (imm & 0xFFFF)


def _hi(addr: int) -> int:
    return ((addr + 0x8000) >> 16) & 0xFFFF


def _lo(addr: int) -> int:
    return addr & 0xFFFF


def _j(addr: int) -> int:
    return 0x08000000 | ((addr & 0x0FFFFFFF) >> 2)


def _br(op: int, rs: int, rt: int, frm: int, to: int) -> int:
    """beq/bne entre índices de instrucción `frm` y `to` de la misma rutina."""
    return _i(op, rs, rt, to - frm - 1)


def _build_fn1() -> List[int]:
    """Rutina 1 (post-duelo): N sorteos -> array; $v0 = último sorteo; vuelve a 0x80021C68."""
    hi_s, hi_a = _hi(SCRATCH_RAM), _hi(ARRAY_RAM)
    code = [
        _i(0x0F, 0, _AT, hi_s),                  # 0  lui  $at, hi(scratch)
        _i(0x2B, _AT, _A0, _lo(SCRATCH_RAM)),    # 1  sw   $a0, scratch+0($at)   ; guarda la selección de pool
        _i(0x0F, 0, _AT, hi_s),                  # 2  lui  $at, hi(scratch)
        _i(0x09, 0, _S0, 0),                     # 3  addiu $s0, $zero, 0        ; i = 0
        0,                                       # 4  nop
        _i(0x24, _AT, _V1, _lo(SCRATCH_RAM + 4)),  # 5  loop: lbu $v1, mult
        _i(0x23, _AT, _A0, _lo(SCRATCH_RAM)),    # 6  lw   $a0, scratch+0($at)
        0,                                       # 7  nop
        0,                                       # 8  beq  $v1,$s0,fin (se completa abajo)
        0,                                       # 9  nop
        0,                                       # 10 jal  roll (se completa abajo)
        0,                                       # 11 nop
        _i(0x0F, 0, _AT, hi_a),                  # 12 lui  $at, hi(array)
        _i(0x09, _AT, _AT, _lo(ARRAY_RAM)),      # 13 addiu $at,$at,lo(array)
        0x00300821,                              # 14 addu $at,$at,$s0
        0x00300821,                              # 15 addu $at,$at,$s0
        _i(0x29, _AT, _V0, 0),                   # 16 sh   $v0, 0($at)           ; array[i] = carta
        _i(0x0F, 0, _AT, hi_s),                  # 17 lui  $at, hi(scratch)
        0,                                       # 18 beq  $zero,$zero,loop (se completa abajo)
        _i(0x09, _S0, _S0, 1),                   # 19 addiu $s0,$s0,1            ; i++ (delay slot)
        _i(0x09, 0, _S0, 0),                     # 20 fin: addiu $s0,$zero,0     ; como el original
        _j(HOOK1_RETURN_RAM),                    # 21 j    0x80021C68
        0,                                       # 22 nop
    ]
    code[8] = _br(4, _V1, _S0, 8, 20)
    code[10] = 0x0C000000 | ((ROLL_FN_RAM & 0x0FFFFFFF) >> 2)
    code[18] = _br(4, 0, 0, 18, 5)
    return code


def _build_fn2() -> List[int]:
    """Rutina 2 (salida de stats): deposita cada carta del array con la función original."""
    hi_s, hi_a = _hi(SCRATCH_RAM), _hi(ARRAY_RAM)
    code = [
        0,                                       # 0  nop
        0,                                       # 1  nop
        _i(0x09, 0, _AT, 1),                     # 2  addiu $at,$zero,1          ; k = 1
        _i(0x0F, 0, _A1, hi_a),                  # 3  loop: lui $a1, hi(array)
        _i(0x09, _A1, _A1, _lo(ARRAY_RAM - 2)),  # 4  addiu $a1,$a1,lo(array-2)
        0x00A12821,                              # 5  addu $a1,$a1,$at
        0x00A12821,                              # 6  addu $a1,$a1,$at
        _i(0x21, _A1, _A0, 0),                   # 7  lh   $a0, 0($a1)           ; array[k-1]
        0,                                       # 8  nop
        0x0C000000 | ((DEPOSIT_FN_RAM & 0x0FFFFFFF) >> 2),  # 9 jal deposit
        0,                                       # 10 nop
        _i(0x0F, 0, _A1, hi_s),                  # 11 lui  $a1, hi(scratch)
        _i(0x24, _A1, _V0, _lo(SCRATCH_RAM + 4)),  # 12 lbu $v0, mult
        0,                                       # 13 nop (hueco de carga del lbu: en R3000 el valor nuevo no esta disponible aun)
        0,                                       # 14 bne  $v0,$at,loop (se completa abajo)
        _i(0x09, _AT, _AT, 1),                   # 15 addiu $at,$at,1            ; k++ (delay slot)
        _j(HOOK2_RETURN_RAM),                    # 16 j    0x8002209C
        0,                                       # 17 nop
    ]
    code[14] = _br(5, _V0, _AT, 14, 3)
    return code


FN1_WORDS = _build_fn1()
FN2_WORDS = _build_fn2()
assert len(FN1_WORDS) * 4 <= 0x60 and len(FN2_WORDS) * 4 <= 0x60
HOOK1_WORD = _j(FN1_RAM)
HOOK2_WORD = _j(FN2_RAM)


class EngineConflictError(RuntimeError):
    """El ejecutable base ya tiene otro motor de drops (p. ej. Vanilla X5) o código en la zona libre."""


def _words(data: bytes, off: int, n: int) -> tuple:
    return struct.unpack_from('<%dI' % n, data, off)


class EnginePatchManager:
    """Aplica y valida el motor de drops múltiples."""

    ENGINE_VANILLA = "vanilla"      # ganchos originales y zona libre en cero: se puede instalar
    ENGINE_INSTALLED = "installed"  # ya está este motor (se actualiza solo el multiplicador)
    ENGINE_FOREIGN = "foreign"      # otro motor / código: NO se toca
    ENGINE_X5 = "x5"                # Vanilla X5 completo (idéntico byte a byte): se puede quitar
    ENGINE_LEGACY = "legacy"        # versión anterior de ESTE motor (mismos ganchos, código distinto): se puede quitar

    @staticmethod
    def detect_state(exe: bytes) -> str:
        if len(exe) < ram_to_off(ENGINE_RAM + ENGINE_SPAN) or len(exe) < HOOK2_OFF + 8:
            return EnginePatchManager.ENGINE_FOREIGN
        h1 = _words(exe, HOOK1_OFF, 2)
        h2 = _words(exe, HOOK2_OFF, 2)
        area = bytes(exe[ram_to_off(ENGINE_RAM):ram_to_off(ENGINE_RAM) + ENGINE_SPAN])
        if h1 == HOOK1_VANILLA and h2 == HOOK2_VANILLA and not any(area):
            return EnginePatchManager.ENGINE_VANILLA
        if h1 == (HOOK1_WORD, 0) and h2 == (HOOK2_WORD, 0):
            if EnginePatchManager._code_matches(exe):
                return EnginePatchManager.ENGINE_INSTALLED
            return EnginePatchManager.ENGINE_LEGACY
        if EnginePatchManager.x5_state(exe) == "x5":
            return EnginePatchManager.ENGINE_X5
        return EnginePatchManager.ENGINE_FOREIGN

    @staticmethod
    def x5_state(exe: bytes) -> str:
        """'x5' si TODOS los rangos del X5 son los suyos, 'vanilla' si todos son los del juego original, 'other' si no."""
        if len(exe) < X5_SLUS_RUNS[-1][1]:
            return "other"
        runs = _x5_data()['runs']
        if all(bytes(exe[off:off + len(x5)]) == x5 for off, _v, x5 in runs):
            return "x5"
        if all(bytes(exe[off:off + len(v)]) == v for off, v, _x in runs):
            return "vanilla"
        return "other"

    @staticmethod
    def _code_matches(exe: bytes) -> bool:
        o1, o2 = ram_to_off(FN1_RAM), ram_to_off(FN2_RAM)
        return (_words(exe, o1, len(FN1_WORDS)) == tuple(FN1_WORDS)
                and _words(exe, o2, len(FN2_WORDS)) == tuple(FN2_WORDS))

    @staticmethod
    def apply_drop_engine(
        target_exe: bytearray,
        drop_multiplier: int = 5,
        starchip_bonus: int = 0,
    ) -> int:
        """
        Instala el motor (1..100 cartas por duelo). Devuelve el número de parches escritos.
        Lanza EngineConflictError si el ejecutable ya tiene otro motor o código en la zona libre.
        """
        state = EnginePatchManager.detect_state(bytes(target_exe))
        if state in (EnginePatchManager.ENGINE_FOREIGN, EnginePatchManager.ENGINE_X5, EnginePatchManager.ENGINE_LEGACY):
            raise EngineConflictError(
                "El ejecutable base ya tiene un motor de drops distinto (p. ej. Vanilla X5) o "
                "código en la zona 0x801AAC40. No se aplica el motor para no romper esa base."
            )
        count = max(1, min(MAX_DROPS, int(drop_multiplier)))
        patches = 0
        if state == EnginePatchManager.ENGINE_VANILLA:
            o1, o2 = ram_to_off(FN1_RAM), ram_to_off(FN2_RAM)
            struct.pack_into('<%dI' % len(FN1_WORDS), target_exe, o1, *FN1_WORDS)
            struct.pack_into('<%dI' % len(FN2_WORDS), target_exe, o2, *FN2_WORDS)
            struct.pack_into('<2I', target_exe, HOOK1_OFF, HOOK1_WORD, 0)
            struct.pack_into('<2I', target_exe, HOOK2_OFF, HOOK2_WORD, 0)
            patches += 4
        target_exe[MULT_OFF] = count
        patches += 1
        if starchip_bonus > 0 and struct.unpack_from('<I', target_exe, STARCHIP_OFF)[0] == 0:
            # addiu $v1,$v1,N  (en el hueco de carga antes del addu; ver 0x80021ED8)
            struct.pack_into('<I', target_exe, STARCHIP_OFF, _i(0x09, _V1, _V1, min(starchip_bonus, 0x7FFF)))
            patches += 1
        return patches

    @staticmethod
    def arena_regions() -> List[tuple]:
        """Rangos del WA_MRG donde va la copia del motor (una por arena)."""
        return [(ARENA_ENGINE_OFF + a * ARENA_STEP, ARENA_ENGINE_OFF + a * ARENA_STEP + ENGINE_SPAN,
                 "copia del motor en la arena %d" % (a + 1)) for a in range(NUM_ARENAS)]

    @staticmethod
    def apply_arena_overlays(wa: bytearray, exe: bytes, skipped: Optional[list] = None) -> int:
        """Copia el motor (tal como esta en el ejecutable) a las 7 arenas. Devuelve cuantas copias escribio.

        Solo escribe en una arena si esa zona esta en cero, ya contiene el motor, o contiene exactamente el relleno
        del WA_MRG vanilla (VANILLA_ARENA_ZONE_SHA1). Si tiene otros datos NO la toca y, si se pasa `skipped`,
        anade (n_arena, bytes_no_cero) a la lista."""
        if EnginePatchManager.detect_state(bytes(exe)) != EnginePatchManager.ENGINE_INSTALLED:
            return 0
        code = bytes(exe[ram_to_off(ENGINE_RAM):ram_to_off(ENGINE_RAM) + ENGINE_SPAN])
        n = 0
        for a, (s_, e_, _d) in enumerate(EnginePatchManager.arena_regions()):
            if e_ > len(wa):
                if skipped is not None:
                    skipped.append((a + 1, -1))
                continue
            cur = bytes(wa[s_:e_])
            # `arena_has_engine`: la arena ya lleva una copia de ESTE motor (p. ej. una ISO generada antes por la suite)
            # pero con otro multiplicador/scratch: hay que actualizarla, si no el juego carga la arena con el
            # multiplicador viejo (la copia de la arena pisa la del ejecutable al empezar el duelo).
            if (cur == code or not any(cur) or hashlib.sha1(cur).hexdigest() == VANILLA_ARENA_ZONE_SHA1
                    or EnginePatchManager.arena_has_engine(cur)):
                wa[s_:e_] = code
                n += 1
            elif skipped is not None:
                skipped.append((a + 1, sum(1 for b in cur if b)))
        return n

    @staticmethod
    def vanilla_arena_zone() -> bytes:
        """Contenido original de la zona del motor en cada arena (0x198 bytes)."""
        data = zlib.decompress(base64.b64decode(_VANILLA_ARENA_ZONE_B64))
        if len(data) != ENGINE_SPAN or hashlib.sha1(data).hexdigest() != VANILLA_ARENA_ZONE_SHA1:
            raise RuntimeError("La zona vanilla embebida de las arenas no coincide con su sha1.")
        return data

    @staticmethod
    def arena_has_engine(chunk: bytes) -> bool:
        """True si `chunk` (0x198 bytes de una arena) lleva la copia de ESTE motor."""
        n1, n2 = len(FN1_WORDS) * 4, len(FN2_WORDS) * 4
        return (len(chunk) >= 0x60 + n2
                and chunk[:n1] == struct.pack('<%dI' % len(FN1_WORDS), *FN1_WORDS)
                and chunk[0x60:0x60 + n2] == struct.pack('<%dI' % len(FN2_WORDS), *FN2_WORDS))

    @staticmethod
    def apply_x5_engine(exe: bytearray, wa: Optional[bytearray] = None, skipped: Optional[list] = None) -> int:
        """Instala el motor del Vanilla X5 (x5 fijo) sobre una base vanilla. Devuelve nº de parches escritos.
        Lanza EngineConflictError si la base ya tiene cualquier otro motor/código en esos rangos."""
        st = EnginePatchManager.x5_state(bytes(exe))
        if st == "x5":
            return 0
        if st != "vanilla" or EnginePatchManager.detect_state(bytes(exe)) not in (
                EnginePatchManager.ENGINE_VANILLA,):
            raise EngineConflictError(
                "El ejecutable base no está en estado vanilla en los puntos que usa el motor del Vanilla X5 "
                "(ya tiene otro motor o cambios allí). No se instala para no romper esa base.")
        data = _x5_data()
        patches = 0
        for off, _v, x5 in data['runs']:
            exe[off:off + len(x5)] = x5
            patches += 1
        if wa is not None:
            for off, v, x in X5_WA_BYTES:
                if off < len(wa) and wa[off] in (v, x):
                    wa[off] = x
                    patches += 1
                elif skipped is not None:
                    skipped.append((0, wa[off] if off < len(wa) else -1))
            for a in range(NUM_ARENAS):
                s_ = X5_ARENA_OFF + a * ARENA_STEP
                e_ = s_ + X5_ARENA_SPAN
                if e_ > len(wa):
                    if skipped is not None:
                        skipped.append((a + 1, -1))
                    continue
                cur = bytes(wa[s_:e_])
                if cur == data['arena_x5'] or cur == data['arena_vanilla'] or not any(cur):
                    wa[s_:e_] = data['arena_x5']
                    patches += 1
                elif skipped is not None:
                    skipped.append((a + 1, sum(1 for b in cur if b)))
        return patches

    @staticmethod
    def x5_regions() -> List[tuple]:
        # Se unen los rangos separados por <= 16 bytes: el informe de diferencias (diff_guard) también los une.
        merged: List[list] = []
        for a, b in sorted(X5_SLUS_RUNS):
            if merged and a - merged[-1][1] <= 16:
                merged[-1][1] = max(merged[-1][1], b)
            else:
                merged.append([a, b])
        return [(a, b, "motor Vanilla X5") for a, b in merged]

    @staticmethod
    def x5_arena_regions() -> List[tuple]:
        return ([(X5_ARENA_OFF + a * ARENA_STEP, X5_ARENA_OFF + a * ARENA_STEP + X5_ARENA_SPAN,
                  "copia del motor X5 en la arena %d" % (a + 1)) for a in range(NUM_ARENAS)]
                + [(off, off + 1, "byte suelto del motor X5 (arena 1)") for off, _v, _x in X5_WA_BYTES])

    @staticmethod
    def remove_engine(exe: bytearray, wa: Optional[bytearray] = None, skipped: Optional[list] = None) -> dict:
        """
        Quita el motor de drops de la base y la deja como el juego original. Reconoce:
          * 'installed' / 'legacy': el motor de la suite (actual o versión anterior, mismos ganchos):
            restaura los dos ganchos vanilla y pone a cero la zona libre (hasta el último byte no nulo,
            máx. ENGINE_ZONE_LIMIT; en el vanilla esa zona es cero). En el WA_MRG restaura la zona de las arenas
            que llevan la copia del motor.
          * 'x5': el motor del Vanilla X5 completo, idéntico al original: restaura los rangos vanilla del SLUS y
            la zona de cada arena.
        Un motor desconocido ('foreign') NO se toca. Devuelve {'state','slus_restored','arenas_restored'};
        `skipped` recibe (n_arena, bytes_no_cero) de las arenas con contenido que no se reconoce (se dejan tal cual).
        """
        state = EnginePatchManager.detect_state(bytes(exe))
        result = {"state": state, "slus_restored": False, "arenas_restored": 0}
        if state == EnginePatchManager.ENGINE_FOREIGN:
            return result
        if state in (EnginePatchManager.ENGINE_INSTALLED, EnginePatchManager.ENGINE_LEGACY):
            struct.pack_into('<2I', exe, HOOK1_OFF, *HOOK1_VANILLA)
            struct.pack_into('<2I', exe, HOOK2_OFF, *HOOK2_VANILLA)
            o = ram_to_off(ENGINE_RAM)
            end = o + ENGINE_ZONE_LIMIT
            last = max([i for i in range(o, min(end, len(exe))) if exe[i]] or [o + ENGINE_SPAN - 1])
            exe[o:max(o + ENGINE_SPAN, last + 1)] = bytes(max(ENGINE_SPAN, last + 1 - o))
            result["slus_restored"] = True
        elif state == EnginePatchManager.ENGINE_X5:
            for off, v, _x in _x5_data()['runs']:
                exe[off:off + len(v)] = v
            result["slus_restored"] = True
        if wa is not None:
            vanilla = EnginePatchManager.vanilla_arena_zone()
            x5 = _x5_data()
            if state == EnginePatchManager.ENGINE_X5:
                for off, v, x in X5_WA_BYTES:
                    if off < len(wa) and wa[off] == x:
                        wa[off] = v
            for a in range(NUM_ARENAS):
                s_ = ARENA_ENGINE_OFF + a * ARENA_STEP
                e_ = s_ + ENGINE_SPAN
                sx = X5_ARENA_OFF + a * ARENA_STEP
                ex = sx + X5_ARENA_SPAN
                if ex > len(wa):
                    continue
                cur_x5 = bytes(wa[sx:ex])
                cur = bytes(wa[s_:e_])
                if state == EnginePatchManager.ENGINE_X5 and cur_x5 == x5['arena_x5']:
                    wa[sx:ex] = x5['arena_vanilla']
                    result["arenas_restored"] += 1
                elif state != EnginePatchManager.ENGINE_X5 and EnginePatchManager.arena_has_engine(cur):
                    wa[s_:e_] = vanilla
                    result["arenas_restored"] += 1
                elif cur != vanilla and cur_x5 != x5['arena_vanilla'] and skipped is not None:
                    skipped.append((a + 1, sum(1 for b in cur if b)))
        return result

    @staticmethod
    def engine_regions() -> List[tuple]:
        """Rangos del SLUS (offset inicio, fin, descripción) que el motor puede modificar."""
        return [
            (HOOK1_OFF, HOOK1_OFF + 8, "gancho 1 (sorteo post-duelo)"),
            (HOOK2_OFF, HOOK2_OFF + 8, "gancho 2 (depósito en el baúl)"),
            (STARCHIP_OFF, STARCHIP_OFF + 4, "bono opcional de starchips"),
            (ram_to_off(ENGINE_RAM), ram_to_off(ENGINE_RAM) + ENGINE_ZONE_LIMIT, "rutinas y datos del motor (zona libre)"),
        ] + EnginePatchManager.x5_regions()

    @staticmethod
    def validate_memory_integrity(target_exe: bytes, express_exe: bytes = b"") -> dict:
        """Comprueba que el motor está completo y coherente en el ejecutable."""
        results: Dict[str, object] = {}
        state = EnginePatchManager.detect_state(target_exe)
        results["engine_installed"] = (state == EnginePatchManager.ENGINE_INSTALLED)
        if state != EnginePatchManager.ENGINE_INSTALLED:
            results["engine_state"] = state
            return results
        results["post_duel_hook_ok"] = _words(target_exe, HOOK1_OFF, 1)[0] == HOOK1_WORD
        results["victory_hook_ok"] = _words(target_exe, HOOK2_OFF, 1)[0] == HOOK2_WORD
        results["engine_code_ok"] = EnginePatchManager._code_matches(target_exe)
        mult = target_exe[MULT_OFF]
        results["drop_multiplier"] = mult
        results["drop_multiplier_valid"] = (1 <= mult <= MAX_DROPS)
        return results

    @staticmethod
    def validate_full_build(exe_bytes: bytes, wa_bytes: bytes) -> dict:
        """
        Validación pre-compilación:
          1. Cabecera PS-X EXE
          2. Motor de drops (si está instalado) coherente
          3. Tablas de drop del WA_MRG (39 duelistas, 4 pools de 2048)
        """
        results = EnginePatchManager.validate_memory_integrity(exe_bytes)
        if results.get("engine_installed") and len(wa_bytes) >= ARENA_ENGINE_OFF + (NUM_ARENAS - 1) * ARENA_STEP + ENGINE_SPAN:
            code = bytes(exe_bytes[ram_to_off(ENGINE_RAM):ram_to_off(ENGINE_RAM) + ENGINE_SPAN])
            results["engine_in_arenas_ok"] = all(bytes(wa_bytes[s_:e_]) == code for s_, e_, _d in EnginePatchManager.arena_regions())
        results["ps1_exe_header_valid"] = (exe_bytes[:8] == b"PS-X EXE")
        results["exe_size_sufficient"] = (len(exe_bytes) >= 0x1CC800)

        DROP_BASE = 0x00E9B000
        STRIDE = 0x1800
        if len(wa_bytes) >= DROP_BASE + 39 * STRIDE:
            is_16bit = False
            if len(exe_bytes) >= 0x01205C:
                is_16bit = (struct.unpack_from('<I', exe_bytes, 0x012058)[0] == 0x96020000)

            results["drop_format_16bit"] = is_16bit
            valid_duelists = 0
            for d in range(39):
                base = DROP_BASE + d * STRIDE
                if is_16bit:
                    p_sums = [
                        sum(struct.unpack_from('<722H', wa_bytes, base + off))
                        for off in [0x0000, 0x05B4, 0x0B68, 0x111C]
                    ]
                else:
                    p_sums = [
                        sum(wa_bytes[base + off: base + off + 722])
                        for off in [0x0000, 0x02D2, 0x05B4, 0x0886]
                    ]
                if p_sums == [2048, 2048, 2048, 2048]:
                    valid_duelists += 1

            results["duelist_drop_pools_valid"] = (valid_duelists == 39)
            results["valid_drop_duelists_count"] = valid_duelists
        else:
            results["duelist_drop_pools_valid"] = False

        return results
