"""
Tablas del motor (libgte) del SLUS-01411 que la suite NUNCA debe modificar.

ATAN_TABLE: tabla de arcotangente de libgte (ratan2), 1024 valores uint16 LE que empiezan
en 0x089E38 (RAM 0x80099638) y crecen de 0 a 512. El código MIPS la lee con `lh`
(0x80089A54 y 0x80089ADC). Versiones anteriores de la suite la sobrescribían creyendo que
era un "mazo inicial"; las ISOs construidas así (p. ej. BellzMod 0.1 y 1.0) la llevan
alterada. Aquí se detecta y se puede restaurar a los valores vanilla.
"""

import base64
import zlib
from typing import Optional

ATAN_TABLE_OFFSET = 0x089E38
ATAN_TABLE_ENTRIES = 1024
ATAN_TABLE_SIZE = ATAN_TABLE_ENTRIES * 2  # 2048 bytes

_ATAN_B64 = (
    "eNot04O2GAYABNF9QWPbtm3btm3bThvbtm3btm3b6nRP537DSAEKhMAIoqD4S8EQXCEQEqEUGmEU"
    "FuEUHhEQUZEQWVEQVdEQHTEUE7EUG3EUF/EQXwmQUImQGEmUFMmUHCmUEqmQWmmQVumQXhmQEZmU"
    "GVmUFdmQXTmQU7mQW3mQF/mUHwVUEIVQWEVQVMVQXCVQEqVUGmVUFuVQXhVQUZVQGVVUFdVUHTVQ"
    "U7VQW3VQF/VUHw3UEI3QWE3QVM3QHC3UEq3QWm3QVu3QHh3UEZ3UGV3QVd3QHT3UE73UG33QV/3Q"
    "HwM0EIMwWEMwVH/jHwzTcIzASI3CaIzRWIzDeE3AREzSZEzRVEzDdM3ATMzSbMzBXM3DfCzQQizC"
    "YizRUizDcq3ASqzSaqzBWq3DemzQRmzCZmzRVmzDdu3ATuzSbuzBXuzTfhzAQR3CYRzBUR3DcZzA"
    "SZ3CaZzBWZ3DeVzARV3CZVzBVV3DddzATd3CbdzBXd3DfTzAQzzSYzzBUzzTc7zAS7zCa73BW7zD"
    "e3zQR3zCZ3zBV3zTd/zAT/zCb/wRMwX8VyAERhAEDfgLwRAcIRASoRA6IAzCIhzCIwIiIhIiI0pA"
    "VERDdMRATMRCbMRBXMQLiI8ESIhESIwkSIpkSI4USIlUSI00SIt0SI8MyBiQCZmRBVmRDdmRAzmR"
    "C7mRB3mRD/lRAAWtEAqjCIqiGIqjBEqiFEqjDMqiHMqjAiqiEipbFVRFNVRHDdRELdRGHauLeqiP"
    "BmiIRmhsTdAUzdAcLdDSWqE12qAt2qG9dUBHdEJn64Ku6Ibu6GE90Qu90cf6oh/6Y4ANxCAMtiEY"
    "ir/tHwzDcIywkRiF0TYGYzHOxmOCTcQkTLYpmIppNh0zbCZm2WzMwVybh/m2AAttERbbEizFMluO"
    "FbYSq2w11thaW4f1tgEbbRM22xZstW22HTtsJ3bZbtuDvbYP++2AHcQhO2xHcNSO2XGcsJN2yk7j"
    "jJ21c3YeF+yiXbLLuGJX7Zpdtxu4abfstt2xu3bP7uOBPbRH9tie2FN7Zs/thb20V/ba3thbe2fv"
    "7YN9tE/22b7YV/tm3+2H/bRf9tv+/E+B/gWsIiB/"
)

_VANILLA: Optional[bytes] = None


def vanilla_atan_table() -> bytes:
    """Los 2048 bytes originales de la tabla (verificados con el SLUS-01411 vanilla)."""
    global _VANILLA
    if _VANILLA is None:
        _VANILLA = zlib.decompress(base64.b64decode(_ATAN_B64))
        assert len(_VANILLA) == ATAN_TABLE_SIZE
    return _VANILLA


def atan_table_is_vanilla(exe_bytes: bytes) -> bool:
    """True si la tabla del ejecutable es idéntica a la vanilla (False también si el exe es demasiado corto)."""
    end = ATAN_TABLE_OFFSET + ATAN_TABLE_SIZE
    if len(exe_bytes) < end:
        return False
    return bytes(exe_bytes[ATAN_TABLE_OFFSET:end]) == vanilla_atan_table()


def atan_table_diff_bytes(exe_bytes: bytes) -> int:
    """Número de bytes que difieren de la tabla vanilla."""
    end = ATAN_TABLE_OFFSET + ATAN_TABLE_SIZE
    if len(exe_bytes) < end:
        return ATAN_TABLE_SIZE
    van = vanilla_atan_table()
    return sum(1 for i in range(ATAN_TABLE_SIZE) if exe_bytes[ATAN_TABLE_OFFSET + i] != van[i])


def restore_vanilla_atan_table(exe_bytes: bytearray) -> bool:
    """Escribe la tabla vanilla en `exe_bytes`. Devuelve True si cambió algo."""
    end = ATAN_TABLE_OFFSET + ATAN_TABLE_SIZE
    if len(exe_bytes) < end or atan_table_is_vanilla(exe_bytes):
        return False
    exe_bytes[ATAN_TABLE_OFFSET:end] = vanilla_atan_table()
    return True
