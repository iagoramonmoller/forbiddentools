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

import hashlib
import struct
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
# Los bytes originales de esa zona NO van en el repositorio: para QUITAR el motor de una base que ya lo trae se leen de la
# imagen original (Vanilla) cargada y se aceptan solo si su sha1 es el de arriba.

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
# Huellas (sha1) de lo que el X5 cambia: NO se guardan bytes del juego ni del motor. Sirven para RECONOCER una base con X5
# y para aceptar la imagen original como referencia al quitarlo (los bytes vanilla se leen de ella).
# (offset, largo, sha1 del trozo vanilla, sha1 del trozo X5), en el orden de X5_SLUS_RUNS.
X5_RUN_HASHES = (
    (0x12034, 8, 'd10715f7b1d59ed2bb3b71250223c6b244237636', 'ef851191e3ee7408d69fd48fd8eb57597b2dc683'),
    (0x12044, 4, 'feb69591410142bbb77fa24464ab32d5d976fb29', '9069ca78e7450a285173431b3e52c5c25299e473'),
    (0x1246C, 8, '5a374e938da991eff7da06c8716129a8458e1d27', 'a1c23ccdc524a11ca87e69ee724343d89fbc3456'),
    (0x12710, 8, 'df36c922ff8d69382de70ab7a3fda16e0aa99921', '65035cc85a409f34c8aa12a70b28e78a61794305'),
    (0x285FC, 11, 'f558395d4c136a1b6f54299b2884078729dc0fac', '46f91a8b1bf51214255904629e6e21a03fd72c79'),
    (0x19B440, 668, '3f98655ef3e442d4c16ec5d19492d1883b5f31c7', '95396c8ff663c9ab83b308f165672157c3a12f31'),
)
X5_ARENA_VANILLA_SHA1 = '4b66beab38d464628f65ba2c613877a26291894b'
X5_ARENA_X5_SHA1 = 'c826cd21d7d3175a6d2be0fe20c3ebb816e4f4d9'
assert [(o, e - o) for o, e in X5_SLUS_RUNS] == [(o, n) for o, n, _v, _x in X5_RUN_HASHES]


def _sha1(b: bytes) -> str:
    return hashlib.sha1(bytes(b)).hexdigest()


# Zona de RAM libre que se limpia al quitar el motor de la suite (el vanilla la deja en cero hasta 0x400 bytes).
ENGINE_ZONE_LIMIT = 0x400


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


# --- «<duelista> Booster Pack» (solo multiplicador > 1) -------------------------------------------------------
# La pantalla de resultados (SPOILS) muestra UNA carta: gDuel_wSelectedCardID = lo que devuelve la rutina 1 (con el motor es
# solo visual: la rutina 2 deposita el array). Con multiplicador > 1 la rutina 1 salta a FN3, que devuelve un id ficticio
# (BOOSTER_ID, sin carta: la tabla de nombres 0x801D5800 tiene los slots 723..801 vacios) y apunta ese slot a un texto
# «<nombre del duelista> Booster Pack» armado en RAM. Con x1 no se ejecuta nada de esto (el drop sigue como en el Vanilla).
# FN3, su sufijo y el buffer van en la cola libre del SLUS (0x801D8F2C..0x801D8FFF, ceros en el original, justo antes de la
# tabla de glifos 0x801D9000), no en la zona 0x801AAC40: esa zona se copia entera a las arenas y no queda sitio. Esa cola era
# margen para alargar nombres de cartas: core/cards.py baja su techo (SLUS_NAMES_MAX_OFFSET) a 0x1C972C = esta rutina.
BOOSTER_ID = 723
BOOSTER_CODE_RAM = 0x801D8F2C
BOOSTER_SUFFIX_RAM = 0x801D8FCC
BOOSTER_BUF_RAM = 0x801D8FDC
BOOSTER_BUF_SIZE = 0x24                   # el nombre de duelista mas largo del Vanilla mide 19 glifos: 19 + sufijo (14, con FF) = 33
BOOSTER_END_RAM = BOOSTER_BUF_RAM + BOOSTER_BUF_SIZE
NAMES_BASE = 0x801D0000                   # los u16 de la tabla de nombres son relativos a esta base
NAMES_TABLE_RAM = 0x801D5800
DUELIST_SLOT0 = 808                       # slot de la tabla del duelista id 0 (id 1 = «Simon Muran»)
OPPONENT_ID_RAM = 0x8009B361              # gDuel_bOpponentID (s8)
NUM_DUELISTS = 39
# Glifos de « Booster Pack» (codigo de glifo = indice de la tabla 0x801D9000) + FF. Los nombres del juego van en
# minusculas/mayusculas mezcladas, asi que el sufijo tambien.
BOOSTER_SUFFIX = bytes([0x00, 0x2D, 0x04, 0x04, 0x07, 0x02, 0x01, 0x08, 0x00, 0x2F, 0x03, 0x0F, 0x16, 0xFF])


def _build_fn3() -> List[int]:
    """Rutina 3 (solo x>1): arma «<duelista> Booster Pack», apunta el slot BOOSTER_ID a ese texto y devuelve $v0 = BOOSTER_ID.
    Entra con $v1 = multiplicador y $v0 = último sorteo; si no aplica (x1 o id de duelista fuera de 1..39) sale con $v0 intacto."""
    T0, T1, T2, T3, T4, T5, T6, T7 = 8, 9, 10, 11, 12, 13, 14, 15
    slot = NAMES_TABLE_RAM + 2 * BOOSTER_ID
    tab = NAMES_TABLE_RAM + 2 * DUELIST_SLOT0
    buf_off = BOOSTER_BUF_RAM - NAMES_BASE
    assert 0 < buf_off <= 0xFFFF and _lo(tab) == tab & 0xFFFF and tab & 0x8000 == 0 and slot & 0x8000 == 0
    c = [0] * 40
    RET, L1, L2, L3 = 38, 18, 26, 28
    c[0] = _i(0x0B, _V1, _AT, 2)                              # sltiu $at,$v1,2        ; x1 -> nada
    c[1] = _br(5, _AT, 0, 1, RET)                             # bne   $at,$zero,ret
    c[3] = _i(0x0F, 0, T0, _hi(OPPONENT_ID_RAM))              # lui   $t0,hi(opp)
    c[4] = _i(0x20, T0, T1, _lo(OPPONENT_ID_RAM))             # lb    $t1,lo(opp)($t0)
    c[6] = _i(0x09, T1, T3, -1)                               # addiu $t3,$t1,-1
    c[7] = _i(0x0B, T3, _AT, NUM_DUELISTS)                    # sltiu $at,$t3,39       ; id 1..39
    c[8] = _br(4, _AT, 0, 8, RET)                             # beq   $at,$zero,ret
    c[9] = (T1 << 16) | (T1 << 11) | (1 << 6)                 # sll   $t1,$t1,1       (delay slot)
    c[10] = _i(0x0F, 0, T2, _hi(tab))                         # lui   $t2,hi(tabla+2*808)
    c[11] = (T2 << 21) | (T1 << 16) | (T2 << 11) | 0x21         # addu  $t2,$t2,$t1
    c[12] = _i(0x25, T2, T2, _lo(tab))                        # lhu   $t2,lo(tab)($t2) ; offset del nombre
    c[13] = _i(0x0F, 0, T3, NAMES_BASE >> 16)                 # lui   $t3,0x801D
    c[14] = (T2 << 21) | (T3 << 16) | (T2 << 11) | 0x21       # addu  $t2,$t2,$t3      ; puntero al nombre
    c[15] = _i(0x0F, 0, T4, NAMES_BASE >> 16)                 # lui   $t4,0x801D
    c[16] = _i(0x0D, T4, T4, buf_off)                         # ori   $t4,$t4,buf
    c[17] = _i(0x09, 0, T7, 0xFF)                             # addiu $t7,$zero,0xFF
    c[18] = _i(0x24, T2, T5, 0)                               # L1: lbu $t5,0($t2)
    c[20] = _br(4, T5, T7, 20, L2)                            # beq   $t5,$t7,L2
    c[22] = _i(0x28, T4, T5, 0)                               # sb    $t5,0($t4)
    c[23] = _i(0x09, T2, T2, 1)                               # addiu $t2,$t2,1
    c[24] = _br(4, 0, 0, 24, L1)                              # b     L1
    c[25] = _i(0x09, T4, T4, 1)                               # addiu $t4,$t4,1        (delay slot)
    c[26] = _i(0x0F, 0, T6, _hi(BOOSTER_SUFFIX_RAM))          # L2: lui $t6,hi(sufijo)
    c[27] = _i(0x09, T6, T6, _lo(BOOSTER_SUFFIX_RAM))         # addiu $t6,$t6,lo(sufijo)
    c[28] = _i(0x24, T6, T5, 0)                               # L3: lbu $t5,0($t6)
    c[30] = _i(0x28, T4, T5, 0)                               # sb    $t5,0($t4)
    c[31] = _i(0x09, T6, T6, 1)                               # addiu $t6,$t6,1
    c[32] = _br(5, T5, T7, 32, L3)                            # bne   $t5,$t7,L3
    c[33] = _i(0x09, T4, T4, 1)                               # addiu $t4,$t4,1        (delay slot)
    c[34] = _i(0x0F, 0, T0, _hi(slot))                        # lui   $t0,hi(slot)
    c[35] = _i(0x0D, 0, T1, buf_off)                          # ori   $t1,$zero,buf
    c[36] = _i(0x29, T0, T1, _lo(slot))                       # sh    $t1,lo(slot)($t0)
    c[37] = _i(0x09, 0, _V0, BOOSTER_ID)                      # addiu $v0,$zero,723
    c[38] = _j(HOOK1_RETURN_RAM)                              # ret: j 0x80021C68
    return c                                                  # c[39] = nop (cola de la rutina)


def _build_fn1(booster: bool = False) -> List[int]:
    """Rutina 1 (post-duelo): N sorteos -> array; $v0 = último sorteo; vuelve a 0x80021C68 (con `booster`, vía FN3)."""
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
        _j(BOOSTER_CODE_RAM if booster else HOOK1_RETURN_RAM),   # 21 j    0x80021C68 (o FN3)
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


FN1_WORDS = _build_fn1()                  # variante sin «Booster Pack» (la de las builds anteriores)
FN1_BOOSTER_WORDS = _build_fn1(True)
FN2_WORDS = _build_fn2()
FN3_WORDS = _build_fn3()
assert len(FN1_WORDS) * 4 <= 0x60 and len(FN2_WORDS) * 4 <= 0x60
assert BOOSTER_CODE_RAM + len(FN3_WORDS) * 4 <= BOOSTER_SUFFIX_RAM and BOOSTER_SUFFIX_RAM + len(BOOSTER_SUFFIX) <= BOOSTER_BUF_RAM
assert BOOSTER_END_RAM <= 0x801D9000 and BOOSTER_CODE_RAM >= 0x801D8F2C
BOOSTER_BLOB = (struct.pack('<%dI' % len(FN3_WORDS), *FN3_WORDS)).ljust(BOOSTER_SUFFIX_RAM - BOOSTER_CODE_RAM, b'\0') \
    + BOOSTER_SUFFIX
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
        if all(_sha1(exe[off:off + n]) == x5 for off, n, _v, x5 in X5_RUN_HASHES):
            return "x5"
        if all(_sha1(exe[off:off + n]) == v for off, n, v, _x in X5_RUN_HASHES):
            return "vanilla"
        return "other"

    @staticmethod
    def booster_present(exe: bytes) -> bool:
        """True si la rutina 3 («<duelista> Booster Pack») está en la cola del SLUS y la rutina 1 salta a ella."""
        o = ram_to_off(BOOSTER_CODE_RAM)
        return (len(exe) >= ram_to_off(BOOSTER_END_RAM)
                and _words(exe, ram_to_off(FN1_RAM), len(FN1_BOOSTER_WORDS)) == tuple(FN1_BOOSTER_WORDS)
                and bytes(exe[o:o + len(BOOSTER_BLOB)]) == BOOSTER_BLOB)

    @staticmethod
    def booster_area_free(exe: bytes) -> bool:
        """True si la cola del SLUS donde va la rutina 3 está en cero, como en el juego original."""
        a, b = ram_to_off(BOOSTER_CODE_RAM), ram_to_off(BOOSTER_END_RAM)
        return len(exe) >= b and not any(exe[a:b])

    @staticmethod
    def _code_matches(exe: bytes) -> bool:
        o1, o2 = ram_to_off(FN1_RAM), ram_to_off(FN2_RAM)
        fn1_plain = _words(exe, o1, len(FN1_WORDS)) == tuple(FN1_WORDS)
        return ((fn1_plain or EnginePatchManager.booster_present(exe))
                and _words(exe, o2, len(FN2_WORDS)) == tuple(FN2_WORDS))

    @staticmethod
    def apply_drop_engine(
        target_exe: bytearray,
        drop_multiplier: int = 5,
        starchip_bonus: int = 0,
        booster_pack: bool = True,
    ) -> int:
        """
        Instala el motor (1..100 cartas por duelo). Devuelve el número de parches escritos.
        Con `booster_pack` (por defecto) y un multiplicador > 1 la pantalla de resultados muestra «<duelista> Booster Pack» en lugar
        de la última carta; hace falta que la cola del SLUS 0x801D8F2C.. esté en cero (si no, se instala el motor sin eso).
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
            use_booster = bool(booster_pack) and EnginePatchManager.booster_area_free(bytes(target_exe))
            fn1 = FN1_BOOSTER_WORDS if use_booster else FN1_WORDS
            struct.pack_into('<%dI' % len(fn1), target_exe, o1, *fn1)
            struct.pack_into('<%dI' % len(FN2_WORDS), target_exe, o2, *FN2_WORDS)
            if use_booster:
                ob = ram_to_off(BOOSTER_CODE_RAM)
                target_exe[ob:ob + len(BOOSTER_BLOB)] = BOOSTER_BLOB
                patches += 1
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
    def vanilla_arena_zone(reference_wa: Optional[bytes]) -> Optional[bytes]:
        """Contenido original de la zona del motor en cada arena (0x198 bytes), leído del WA_MRG de la imagen original
        (``reference_wa``). None si no hay referencia o la zona no tiene el sha1 vanilla (p. ej. la referencia ya lleva un motor)."""
        if not reference_wa:
            return None
        for a in range(NUM_ARENAS):
            s_ = ARENA_ENGINE_OFF + a * ARENA_STEP
            chunk = bytes(reference_wa[s_:s_ + ENGINE_SPAN])
            if len(chunk) == ENGINE_SPAN and _sha1(chunk) == VANILLA_ARENA_ZONE_SHA1:
                return chunk
        return None

    @staticmethod
    def vanilla_x5_data(reference_exe: Optional[bytes], reference_wa: Optional[bytes]) -> Optional[dict]:
        """Bytes vanilla de lo que cambia el X5, leídos de la imagen original: {'runs': [(off, bytes)], 'arena': bytes|None}.
        None si la referencia no coincide (por sha1) con el juego original en los rangos del SLUS."""
        if not reference_exe or len(reference_exe) < X5_SLUS_RUNS[-1][1]:
            return None
        runs = []
        for off, n, v, _x in X5_RUN_HASHES:
            chunk = bytes(reference_exe[off:off + n])
            if _sha1(chunk) != v:
                return None
            runs.append((off, chunk))
        arena = None
        if reference_wa and len(reference_wa) >= X5_ARENA_OFF + X5_ARENA_SPAN:
            chunk = bytes(reference_wa[X5_ARENA_OFF:X5_ARENA_OFF + X5_ARENA_SPAN])
            arena = chunk if _sha1(chunk) == X5_ARENA_VANILLA_SHA1 else None
        return {"runs": runs, "arena": arena}

    @staticmethod
    def arena_has_engine(chunk: bytes) -> bool:
        """True si `chunk` (0x198 bytes de una arena) lleva la copia de ESTE motor."""
        n1, n2 = len(FN1_WORDS) * 4, len(FN2_WORDS) * 4
        return (len(chunk) >= 0x60 + n2
                and chunk[:n1] in (struct.pack('<%dI' % len(FN1_WORDS), *FN1_WORDS),
                                   struct.pack('<%dI' % len(FN1_BOOSTER_WORDS), *FN1_BOOSTER_WORDS))
                and chunk[0x60:0x60 + n2] == struct.pack('<%dI' % len(FN2_WORDS), *FN2_WORDS))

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
    def remove_engine(exe: bytearray, wa: Optional[bytearray] = None, skipped: Optional[list] = None,
                      reference: Optional[tuple] = None) -> dict:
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

        ``reference`` = (SLUS, WA_MRG) de la imagen ORIGINAL (Vanilla) cargada: de ahí se leen los bytes del juego que hay que
        devolver (el repositorio no los guarda; se aceptan solo si su sha1 es el del juego original). Sin una referencia válida
        no se restauran las arenas (quedan en `skipped`) y el X5 se trata como motor no reconocible (no se toca).
        """
        ref_exe, ref_wa = (reference or (None, None))
        state = EnginePatchManager.detect_state(bytes(exe))
        result = {"state": state, "slus_restored": False, "arenas_restored": 0}
        if state == EnginePatchManager.ENGINE_FOREIGN:
            return result
        x5ref = None
        if state == EnginePatchManager.ENGINE_X5:
            x5ref = EnginePatchManager.vanilla_x5_data(ref_exe, ref_wa)
            if x5ref is None:        # sin la imagen original no hay de dónde leer los bytes vanilla: no se toca
                result["state"] = EnginePatchManager.ENGINE_FOREIGN
                return result
        if state in (EnginePatchManager.ENGINE_INSTALLED, EnginePatchManager.ENGINE_LEGACY):
            struct.pack_into('<2I', exe, HOOK1_OFF, *HOOK1_VANILLA)
            struct.pack_into('<2I', exe, HOOK2_OFF, *HOOK2_VANILLA)
            o = ram_to_off(ENGINE_RAM)
            end = o + ENGINE_ZONE_LIMIT
            last = max([i for i in range(o, min(end, len(exe))) if exe[i]] or [o + ENGINE_SPAN - 1])
            exe[o:max(o + ENGINE_SPAN, last + 1)] = bytes(max(ENGINE_SPAN, last + 1 - o))
            ob = ram_to_off(BOOSTER_CODE_RAM)
            if bytes(exe[ob:ob + len(BOOSTER_BLOB)]) == BOOSTER_BLOB:     # solo si es exactamente la rutina 3 de la suite
                exe[ob:ob + len(BOOSTER_BLOB)] = bytes(len(BOOSTER_BLOB))
            result["slus_restored"] = True
        elif state == EnginePatchManager.ENGINE_X5:
            for off, v in x5ref["runs"]:
                exe[off:off + len(v)] = v
            result["slus_restored"] = True
        if wa is not None:
            vanilla = EnginePatchManager.vanilla_arena_zone(ref_wa)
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
                if state == EnginePatchManager.ENGINE_X5 and _sha1(cur_x5) == X5_ARENA_X5_SHA1:
                    if x5ref["arena"] is not None:
                        wa[sx:ex] = x5ref["arena"]
                        result["arenas_restored"] += 1
                    elif skipped is not None:
                        skipped.append((a + 1, sum(1 for b in cur_x5 if b)))
                elif state != EnginePatchManager.ENGINE_X5 and EnginePatchManager.arena_has_engine(cur):
                    if vanilla is not None:
                        wa[s_:e_] = vanilla
                        result["arenas_restored"] += 1
                    elif skipped is not None:
                        skipped.append((a + 1, sum(1 for b in cur if b)))
                elif (_sha1(cur) != VANILLA_ARENA_ZONE_SHA1 and _sha1(cur_x5) != X5_ARENA_VANILLA_SHA1
                      and skipped is not None):
                    skipped.append((a + 1, sum(1 for b in cur if b)))
        return result

    @staticmethod
    def engine_regions() -> List[tuple]:
        """Rangos del SLUS (offset inicio, fin, descripción) que el motor puede modificar."""
        return [
            (HOOK1_OFF, HOOK1_OFF + 8, "gancho 1 (sorteo post-duelo)"),
            (HOOK2_OFF, HOOK2_OFF + 8, "gancho 2 (depósito en el baúl)"),
            (STARCHIP_OFF, STARCHIP_OFF + 4, "bono opcional de starchips"),
            (ram_to_off(BOOSTER_CODE_RAM), ram_to_off(BOOSTER_CODE_RAM) + len(BOOSTER_BLOB), "rutina «Booster Pack» (cola libre)"),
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
        if EnginePatchManager.booster_present(target_exe):
            results["booster_pack"] = True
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
