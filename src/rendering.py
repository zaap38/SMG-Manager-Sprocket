"""Interactive Paint.NET map recoloring and PNG rendering helpers."""

from __future__ import annotations

import colorsys
from pathlib import Path
from typing import TYPE_CHECKING

import matplotlib.pyplot as plt
import networkx as nx
import numpy as np
from matplotlib.collections import LineCollection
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


def _borders_layer(document):
    for layer in document.layers:
        if layer.name.casefold() == "borders":
            return layer
    return None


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


def _sample_color(pixels: np.ndarray, x: float, y: float) -> tuple[int, int, int] | None:
    """Return the opaque region fill at an image point, if one is present."""
    column = min(max(round(x), 0), pixels.shape[1] - 1)
    row = min(max(round(y), 0), pixels.shape[0] - 1)
    if pixels[row, column, 3] == 0:
        return None
    return tuple(int(channel) for channel in pixels[row, column, :3])  # type: ignore


def _connected_fill(pixels: np.ndarray, x: float, y: float,
                    border_pixels: np.ndarray | None = None) -> np.ndarray | None:
    """Return only the contiguous opaque fill containing an image point."""
    color = _sample_color(pixels, x, y)
    if color is None:
        return None

    matches = np.all(pixels[:, :, :3] == color, axis=2) & (pixels[:, :, 3] > 0)
    if border_pixels is not None:
        matches &= border_pixels[:, :, 3] == 0
    # Pillow cannot mutate the read-only buffer created directly by fromarray.
    fill_image = Image.fromarray(matches.astype(np.uint8) * 255, mode="L").copy()
    column = min(max(round(x), 0), pixels.shape[1] - 1)
    row = min(max(round(y), 0), pixels.shape[0] - 1)
    ImageDraw.floodfill(fill_image, (column, row), 128)
    return np.asarray(fill_image) == 128


def _flashy_color(rgb: tuple[int, int, int]) -> tuple[int, int, int]:
    """Keep the owner's hue while making it bright and saturated."""
    red, green, blue = (channel / 255 for channel in rgb)
    hue, saturation, _value = colorsys.rgb_to_hsv(red, green, blue)
    vivid = colorsys.hsv_to_rgb(hue, max(saturation, 0.85), 1.0)
    return tuple(round(channel * 255) for channel in vivid)  # type: ignore


def _recolor_and_flatten(world, document, original_region_pixels,
                         region_masks: dict[str, np.ndarray]):
    """Flatten the map, then paint each detected region directly into the PNG."""
    region_pixels = _region_layer(document).image
    region_pixels[:] = original_region_pixels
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


def render_world(world: World, world_size: tuple[float, float],
                 output_path: str | Path | None = None) -> Path:
    """Display a draggable graph over the map and live-save its recolored PNG."""
    source_path = find_map_file(world.parent.root)
    document = pypdn.read(str(source_path))
    region_layer = _region_layer(document)
    # Make the mask layer contribute to the preview even if it was hidden in PDN.
    region_layer.visible = True
    region_layer.opacity = 255
    region_layer.blendMode = pypdn.BlendType.Normal
    original_region_pixels = np.array(region_layer.image, copy=True)
    height, width, channels = original_region_pixels.shape
    if channels != 4:
        raise ValueError("Expected the Regions layer to contain an RGBA image.")
    border_layer = _borders_layer(document)
    border_pixels = None if border_layer is None else np.array(border_layer.image, copy=True)
    if output_path is None:
        output_path = source_path.with_name(f"{source_path.stem}-rendered.png")
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Keep colors for correctly placed initial nodes. Nodes over transparency can
    # be moved onto their region interactively to select its fill color.
    region_masks: dict[str, np.ndarray] = {}
    for name, region in world.regions.items():
        px, py = _world_to_image(region.pos, width, height, world_size)
        mask = _connected_fill(original_region_pixels, px, py, border_pixels)
        if mask is not None:
            region_masks[name] = mask

    flattened = _recolor_and_flatten(
        world, document, original_region_pixels, region_masks
    )
    Image.fromarray(flattened, mode="RGBA").save(output_path, format="PNG")  # type: ignore

    graph = nx.Graph()
    graph.add_nodes_from(world.regions)
    graph.add_edges_from(world.borders)
    positions = {
        name: _world_to_image(region.pos, width, height, world_size)
        for name, region in world.regions.items()
    }

    fig, ax = plt.subplots()
    image = ax.imshow(flattened, origin="upper")  # type: ignore
    edge_artist = nx.draw_networkx_edges(
        graph, positions, ax=ax, edge_color="white", width=2, alpha=0.9
    )
    if not isinstance(edge_artist, LineCollection):
        # An empty edge list can produce no collection.
        edge_artist = None

    owner_colors = {team.name: team.color for team in world.parent.teams.values()}
    node_colors = [
        tuple(channel / 255 for channel in _flashy_color(
            owner_colors.get(region.owner, DEFAULT_REGION_COLOR)
        ))
        for region in world.regions.values()
    ]
    node_artist = ax.scatter(
        [positions[name][0] for name in world.regions],
        [positions[name][1] for name in world.regions],
        s=180,
        c=node_colors,
        edgecolors="black",
        linewidths=1.5,
        zorder=3,
    )
    labels = {
        name: ax.text(x + 8, y - 8, name, color="white", weight="bold", zorder=4)
        for name, (x, y) in positions.items()
    }

    ax.set_xlim(-0.5, width - 0.5)
    ax.set_ylim(height - 0.5, -0.5)
    ax.set_aspect("equal", adjustable="box")
    ax.set_title(
        f"Matched regions: {len(region_masks)}/{len(world.regions)}; "
        "drag nodes to adjust, then close the window"
    )
    ax.axis("off")

    dragged_node: str | None = None

    def update_edges() -> None:
        if edge_artist is not None:
            edge_artist.set_segments([
                [positions[first], positions[second]]
                for first, second in graph.edges
            ])

    def save_preview() -> None:
        nonlocal flattened
        flattened = _recolor_and_flatten(
            world, document, original_region_pixels, region_masks
        )
        Image.fromarray(flattened, mode="RGBA").save(output_path, format="PNG")  # type: ignore
        image.set_data(flattened)
        fig.canvas.draw_idle()

    def on_press(event) -> None:
        nonlocal dragged_node
        if event.inaxes is not ax or event.xdata is None or event.ydata is None:
            return
        offsets = node_artist.get_offsets()
        distances = np.hypot(offsets[:, 0] - event.xdata, offsets[:, 1] - event.ydata)  # type: ignore
        nearest = int(np.argmin(distances)) if len(distances) else -1
        if nearest >= 0 and distances[nearest] <= max(width, height) * 0.02:
            dragged_node = list(world.regions)[nearest]

    def on_motion(event) -> None:
        if dragged_node is None or event.inaxes is not ax:
            return
        if event.xdata is None or event.ydata is None:
            return

        x = min(max(event.xdata, 0), width - 1)
        y = min(max(event.ydata, 0), height - 1)
        position = (x, y)
        positions[dragged_node] = position
        world.regions[dragged_node].pos = _image_to_world(
            x, y, width, height, world_size
        )
        node_artist.set_offsets([
            positions[name] for name in world.regions
        ])
        labels[dragged_node].set_position((x + 8, y - 8))
        update_edges()

        old_mask = region_masks.get(dragged_node)
        column = min(max(round(x), 0), width - 1)
        row = min(max(round(y), 0), height - 1)
        if old_mask is not None and old_mask[row, column]:
            mask_changed = False
        else:
            new_mask = _connected_fill(original_region_pixels, x, y, border_pixels)
            if new_mask is None:
                region_masks.pop(dragged_node, None)
                mask_changed = old_mask is not None
            else:
                region_masks[dragged_node] = new_mask
                mask_changed = True
        if mask_changed:
            save_preview()
            ax.set_title(
                f"Matched regions: {len(region_masks)}/{len(world.regions)}; "
                "drag nodes to adjust, then close the window"
            )

    def on_release(_event) -> None:
        nonlocal dragged_node
        dragged_node = None

    fig.canvas.mpl_connect("button_press_event", on_press)
    fig.canvas.mpl_connect("motion_notify_event", on_motion)
    fig.canvas.mpl_connect("button_release_event", on_release)
    plt.show()
    return output_path
