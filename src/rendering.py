"""Interactive Paint.NET map recoloring and PNG rendering helpers."""

from __future__ import annotations

import colorsys
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
from PIL import Image, ImageDraw
import pypdn

if TYPE_CHECKING:
    from world import World


DEFAULT_REGION_COLOR = (150, 150, 150)


def find_map_file(project_root: str | Path) -> Path:
    """Find the Paint.NET map in a project folder."""
    root = Path(project_root)
    preferred = root / "test-europe.pdn"
    if preferred.is_file():
        return preferred

    maps = sorted(root.glob("*.pdn"))
    if len(maps) == 1:
        return maps[0]
    if not maps:
        raise FileNotFoundError(f"No .pdn map found in project folder: {root}")
    raise FileNotFoundError(
        f"More than one .pdn map found in {root}; expected test-europe.pdn"
    )


def _region_layer(document):
    for layer in document.layers:
        if layer.name.casefold() == "regions":
            return layer
    raise ValueError("The Paint.NET document has no layer named 'Regions'.")


def _world_to_image(pos: tuple[float, float], width: int, height: int,
                    world_size: tuple[float, float]) -> tuple[float, float]:
    """Convert bottom-left-origin world coordinates to image x/y coordinates."""
    x, y = pos
    world_width, world_height = world_size
    return (
        x / world_width * (width - 1),
        (1 - y / world_height) * (height - 1),
    )


def _image_to_world(x: float, y: float, width: int, height: int,
                    world_size: tuple[float, float]) -> tuple[float, float]:
    """Convert image x/y coordinates to bottom-left-origin world coordinates."""
    world_width, world_height = world_size
    return (
        x / (width - 1) * world_width,
        (1 - y / (height - 1)) * world_height,
    )


def _region_components(pixels: np.ndarray,
                       minimum_area: int = 25) -> list[tuple[np.ndarray, tuple[float, float]]]:
    """Find connected opaque region fills, leaving transparent border gaps alone."""
    candidate = pixels[:, :, 3] > 0
    components = []
    component_image = Image.fromarray(candidate.astype(np.uint8) * 255, mode="L").copy()
    processed = np.zeros(candidate.shape, dtype=bool)
    while True:
        remaining = np.asarray(component_image) == 255
        if not np.any(remaining):
            break
        row, column = np.unravel_index(int(np.argmax(remaining)), remaining.shape)
        ImageDraw.floodfill(component_image, (column, row), 128)
        component = (np.asarray(component_image) == 128) & ~processed
        processed |= component
        if int(component.sum()) < minimum_area:
            continue
        points = np.argwhere(component)
        center_row, center_column = points.mean(axis=0)
        components.append((component, (float(center_column), float(center_row))))
    components.sort(key=lambda item: (item[1][1], item[1][0]))
    return components


def _connected_fill(pixels: np.ndarray, x: float, y: float) -> np.ndarray | None:
    """Return only the contiguous nontransparent region fill at an image point."""
    column = min(max(round(x), 0), pixels.shape[1] - 1)
    row = min(max(round(y), 0), pixels.shape[0] - 1)
    if pixels[row, column, 3] == 0:
        return None

    matches = pixels[:, :, 3] > 0
    # Pillow cannot mutate the read-only buffer created directly by fromarray.
    fill_image = Image.fromarray(matches.astype(np.uint8) * 255, mode="L").copy()
    ImageDraw.floodfill(fill_image, (column, row), 128)
    return np.asarray(fill_image) == 128


def _flashy_color(rgb: tuple[int, int, int]) -> tuple[int, int, int]:
    """Keep the owner's hue while making it bright and saturated."""
    red, green, blue = (channel / 255 for channel in rgb)
    hue, saturation, _value = colorsys.rgb_to_hsv(red, green, blue)
    vivid = colorsys.hsv_to_rgb(hue, max(saturation, 0.85), 1.0)
    return tuple(round(channel * 255) for channel in vivid)  # type: ignore


def _recolor_and_flatten(world, document, original_region_pixels,
                         region_masks: dict[str, np.ndarray]) -> np.ndarray:
    """Flatten the map, then paint each detected region directly into the PNG."""
    _region_layer(document).image[:] = original_region_pixels
    flattened = document.flatten(asByte=True)
    team_colors = {team.name: team.color for team in world.parent.teams.values()}

    for name, mask in region_masks.items():
        region = world.regions[name]
        owner_color = _flashy_color(
            team_colors.get(region.owner, DEFAULT_REGION_COLOR)
        )
        flattened[mask, :3] = owner_color
        flattened[mask, 3] = 255
    return flattened


class MapRenderSession:
    """PDN-backed map data and live PNG updates for the Kivy map editor."""

    def __init__(self, world: World, world_size: tuple[float, float],
                 auto_create_regions: bool = False,
                 output_path: str | Path | None = None) -> None:
        self.world = world
        self.world_size = world_size
        source_path = find_map_file(world.parent.root)
        self.document = pypdn.read(str(source_path))
        self.region_layer = _region_layer(self.document)
        self.region_layer.visible = True
        self.region_layer.opacity = 255
        self.region_layer.blendMode = pypdn.BlendType.Normal
        self.original_region_pixels = np.array(self.region_layer.image, copy=True)
        self.height, self.width, channels = self.original_region_pixels.shape
        if channels != 4:
            raise ValueError("Expected the Regions layer to contain an RGBA image.")

        self.output_path = Path(output_path) if output_path else source_path.with_name(
            f"{source_path.stem}-rendered.png"
        )
        self.output_path.parent.mkdir(parents=True, exist_ok=True)

        self.region_masks: dict[str, np.ndarray] = {}
        if auto_create_regions and not world.regions:
            components = _region_components(self.original_region_pixels)
            for index, (mask, (image_x, image_y)) in enumerate(components, start=1):
                name = f"Region {index}"
                position = _image_to_world(
                    image_x, image_y, self.width, self.height, world_size
                )
                world.add_region(name, position)
                self.region_masks[name] = mask
        else:
            for name, region in world.regions.items():
                x, y = _world_to_image(region.pos, self.width, self.height, world_size)
                mask = _connected_fill(self.original_region_pixels, x, y)
                if mask is not None:
                    self.region_masks[name] = mask
        self.pixels = self._render()
        self._save()

    def _render(self) -> np.ndarray:
        return _recolor_and_flatten(
            self.world, self.document, self.original_region_pixels, self.region_masks
        )

    def _save(self) -> None:
        Image.fromarray(self.pixels, mode="RGBA").save(self.output_path, format="PNG")

    @property
    def status(self) -> str:
        pixel_count = sum(int(mask.sum()) for mask in self.region_masks.values())
        return f"Matched regions: {len(self.region_masks)}/{len(self.world.regions)} ({pixel_count} pixels)"

    def move_region(self, name: str, image_x: float, image_y: float) -> bool:
        """Move a node; return True when its sampled fill changes the PNG."""
        image_x = min(max(image_x, 0), self.width - 1)
        image_y = min(max(image_y, 0), self.height - 1)
        self.world.regions[name].pos = _image_to_world(
            image_x, image_y, self.width, self.height, self.world_size
        )

        old_mask = self.region_masks.get(name)
        column, row = round(image_x), round(image_y)
        if old_mask is not None and old_mask[row, column]:
            return False

        new_mask = _connected_fill(self.original_region_pixels, image_x, image_y)
        if new_mask is None:
            if old_mask is None:
                return False
            del self.region_masks[name]
        else:
            self.region_masks[name] = new_mask

        self.pixels = self._render()
        self._save()
        return True
