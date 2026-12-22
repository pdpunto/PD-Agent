"""Deterministic tinted-texture derivation (Vertical D lot T).

PD Agent, not the model, derives recolored textures from vanilla art: it reads
the vanilla PNG from the platform Minecraft jar in the Gradle cache, shifts the
hue of the dominant saturated color band to the requested tint and writes the
result into the mod before the agent starts. Pure Python: no image library.
"""

from __future__ import annotations

import colorsys
import re
import struct
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
TINT_PATTERN = re.compile(r"^#[0-9A-Fa-f]{6}$")
_CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}


class TextureError(ValueError):
    """A texture cannot be decoded, found or derived."""


@dataclass(frozen=True, slots=True)
class RgbaImage:
    width: int
    height: int
    pixels: tuple[tuple[int, int, int, int], ...]


def _chunks(data: bytes) -> Iterable[tuple[bytes, bytes]]:
    if not data.startswith(PNG_SIGNATURE):
        raise TextureError("not a PNG file")
    offset = len(PNG_SIGNATURE)
    while offset + 8 <= len(data):
        length, kind = struct.unpack(">I4s", data[offset:offset + 8])
        yield kind, data[offset + 8:offset + 8 + length]
        offset += 12 + length
        if kind == b"IEND":
            return


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def _unfilter(raw: bytes, height: int, stride: int, bpp: int) -> list[bytearray]:
    rows: list[bytearray] = []
    previous = bytearray(stride)
    offset = 0
    for _ in range(height):
        kind = raw[offset]
        row = bytearray(raw[offset + 1:offset + 1 + stride])
        offset += 1 + stride
        for index in range(stride):
            left = row[index - bpp] if index >= bpp else 0
            up = previous[index]
            up_left = previous[index - bpp] if index >= bpp else 0
            if kind == 1:
                row[index] = (row[index] + left) & 0xFF
            elif kind == 2:
                row[index] = (row[index] + up) & 0xFF
            elif kind == 3:
                row[index] = (row[index] + ((left + up) >> 1)) & 0xFF
            elif kind == 4:
                row[index] = (row[index] + _paeth(left, up, up_left)) & 0xFF
            elif kind != 0:
                raise TextureError(f"unsupported PNG filter {kind}")
        rows.append(row)
        previous = row
    return rows


def _samples(row: bytes, count: int, depth: int) -> list[int]:
    if depth == 8:
        return list(row[:count])
    per_byte = 8 // depth
    mask = (1 << depth) - 1
    values = []
    for index in range(count):
        byte = row[index // per_byte]
        shift = 8 - depth * (index % per_byte + 1)
        values.append((byte >> shift) & mask)
    return values


def decode_png(data: bytes) -> RgbaImage:
    """Decode a non-interlaced 1/2/4/8-bit PNG into 8-bit RGBA pixels."""
    header = palette = transparency = None
    idat = bytearray()
    for kind, body in _chunks(data):
        if kind == b"IHDR":
            header = struct.unpack(">IIBBBBB", body)
        elif kind == b"PLTE":
            palette = [tuple(body[i:i + 3]) for i in range(0, len(body), 3)]
        elif kind == b"tRNS":
            transparency = body
        elif kind == b"IDAT":
            idat += body
    if header is None:
        raise TextureError("PNG header is missing")
    width, height, depth, color_type, _compression, _filter, interlace = header
    if interlace or color_type not in _CHANNELS or depth not in {1, 2, 4, 8} or (depth != 8 and color_type not in {0, 3}):
        raise TextureError(f"unsupported PNG format: depth={depth} color_type={color_type} interlace={interlace}")
    channels = _CHANNELS[color_type]
    stride = (width * channels * depth + 7) // 8
    rows = _unfilter(zlib.decompress(bytes(idat)), height, stride, max(1, channels * depth // 8))
    scale = 255 // ((1 << depth) - 1)
    pixels: list[tuple[int, int, int, int]] = []
    for row in rows:
        values = _samples(row, width * channels, depth)
        for x in range(width):
            px = values[x * channels:(x + 1) * channels]
            if color_type == 3:
                if palette is None:
                    raise TextureError("palette PNG without PLTE")
                r, g, b = palette[px[0]]
                a = transparency[px[0]] if transparency is not None and px[0] < len(transparency) else 255
            elif color_type == 0:
                r = g = b = px[0] * scale
                a = 0 if transparency is not None and len(transparency) >= 2 and px[0] == struct.unpack(">H", transparency[:2])[0] else 255
            elif color_type == 4:
                r = g = b = px[0]
                a = px[1]
            elif color_type == 2:
                r, g, b = px
                a = 255
            else:
                r, g, b, a = px
            pixels.append((r, g, b, a))
    return RgbaImage(width, height, tuple(pixels))


def encode_png(image: RgbaImage) -> bytes:
    """Encode 8-bit RGBA deterministically (filter 0, zlib level 9)."""
    raw = bytearray()
    for y in range(image.height):
        raw.append(0)
        for r, g, b, a in image.pixels[y * image.width:(y + 1) * image.width]:
            raw += bytes((r, g, b, a))

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", image.width, image.height, 8, 6, 0, 0, 0)
    return PNG_SIGNATURE + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b"")


def _hue_distance(a: float, b: float) -> float:
    distance = abs(a - b) % 1.0
    return min(distance, 1.0 - distance)


def parse_tint(tint: str) -> tuple[int, int, int]:
    if not isinstance(tint, str) or not TINT_PATTERN.match(tint):
        raise TextureError("tint must be a #RRGGBB color")
    return int(tint[1:3], 16), int(tint[3:5], 16), int(tint[5:7], 16)


def tint_dominant_hue(
    image: RgbaImage,
    tint: str,
    *,
    band: float = 1 / 12,
    protected_colors: frozenset[tuple[int, int, int]] = frozenset(),
) -> RgbaImage:
    """Recolor the dominant saturated hue band to the tint, keeping shading.

    Pixels outside the band (a zombie's clothes) and protected colors (the
    vanilla stick palette of tool handles) keep their colors. A texture without
    saturated color (iron, stone) is colorized as a whole, except protected
    colors.
    """
    target_h, target_s, _ = colorsys.rgb_to_hsv(*(channel / 255 for channel in parse_tint(tint)))
    hsv = [
        colorsys.rgb_to_hsv(r / 255, g / 255, b / 255) if a and (r, g, b) not in protected_colors else None
        for r, g, b, a in image.pixels
    ]
    saturated = [value for value in hsv if value is not None and value[1] >= 0.2 and value[2] >= 0.15]
    if saturated:
        bins = [0] * 36
        for h, _s, _v in saturated:
            bins[int(h * 36) % 36] += 1
        center = (bins.index(max(bins)) + 0.5) / 36
        members = [value for value in saturated if _hue_distance(value[0], center) <= band]
        mean_s = sum(value[1] for value in members) / len(members)
        factor = min(2.0, max(0.5, target_s / mean_s)) if mean_s else 1.0

        def selected(value: tuple[float, float, float]) -> bool:
            return value[1] >= 0.15 and _hue_distance(value[0], center) <= band
    else:
        factor = 1.0

        def selected(value: tuple[float, float, float]) -> bool:
            return True

    pixels = []
    for pixel, value in zip(image.pixels, hsv):
        if value is None or not selected(value):
            pixels.append(pixel)
            continue
        _h, s, v = value
        saturation = min(1.0, s * factor) if saturated else target_s * 0.85
        r, g, b = colorsys.hsv_to_rgb(target_h, saturation, v)
        pixels.append((round(r * 255), round(g * 255), round(b * 255), pixel[3]))
    return RgbaImage(image.width, image.height, tuple(pixels))


def placeholder_texture(tint: str, size: int = 16) -> RgbaImage:
    """Flat tinted square with a darker border: the fallback when no vanilla jar is found."""
    r, g, b = parse_tint(tint)
    dark = (r // 2, g // 2, b // 2, 255)
    pixels = tuple(
        dark if x in {0, size - 1} or y in {0, size - 1} else (r, g, b, 255)
        for y in range(size) for x in range(size)
    )
    return RgbaImage(size, size, pixels)


HANDLE_REFERENCE = "minecraft:item/stick"


def protected_handle_colors(jars: Iterable[Path]) -> frozenset[tuple[int, int, int]]:
    """Colors of the vanilla stick: tool and weapon handles reuse them exactly."""
    data = read_vanilla_texture(HANDLE_REFERENCE, jars)
    if data is None:
        return frozenset()
    return frozenset(pixel[:3] for pixel in decode_png(data).pixels if pixel[3])


def vanilla_texture_entry(reference: str) -> str:
    """`minecraft:item/diamond_sword` -> `assets/minecraft/textures/item/diamond_sword.png`."""
    namespace, _, path = reference.partition(":")
    if namespace != "minecraft" or not path or ".." in path:
        raise TextureError(f"texture source must be a vanilla minecraft texture: {reference}")
    return f"assets/minecraft/textures/{path}.png"


def find_vanilla_jars(minecraft_version: str, search_roots: Iterable[Path]) -> tuple[Path, ...]:
    """Minecraft jars Loom materialized for this version, most complete first."""
    found: list[Path] = []
    for root in search_roots:
        cache = Path(root) / "caches" / "fabric-loom" / minecraft_version
        for name in ("minecraft-merged.jar", "minecraft-client.jar"):
            if (cache / name).is_file():
                found.append(cache / name)
        if cache.is_dir():
            found.extend(sorted(path for path in cache.glob("minecraft-*.jar") if path not in found))
    return tuple(dict.fromkeys(found))


def read_vanilla_texture(reference: str, jars: Iterable[Path]) -> bytes | None:
    entry = vanilla_texture_entry(reference)
    for jar in jars:
        try:
            with zipfile.ZipFile(jar) as archive:
                if entry in archive.namelist():
                    return archive.read(entry)
        except (OSError, zipfile.BadZipFile):
            continue
    return None


@dataclass(frozen=True, slots=True)
class DerivedTexture:
    texture_path: str
    source: str
    tint: str
    status: str  # DERIVED or PLACEHOLDER


def derived_texture_specs(contract: Any) -> tuple[Mapping[str, Any], ...]:
    """Validation specs that ask PD Agent to derive a tinted texture."""
    specs = []
    for validation in getattr(contract, "validation_requirements", ()):
        # Nested objects carry secondary textures, e.g. a tinted spawn egg next to its entity.
        nested = [value for value in validation.spec.values() if isinstance(value, Mapping)]
        for spec in (validation.spec, *nested):
            if (
                str(spec.get("texture_strategy", "")).upper() == "DERIVE"
                and isinstance(spec.get("tint"), str)
                and isinstance(spec.get("texture_source"), str)
                and isinstance(spec.get("texture_path"), str)
            ):
                specs.append(spec)
    unique = {spec["texture_path"]: spec for spec in specs}
    return tuple(unique[path] for path in sorted(unique))


def materialize_derived_textures(
    contract: Any,
    project_root: Path,
    *,
    minecraft_version: str,
    search_roots: Iterable[Path],
) -> tuple[DerivedTexture, ...]:
    """Write every tinted texture the contract declares, before the agent runs."""
    jars = find_vanilla_jars(minecraft_version, search_roots)
    handle_colors = protected_handle_colors(jars)
    results = []
    for spec in derived_texture_specs(contract):
        relative = str(spec["texture_path"]).replace("\\", "/")
        if relative.startswith("/") or ".." in relative.split("/"):
            raise TextureError(f"unsafe derived texture path: {relative}")
        source_bytes = read_vanilla_texture(spec["texture_source"], jars)
        if source_bytes is None:
            image, status = placeholder_texture(spec["tint"]), "PLACEHOLDER"
        else:
            image, status = tint_dominant_hue(decode_png(source_bytes), spec["tint"], protected_colors=handle_colors), "DERIVED"
        target = Path(project_root) / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(encode_png(image))
        results.append(DerivedTexture(relative, spec["texture_source"], spec["tint"], status))
    return tuple(results)


__all__ = [
    "DerivedTexture",
    "RgbaImage",
    "TextureError",
    "decode_png",
    "derived_texture_specs",
    "encode_png",
    "find_vanilla_jars",
    "materialize_derived_textures",
    "parse_tint",
    "placeholder_texture",
    "protected_handle_colors",
    "read_vanilla_texture",
    "tint_dominant_hue",
    "vanilla_texture_entry",
]
