from __future__ import annotations

import colorsys
import json
import struct
import zipfile
import zlib
from pathlib import Path

import pytest

from pd_agent.fabric.textures import (
    PNG_SIGNATURE,
    RgbaImage,
    decode_png,
    derived_texture_specs,
    encode_png,
    materialize_derived_textures,
    tint_dominant_hue,
)
from pd_agent.product.fabric import ProductFabricTaskContractError
from pd_agent.validation import PreBuildWorkspaceValidator
from tests.unit.test_m3_vertical_c_resolver import resolve_contract

RUBY = "#C0203A"
CYAN = (60, 220, 210, 255)
BROWN = (110, 80, 40, 255)
CLEAR = (0, 0, 0, 0)


def _palette_png(width: int, indices: list[int], palette: list[tuple[int, int, int]], alpha: bytes) -> bytes:
    """4-bit palette PNG with tRNS, like most vanilla item textures."""
    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)

    rows = bytearray()
    for y in range(len(indices) // width):
        rows.append(0)
        row = indices[y * width:(y + 1) * width]
        for x in range(0, width, 2):
            rows.append((row[x] << 4) | (row[x + 1] if x + 1 < width else 0))
    return (
        PNG_SIGNATURE
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, len(indices) // width, 4, 3, 0, 0, 0))
        + chunk(b"PLTE", b"".join(bytes(color) for color in palette))
        + chunk(b"tRNS", alpha)
        + chunk(b"IDAT", zlib.compress(bytes(rows)))
        + chunk(b"IEND", b"")
    )


def test_palette_png_with_transparency_decodes_and_roundtrips() -> None:
    data = _palette_png(4, [0, 1, 2, 1, 2, 2, 0, 1], [(0, 0, 0), CYAN[:3], BROWN[:3]], b"\x00")
    image = decode_png(data)
    assert (image.width, image.height) == (4, 2)
    assert image.pixels[:3] == (CLEAR, CYAN, BROWN)
    assert decode_png(encode_png(image)) == image


def test_tint_recolors_only_the_dominant_band_and_keeps_shading() -> None:
    image = RgbaImage(4, 1, (CYAN, (30, 120, 115, 255), BROWN, CLEAR))
    tinted = tint_dominant_hue(image, RUBY)
    assert tinted.pixels[2:] == (BROWN, CLEAR)
    for before, after in zip(image.pixels[:2], tinted.pixels[:2]):
        hue, _s, value = colorsys.rgb_to_hsv(*(channel / 255 for channel in after[:3]))
        assert abs(hue - colorsys.rgb_to_hsv(0xC0 / 255, 0x20 / 255, 0x3A / 255)[0]) < 0.01
        assert abs(value - max(before[:3]) / 255) < 0.01
    assert tint_dominant_hue(image, RUBY) == tinted


def test_texture_without_saturated_color_is_colorized_whole() -> None:
    gray = RgbaImage(2, 1, ((150, 150, 150, 255), (90, 90, 90, 255)))
    tinted = tint_dominant_hue(gray, RUBY)
    assert all(pixel[0] > pixel[1] for pixel in tinted.pixels)


def _derived_payload(tint: str = RUBY) -> dict[str, object]:
    return {"items": [{
        "declaration_key": "ruby", "item_id": "ruby",
        "assets": {"texture_strategy": "DERIVE", "texture_reference": "minecraft:item/diamond", "tint": tint},
    }], "recipes": []}


def test_resolver_turns_derive_with_tint_into_a_pd_agent_owned_texture(tmp_path: Path) -> None:
    contract = resolve_contract(tmp_path, _derived_payload())
    (spec,) = derived_texture_specs(contract)
    assert spec["texture_source"] == "minecraft:item/diamond"
    assert spec["tint"] == RUBY
    assert spec["texture_reference"] == "examplemod:item/ruby"
    assert spec["texture_path"] == "src/main/resources/assets/examplemod/textures/item/ruby.png"


@pytest.mark.parametrize("tint", ["red", "#12345", "#GG0000"])
def test_resolver_rejects_invalid_tint(tmp_path: Path, tint: str) -> None:
    with pytest.raises(ProductFabricTaskContractError) as error:
        resolve_contract(tmp_path, _derived_payload(tint))
    assert error.value.code == "INVALID_ITEM_ASSETS"


def _gradle_home_with_texture(root: Path) -> Path:
    cache = root / "caches" / "fabric-loom" / "1.21.11"
    cache.mkdir(parents=True)
    with zipfile.ZipFile(cache / "minecraft-merged.jar", "w") as jar:
        jar.writestr("assets/minecraft/textures/item/diamond.png", encode_png(RgbaImage(4, 1, (CYAN, CYAN, CYAN, BROWN))))
    return root


def test_materialize_writes_tinted_texture_from_the_vanilla_jar(tmp_path: Path) -> None:
    contract = resolve_contract(tmp_path / "project", _derived_payload())
    workspace = tmp_path / "workspace"
    (result,) = materialize_derived_textures(
        contract, workspace, minecraft_version="1.21.11", search_roots=[_gradle_home_with_texture(tmp_path / "gradle")]
    )
    assert result.status == "DERIVED"
    written = decode_png((workspace / result.texture_path).read_bytes())
    assert written.pixels[3] == BROWN
    assert written.pixels[0][0] > written.pixels[0][1]


def test_materialize_without_vanilla_jar_writes_a_placeholder_instead_of_blocking(tmp_path: Path) -> None:
    contract = resolve_contract(tmp_path / "project", _derived_payload())
    (result,) = materialize_derived_textures(contract, tmp_path / "workspace", minecraft_version="1.21.11", search_roots=[tmp_path / "none"])
    assert result.status == "PLACEHOLDER"
    assert (tmp_path / "workspace" / result.texture_path).is_file()


def test_prebuild_requires_the_item_model_to_use_the_derived_texture(tmp_path: Path) -> None:
    contract = resolve_contract(tmp_path / "project", _derived_payload())
    root = tmp_path / "workspace"
    materialize_derived_textures(contract, root, minecraft_version="1.21.11", search_roots=[_gradle_home_with_texture(tmp_path / "gradle")])
    model = root / "src/main/resources/assets/examplemod/models/item/ruby.json"
    model.parent.mkdir(parents=True, exist_ok=True)
    model.write_text(json.dumps({"parent": "minecraft:item/generated", "textures": {"layer0": "minecraft:item/diamond"}}), encoding="utf-8")

    codes = {item.code for item in PreBuildWorkspaceValidator().validate(root, contract).violations}
    assert "VERTICAL_B_DERIVED_TEXTURE_NOT_USED" in codes

    model.write_text(json.dumps({"parent": "minecraft:item/generated", "textures": {"layer0": "examplemod:item/ruby"}}), encoding="utf-8")
    codes = {item.code for item in PreBuildWorkspaceValidator().validate(root, contract).violations}
    assert "VERTICAL_B_DERIVED_TEXTURE_NOT_USED" not in codes
    assert "VERTICAL_B_TEXTURE_MISSING" not in codes


def test_protected_handle_colors_keep_a_tool_handle_even_when_it_dominates() -> None:
    head = (60, 220, 210, 255)
    image = RgbaImage(5, 1, (head, BROWN, BROWN, BROWN, CLEAR))
    tinted = tint_dominant_hue(image, RUBY, protected_colors=frozenset({BROWN[:3]}))
    assert tinted.pixels[1:] == (BROWN, BROWN, BROWN, CLEAR)
    assert tinted.pixels[0][0] > tinted.pixels[0][1]

    gray_tool = RgbaImage(3, 1, ((180, 180, 180, 255), (120, 120, 120, 255), BROWN))
    tinted_gray = tint_dominant_hue(gray_tool, RUBY, protected_colors=frozenset({BROWN[:3]}))
    assert tinted_gray.pixels[2] == BROWN
    assert all(pixel[0] > pixel[1] for pixel in tinted_gray.pixels[:2])
