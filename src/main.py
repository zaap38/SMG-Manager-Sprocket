"""Kivy entry point and interactive region map editor."""

from __future__ import annotations

import json
import heapq
import shutil
from pathlib import Path

from kivy.app import App
from kivy.core.image import Image as CoreImage
from kivy.core.text import Label as CoreLabel
from kivy.core.window import Window
from kivy.graphics import Color, Ellipse, Line, Rectangle
from kivy.graphics.texture import Texture
from kivy.properties import DictProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.checkbox import CheckBox
from kivy.uix.filechooser import FileChooserListView
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.screenmanager import Screen, ScreenManager
from kivy.uix.scrollview import ScrollView
from kivy.uix.spinner import Spinner
from kivy.uix.textinput import TextInput
from kivy.uix.widget import Widget

from game import Game
from rendering import DEFAULT_REGION_COLOR
from team import IRON


PROJECTS_ROOT = Path(__file__).resolve().parents[1] / "projects"


class TeamColorSpinner(Spinner):
    """Color blueprint entries by the team that owns each entry."""

    item_colors = DictProperty({})

    def set_item_colors(self, item_colors):
        self.item_colors = item_colors
        self._update_dropdown()
        self._update_selected_color()

    def _update_dropdown(self, *args):
        super()._update_dropdown(*args)
        if self._dropdown is None:
            return
        for option in self._dropdown.container.children:
            self._color_option(option)

    def _color_option(self, option):
        rgb = self.item_colors.get(option.text)
        if rgb is None:
            return
        normalized = tuple(channel / 255 for channel in rgb)
        option.background_normal = ""
        option.background_down = ""
        option.background_color = (*normalized, 1)
        luminance = sum(channel * weight for channel, weight in zip(
            normalized, (0.2126, 0.7152, 0.0722)
        ))
        option.color = (0, 0, 0, 1) if luminance > 0.55 else (1, 1, 1, 1)

    def _update_selected_color(self):
        rgb = self.item_colors.get(self.text)
        if rgb is None:
            self.background_normal = ""
            self.background_color = (0.25, 0.25, 0.25, 1)
            self.color = (1, 1, 1, 1)
            return
        normalized = tuple(channel / 255 for channel in rgb)
        self.background_normal = ""
        self.background_color = (*normalized, 1)
        luminance = sum(channel * weight for channel, weight in zip(
            normalized, (0.2126, 0.7152, 0.0722)
        ))
        self.color = (0, 0, 0, 1) if luminance > 0.55 else (1, 1, 1, 1)

    def on_text(self, *_args):
        self._update_selected_color()


def create_game_from_input(name: str, pdn_map_path: Path) -> Game:
    """Load a project Game from the JSON next to its selected PDN map."""
    project_file = pdn_map_path.parent / f"{name}.json"
    if not project_file.is_file():
        raise FileNotFoundError(f"Project metadata not found: {project_file}")

    game = Game(str(project_file))
    if not json.loads(project_file.read_text(encoding="utf-8")).get("pickle_url"):
        game.save()
    return game


def create_project_files(name: str, selected_map: Path) -> tuple[Path, Path]:
    """Create projects/<name>/<name>.json and copy the selected PDN map."""
    name = name.strip()
    invalid_chars = '<>:"/\\|?*'
    if not name or name in {".", ".."} or any(char in name for char in invalid_chars):
        raise ValueError("Project name must be a valid folder name.")
    if selected_map.suffix.casefold() != ".pdn" or not selected_map.is_file():
        raise ValueError("Choose an existing Paint.NET .pdn file.")

    PROJECTS_ROOT.mkdir(parents=True, exist_ok=True)
    project_dir = PROJECTS_ROOT / name
    if project_dir.exists():
        raise FileExistsError(f"Project '{name}' already exists.")

    project_dir.mkdir()
    try:
        map_copy = project_dir / selected_map.name
        shutil.copy2(selected_map, map_copy)
        project_file = project_dir / f"{name}.json"
        project_file.write_text(
            json.dumps(
                {"name": name, "map_file": map_copy.name},
                indent=2,
            ) + "\n",
            encoding="utf-8",
        )
        (project_dir / "history").mkdir()
    except Exception:
        shutil.rmtree(project_dir)
        raise
    return project_file, map_copy


class MapEditorWidget(Widget):
    """Kivy canvas showing the PNG and draggable region graph nodes."""

    def __init__(self, session, status_label: Label, on_select=None,
                 allow_drag: bool = True, **kwargs):
        super().__init__(**kwargs)
        self.session = session
        self.status_label = status_label
        self.on_select = on_select
        self.allow_drag = allow_drag
        self.dragged_region: str | None = None
        mountain_path = Path(__file__).resolve().parents[1] / "resources" / "sprites" / "mountain.png"
        self.mountain_texture = CoreImage(str(mountain_path)).texture
        factory_path = Path(__file__).resolve().parents[1] / "resources" / "sprites" / "factory.png"
        self.factory_texture = CoreImage(str(factory_path)).texture
        self.region_names = list(session.world.regions)
        self.texture = Texture.create(
            size=(session.width, session.height), colorfmt="rgba"
        )
        self.texture.flip_vertical()
        self._upload_texture()
        self.bind(pos=self._redraw, size=self._redraw)
        self._redraw()

    def _upload_texture(self):
        self.texture.blit_buffer(
            self.session.pixels.tobytes(), colorfmt="rgba", bufferfmt="ubyte"
        )

    def _map_bounds(self):
        scale = min(self.width / self.session.width, self.height / self.session.height)
        draw_width = self.session.width * scale
        draw_height = self.session.height * scale
        return (
            self.x + (self.width - draw_width) / 2,
            self.y + (self.height - draw_height) / 2,
            draw_width,
            draw_height,
        )

    def _image_to_screen(self, image_x: float, image_y: float):
        left, bottom, draw_width, draw_height = self._map_bounds()
        x = left + image_x / max(1, self.session.width - 1) * draw_width
        y = bottom + (self.session.height - 1 - image_y) / max(
            1, self.session.height - 1
        ) * draw_height
        return x, y

    def _screen_to_image(self, screen_x: float, screen_y: float):
        left, bottom, draw_width, draw_height = self._map_bounds()
        x = (screen_x - left) / draw_width * (self.session.width - 1)
        y = (bottom + draw_height - screen_y) / draw_height * (self.session.height - 1)
        return (
            min(max(x, 0), self.session.width - 1),
            min(max(y, 0), self.session.height - 1),
        )

    def _region_screen_positions(self):
        positions = {}
        for name, region in self.session.world.regions.items():
            image_x = region.pos[0] / self.session.world_size[0] * (self.session.width - 1)
            image_y = (1 - region.pos[1] / self.session.world_size[1]) * (self.session.height - 1)
            positions[name] = self._image_to_screen(image_x, image_y)
        return positions

    def _redraw(self, *_args):
        self.canvas.clear()  # type: ignore
        left, bottom, draw_width, draw_height = self._map_bounds()
        positions = self._region_screen_positions()
        owners = {
            team.name: team.color
            for team in self.session.world.parent.teams.values()
        }

        with self.canvas:  # type: ignore
            Color(1, 1, 1, 1)
            Rectangle(
                texture=self.texture,
                pos=(left, bottom),
                size=(draw_width, draw_height),
            )

            Color(1, 1, 1, 0.9)
            for first, second in self.session.world.borders:
                if first in positions and second in positions:
                    Line(points=(*positions[first], *positions[second]), width=1.5)

            for name, region in self.session.world.regions.items():
                center_x, center_y = positions[name]
                color = owners.get(region.owner, DEFAULT_REGION_COLOR)
                Color(*(channel / 255 for channel in color), 1)
                Ellipse(pos=(center_x - 11, center_y - 11), size=(22, 22))
                Color(0, 0, 0, 1)
                Line(circle=(center_x, center_y, 11), width=1.5)

                outline = CoreLabel(
                    text=name,
                    font_size=14,
                    bold=True,
                    color=(0, 0, 0, 1),
                )
                outline.refresh()
                label = CoreLabel(
                    text=name,
                    font_size=14,
                    bold=True,
                    color=(1, 1, 1, 1),
                )
                label.refresh()
                label_x = center_x + 13
                label_y = center_y - label.texture.height / 2
                Color(0, 0, 0, 1)
                for offset_x, offset_y in (
                    (-1, -1), (-1, 0), (-1, 1), (0, -1),
                    (0, 1), (1, -1), (1, 0), (1, 1),
                ):
                    Rectangle(
                        texture=outline.texture,
                        pos=(label_x + offset_x, label_y + offset_y),
                        size=outline.texture.size,
                    )
                Color(1, 1, 1, 1)
                Rectangle(
                    texture=label.texture,
                    pos=(label_x, label_y),
                    size=label.texture.size,
                )
                icon_x = label_x + label.texture.width + 4
                for enabled, icon_texture in (
                    (region.mountain, self.mountain_texture),
                    (region.factory, self.factory_texture),
                ):
                    if not enabled:
                        continue
                    icon_size = 20
                    Color(1, 1, 1, 1)
                    Rectangle(
                        texture=icon_texture,
                        pos=(icon_x, center_y - icon_size / 2),
                        size=(icon_size, icon_size),
                    )
                    icon_x += icon_size + 3

                if region.troops:
                    tank_x = center_x + 13
                    tank_labels = []
                    for stack in region.troops:
                        tank_label = CoreLabel(
                            text=f"{stack.quantity}x {stack.blueprint_name}",
                            font_size=12,
                            color=(1, 1, 1, 1),
                        )
                        tank_label.refresh()
                        tank_labels.append((stack, tank_label))
                    total_height = sum(
                        label.texture.height + 6 for _, label in tank_labels
                    )
                    tank_y = center_y - 20 - total_height
                    for stack, tank_label in tank_labels:
                        box_width = tank_label.texture.width + 8
                        box_height = tank_label.texture.height + 4
                        box_y = tank_y
                        Color(0, 0, 0, 0.75)
                        Rectangle(
                            pos=(tank_x - 4, box_y - 2),
                            size=(box_width, box_height),
                        )
                        team_color = owners.get(stack.owner, DEFAULT_REGION_COLOR)
                        Color(*(channel / 255 for channel in team_color), 1)
                        Line(
                            rectangle=(tank_x - 4, box_y - 2, box_width, box_height),
                            width=1.5,
                        )
                        Color(1, 1, 1, 1)
                        Rectangle(
                            texture=tank_label.texture,
                            pos=(tank_x, box_y),
                            size=tank_label.texture.size,
                        )
                        tank_y += tank_label.texture.height + 6

    def on_touch_down(self, touch):
        if not self.collide_point(*touch.pos):
            return super().on_touch_down(touch)
        positions = self._region_screen_positions()
        nearest = None
        nearest_distance = 20
        for name, (x, y) in positions.items():
            distance = ((touch.x - x) ** 2 + (touch.y - y) ** 2) ** 0.5
            if distance < nearest_distance:
                nearest = name
                nearest_distance = distance
        if nearest is None:
            return super().on_touch_down(touch)
        if self.on_select is not None:
            self.on_select(nearest)
        if not self.allow_drag:
            return True
        self.dragged_region = nearest
        touch.grab(self)
        return True

    def on_touch_move(self, touch):
        if touch.grab_current is not self or self.dragged_region is None:
            return super().on_touch_move(touch)
        x, y = self._screen_to_image(touch.x, touch.y)
        if self.session.move_region(self.dragged_region, x, y):
            self._upload_texture()
            self.status_label.text = self.session.status
        self._redraw()
        return True

    def on_touch_up(self, touch):
        if touch.grab_current is self:
            touch.ungrab(self)
            self.dragged_region = None
            return True
        return super().on_touch_up(touch)


class HomeScreen(Screen):
    def __init__(self, app, **kwargs):
        super().__init__(**kwargs)
        self.app = app
        layout = BoxLayout(orientation="vertical", spacing=12, padding=24)
        layout.add_widget(Label(text="SMG Manager", font_size=32))
        for caption, destination in (
            ("New project", "new_project"),
            ("Manage projects", "manage_projects"),
        ):
            button = Button(text=caption, size_hint=(1, None), height=54)
            button.bind(on_release=lambda _button, screen=destination: self.app.show(screen))
            layout.add_widget(button)
        quit_button = Button(text="Quit", size_hint=(1, None), height=54)
        quit_button.bind(on_release=lambda *_: self.app.stop())
        layout.add_widget(quit_button)
        self.add_widget(layout)


class NewProjectScreen(Screen):
    def __init__(self, app, **kwargs):
        super().__init__(**kwargs)
        self.app = app
        layout = BoxLayout(orientation="vertical", spacing=8, padding=12)
        layout.add_widget(Label(text="New project", size_hint_y=None, height=36))
        self.name_input = TextInput(
            hint_text="Project name", multiline=False, size_hint_y=None, height=42
        )
        layout.add_widget(self.name_input)
        self.selection_label = Label(
            text="Choose a Paint.NET map (.pdn)", size_hint_y=None, height=30
        )
        layout.add_widget(self.selection_label)
        self.file_chooser = FileChooserListView(
            path=str(Path.cwd()), filters=["*.pdn"], dirselect=False, multiselect=False
        )
        self.file_chooser.bind(selection=self._selection_changed)
        layout.add_widget(self.file_chooser)

        actions = BoxLayout(size_hint_y=None, height=48, spacing=8)
        create = Button(text="Create project")
        create.bind(on_release=self._create_project)
        back = Button(text="Back")
        back.bind(on_release=lambda *_: self.app.show("home"))
        actions.add_widget(create)
        actions.add_widget(back)
        layout.add_widget(actions)
        self.add_widget(layout)

    def _selection_changed(self, _chooser, selection):
        self.selection_label.text = (
            f"Selected map: {selection[0]}" if selection else "Choose a Paint.NET map (.pdn)"
        )

    def _create_project(self, *_args):
        name = self.name_input.text.strip()
        selection = self.file_chooser.selection
        if not name or not selection:
            self.app.message("Enter a project name and choose a .pdn map.")
            return
        try:
            _project_file, copied_map = create_project_files(
                name, Path(selection[0])
            )
            game = create_game_from_input(name, copied_map)
        except NotImplementedError as error:
            self.app.message(str(error))
            return
        except Exception as error:
            self.app.message(f"Could not create project: {error}")
            return
        self.app.open_game(game, create_map=True)


class ManageProjectsScreen(Screen):
    def __init__(self, app, **kwargs):
        super().__init__(**kwargs)
        self.app = app
        layout = BoxLayout(orientation="vertical", spacing=8, padding=12)
        layout.add_widget(Label(text="Manage projects", size_hint_y=None, height=36))
        self.scroll = ScrollView()
        self.project_rows = BoxLayout(orientation="vertical", spacing=6, size_hint_y=None)
        self.project_rows.bind(minimum_height=self.project_rows.setter("height"))
        self.scroll.add_widget(self.project_rows)
        layout.add_widget(self.scroll)
        back = Button(text="Back", size_hint_y=None, height=48)
        back.bind(on_release=lambda *_: self.app.show("home"))
        layout.add_widget(back)
        self.add_widget(layout)

    def on_pre_enter(self, *_args):
        self.refresh()

    def refresh(self):
        self.project_rows.clear_widgets()
        projects = self.app.project_directories()
        if not projects:
            self.project_rows.add_widget(
                Label(text="No projects found", size_hint_y=None, height=48)
            )
            return
        for project_dir in projects:
            row = BoxLayout(size_hint_y=None, height=48, spacing=6)
            row.add_widget(Label(text=project_dir.name, halign="left"))
            open_button = Button(text="Open", size_hint_x=None, width=100)
            open_button.bind(
                on_release=lambda _button, path=project_dir: self._open_project(path)
            )
            delete_button = Button(text="Delete", size_hint_x=None, width=100)
            delete_button.bind(
                on_release=lambda _button, path=project_dir: self._confirm_delete(path)
            )
            row.add_widget(open_button)
            row.add_widget(delete_button)
            self.project_rows.add_widget(row)

    def _open_project(self, project_dir: Path):
        map_files = sorted(project_dir.glob("*.pdn"))
        if not map_files:
            self.app.message(f"No .pdn map found in {project_dir.name}.")
            return
        try:
            game = create_game_from_input(project_dir.name, map_files[0])
        except NotImplementedError as error:
            self.app.message(str(error))
            return
        except Exception as error:
            self.app.message(f"Could not open project: {error}")
            return
        self.app.open_game(game)

    def _confirm_delete(self, project_dir: Path):
        content = BoxLayout(orientation="vertical", spacing=8, padding=12)
        content.add_widget(Label(text=f"Delete project '{project_dir.name}' and its files?"))
        actions = BoxLayout(size_hint_y=None, height=44, spacing=8)
        popup = Popup(title="Confirm delete", content=content, size_hint=(0.6, 0.3))
        cancel = Button(text="Cancel")
        delete = Button(text="Delete")
        cancel.bind(on_release=popup.dismiss)

        def delete_project(*_args):
            self.app.delete_project_directory(project_dir)
            popup.dismiss()
            self.refresh()

        delete.bind(on_release=delete_project)
        actions.add_widget(cancel)
        actions.add_widget(delete)
        content.add_widget(actions)
        popup.open()


class MapEditorScreen(Screen):
    def __init__(self, app, game: Game, auto_create_regions: bool = False, **kwargs):
        super().__init__(**kwargs)
        self.app = app
        self.game = game
        self.session = game.world.render(auto_create_regions=auto_create_regions)
        if auto_create_regions:
            game.save()
        self.selected_region: str | None = None

        layout = BoxLayout(orientation="horizontal", padding=8, spacing=8)
        side_panel = BoxLayout(
            orientation="vertical", size_hint_y=None, spacing=8, padding=4
        )
        side_panel.bind(minimum_height=side_panel.setter("height"))
        side_scroll = ScrollView(
            size_hint=(None, 1), width=300, do_scroll_x=False
        )
        side_scroll.add_widget(side_panel)
        heading = "Map creation" if auto_create_regions else "Map editor"
        side_panel.add_widget(Label(text=heading, font_size=22, size_hint_y=None, height=42))
        self.status = Label(
            text=self.session.status,
            size_hint_y=None,
            height=54,
        )
        side_panel.add_widget(self.status)
        side_panel.add_widget(Label(text="Selected region", size_hint_y=None, height=28))
        self.region_name = TextInput(
            hint_text="Select a node", multiline=False, size_hint_y=None, height=40
        )
        self.region_name.bind(on_text_validate=self._rename_region)
        side_panel.add_widget(self.region_name)
        rename = Button(text="Rename region", size_hint_y=None, height=42)
        rename.bind(on_release=self._rename_region)
        side_panel.add_widget(rename)

        terrain_row = BoxLayout(size_hint_y=None, height=38, spacing=4)
        terrain_row.add_widget(Label(text="Mountain", size_hint_x=1))
        self.mountain_checkbox = CheckBox(size_hint_x=None, width=48)
        self.mountain_checkbox.bind(active=self._mountain_changed)
        terrain_row.add_widget(self.mountain_checkbox)
        terrain_row.add_widget(Label(text="Factory", size_hint_x=1))
        self.factory_checkbox = CheckBox(size_hint_x=None, width=48)
        self.factory_checkbox.bind(active=self._factory_changed)
        terrain_row.add_widget(self.factory_checkbox)
        side_panel.add_widget(terrain_row)

        side_panel.add_widget(Label(text="Teams", size_hint_y=None, height=28))
        self.team_name = TextInput(
            hint_text="Team name", multiline=False, size_hint_y=None, height=38
        )
        side_panel.add_widget(self.team_name)
        rgb_row = BoxLayout(size_hint_y=None, height=38, spacing=4)
        self.team_rgb = [
            TextInput(
                hint_text=channel,
                text="0",
                input_filter="int",
                multiline=False,
            )
            for channel in ("R", "G", "B")
        ]
        for field in self.team_rgb:
            rgb_row.add_widget(field)
        side_panel.add_widget(rgb_row)
        add_team = Button(text="Create team", size_hint_y=None, height=40)
        add_team.bind(on_release=self._create_team)
        side_panel.add_widget(add_team)
        self.team_summary = Label(text="No teams", size_hint_y=None, height=40)
        side_panel.add_widget(self.team_summary)

        side_panel.add_widget(Label(text="Assign capital", size_hint_y=None, height=28))
        self.capital_team = Spinner(
            text="No capital",
            values=("No capital",),
            size_hint_y=None,
            height=38,
            disabled=True,
        )
        self._syncing_capital = False
        self.capital_team.bind(text=self._capital_selection_changed)
        side_panel.add_widget(self.capital_team)

        side_panel.add_widget(Label(text="Graph edge", size_hint_y=None, height=28))
        self.edge_first = Spinner(text="First region", size_hint_y=None, height=40)
        self.edge_second = Spinner(text="Second region", size_hint_y=None, height=40)
        side_panel.add_widget(self.edge_first)
        side_panel.add_widget(self.edge_second)
        add_edge = Button(text="Add edge", size_hint_y=None, height=42)
        add_edge.bind(on_release=self._add_edge)
        side_panel.add_widget(add_edge)
        self.edge_rows = BoxLayout(orientation="vertical", spacing=4, size_hint_y=None)
        self.edge_rows.bind(minimum_height=self.edge_rows.setter("height"))
        edge_scroll = ScrollView(size_hint_y=None, height=150)
        edge_scroll.add_widget(self.edge_rows)
        side_panel.add_widget(edge_scroll)

        save = Button(text="Save project", size_hint_y=None, height=44)
        save.bind(on_release=self._save_project)
        side_panel.add_widget(save)
        finish_text = "Finish map creation" if auto_create_regions else "Return to map"
        finish = Button(text=finish_text, size_hint_y=None, height=42)
        finish.bind(on_release=self._finish_map_creation)
        side_panel.add_widget(finish)

        self.map_widget = MapEditorWidget(
            self.session, self.status, on_select=self._select_region
        )
        layout.add_widget(self.map_widget)
        layout.add_widget(side_scroll)
        self.add_widget(layout)
        self._refresh_edge_controls()
        self._refresh_teams()

    def _select_region(self, name: str):
        self.selected_region = name
        region = self.game.world.regions[name]
        self.region_name.text = name
        self.mountain_checkbox.active = region.mountain
        self.factory_checkbox.active = region.factory
        self._syncing_capital = True
        self.capital_team.text = region.capital or "No capital"
        self._syncing_capital = False
        self.capital_team.disabled = False
        self.status.text = f"Selected: {name} | {self.session.status}"

    def _mountain_changed(self, _checkbox, active: bool):
        if self.selected_region is not None:
            self.game.world.regions[self.selected_region].mountain = active
            self.map_widget._redraw()

    def _factory_changed(self, _checkbox, active: bool):
        if self.selected_region is not None:
            self.game.world.regions[self.selected_region].factory = active
            self.map_widget._redraw()

    def _create_team(self, *_args):
        name = self.team_name.text.strip()
        if not name:
            self.app.message("Enter a team name.")
            return
        if name in self.game.teams:
            self.app.message(f"Team '{name}' already exists.")
            return
        try:
            color = tuple(int(field.text) for field in self.team_rgb)
        except ValueError:
            self.app.message("Enter RGB integers from 0 to 255.")
            return
        if any(channel < 0 or channel > 255 for channel in color):
            self.app.message("RGB values must be between 0 and 255.")
            return
        self.game.add_team(name, color)  # type: ignore
        self.team_name.text = ""
        self._refresh_teams()
        self._refresh_map()

    def _refresh_teams(self):
        names = tuple(self.game.teams)
        self.capital_team.values = ("No capital",) + names
        if self.capital_team.text not in self.capital_team.values:
            self._syncing_capital = True
            self.capital_team.text = "No capital"
            self._syncing_capital = False
        self.team_summary.text = (
            "\n".join(
                f"{team.name}: {team.color}"
                for team in self.game.teams.values()
            )
            or "No teams"
        )

    def _capital_selection_changed(self, _spinner, value: str):
        if self._syncing_capital or self.selected_region is None:
            return
        team_name = None if value == "No capital" else value
        try:
            self.game.world.set_capital(self.selected_region, team_name)
        except ValueError as error:
            self.app.message(str(error))
            return
        self._refresh_map()
        self.status.text = f"Capital updated | {self.session.status}"

    def _refresh_map(self):
        self.session.refresh()
        self.map_widget._upload_texture()
        self.map_widget._redraw()

    def _rename_region(self, *_args):
        if self.selected_region is None:
            self.app.message("Select a region node first.")
            return
        new_name = self.region_name.text.strip()
        try:
            self.game.world.rename_region(self.selected_region, new_name)
        except ValueError as error:
            self.app.message(str(error))
            return
        old_name = self.selected_region
        if old_name in self.session.region_masks:
            self.session.region_masks[new_name] = self.session.region_masks.pop(old_name)
        self.selected_region = new_name
        self._refresh_edge_controls()
        self._refresh_teams()
        self.map_widget._redraw()
        self.status.text = f"Renamed to {new_name} | {self.session.status}"

    def _refresh_edge_controls(self):
        names = tuple(self.game.world.regions)
        self.edge_first.values = names
        self.edge_second.values = names
        if names:
            if self.edge_first.text not in names:
                self.edge_first.text = names[0]
            if self.edge_second.text not in names:
                self.edge_second.text = names[min(1, len(names) - 1)]
        self.edge_rows.clear_widgets()
        for first, second in self.game.world.borders:
            row = BoxLayout(size_hint_y=None, height=36, spacing=4)
            row.add_widget(Label(text=f"{first} — {second}"))
            remove = Button(text="Remove", size_hint_x=None, width=70)
            remove.bind(
                on_release=lambda _button, a=first, b=second: self._remove_edge(a, b)
            )
            row.add_widget(remove)
            self.edge_rows.add_widget(row)

    def _add_edge(self, *_args):
        first, second = self.edge_first.text, self.edge_second.text
        if first not in self.game.world.regions or second not in self.game.world.regions:
            self.app.message("Choose two regions for the edge.")
            return
        if first == second:
            self.app.message("An edge must connect two different regions.")
            return
        self.game.world.add_border(first, second)
        self._refresh_edge_controls()
        self.map_widget._redraw()

    def _remove_edge(self, first: str, second: str):
        self.game.world.remove_border(first, second)
        self._refresh_edge_controls()
        self.map_widget._redraw()

    def _save_project(self, *_args):
        try:
            self.game.save()
        except Exception as error:
            self.app.message(f"Could not save project: {error}")
            return
        self.status.text = f"Saved | {self.session.status}"

    def _finish_map_creation(self, *_args):
        try:
            self.game.save()
        except Exception as error:
            self.app.message(f"Could not save project: {error}")
            return
        self.app.open_game(self.game)


class ProjectManagementScreen(Screen):
    """Manage teams, ownership, blueprints, and tank stacks on a fixed map."""

    def __init__(self, app, game: Game, **kwargs):
        super().__init__(**kwargs)
        self.app = app
        self.game = game
        self.session = game.world.render()
        self.selected_region: str | None = None
        self.pending_blueprint: Path | None = None
        self._syncing_owner = False
        self._syncing_team = False
        self._move_inputs = []

        root = BoxLayout(orientation="vertical", padding=8, spacing=6)
        self.resource_bar = BoxLayout(
            orientation="horizontal", size_hint_y=None, height=42, spacing=12,
            padding=(10, 4),
        )
        root.add_widget(self.resource_bar)
        layout = BoxLayout(orientation="horizontal", spacing=8)
        controls = BoxLayout(orientation="vertical", size_hint_y=None, spacing=7, padding=4)
        controls.bind(minimum_height=controls.setter("height"))
        side_scroll = ScrollView(size_hint=(None, 1), width=460, do_scroll_x=False)
        side_scroll.add_widget(controls)

        controls.add_widget(Label(text=f"Manage: {game.name}", font_size=22,
                                  size_hint_y=None, height=42))
        self.status = Label(text="Select a region on the map", size_hint_y=None, height=44)
        controls.add_widget(self.status)

        controls.add_widget(Label(text="Region owner", size_hint_y=None, height=28))
        self.owner_spinner = Spinner(
            text="No owner", values=("No owner",), size_hint_y=None, height=38,
            disabled=True,
        )
        self.owner_spinner.bind(text=self._owner_changed)
        controls.add_widget(self.owner_spinner)

        controls.add_widget(Label(text="Deploy tanks", size_hint_y=None, height=30))
        self.iron_label = Label(text="IRON: 0", size_hint_y=None, height=28)
        controls.add_widget(self.iron_label)

        controls.add_widget(Label(text="Blueprint team", size_hint_y=None, height=28))
        self.blueprint_team_spinner = Spinner(
            text="Select team", values=(), size_hint_y=None, height=38
        )
        self.blueprint_team_spinner.bind(text=self._team_changed)
        controls.add_widget(self.blueprint_team_spinner)
        blueprint_actions = BoxLayout(size_hint_y=None, height=38, spacing=5)
        self.blueprint_path_label = Label(text="No blueprint selected", halign="left")
        browse = Button(text="Browse", size_hint_x=None, width=82)
        browse.bind(on_release=self._browse_blueprint)
        blueprint_actions.add_widget(self.blueprint_path_label)
        blueprint_actions.add_widget(browse)
        controls.add_widget(blueprint_actions)
        cost_row = BoxLayout(size_hint_y=None, height=38, spacing=5)
        add_blueprint = Button(text="Add blueprint")
        add_blueprint.bind(on_release=self._add_blueprint)
        cost_row.add_widget(add_blueprint)
        controls.add_widget(cost_row)

        self.blueprint_spinner = TeamColorSpinner(
            text="Select blueprint", values=(), size_hint_y=None, height=38
        )
        self.blueprint_spinner.bind(text=self._update_production_preview)
        controls.add_widget(self.blueprint_spinner)
        production_row = BoxLayout(size_hint_y=None, height=38, spacing=5)
        self.quantity_input = TextInput(
            hint_text="Tank quantity", text="1", input_filter="int", multiline=False
        )
        self.quantity_input.bind(text=self._update_production_preview)
        self.quantity_input.bind(on_text_validate=self._produce_tanks)
        self.produce_button = Button(
            text="Produce (0 IRON)", size_hint_x=None, width=150
        )
        self.produce_button.bind(on_release=self._produce_tanks)
        production_row.add_widget(self.quantity_input)
        production_row.add_widget(self.produce_button)
        controls.add_widget(production_row)

        controls.add_widget(Label(
            text="Set region tank count", size_hint_y=None, height=30
        ))
        region_count_row = BoxLayout(size_hint_y=None, height=36, spacing=4)
        self.region_blueprint_spinner = TeamColorSpinner(
            text="Select tank stack", values=(), size_hint_x=1
        )
        self.region_blueprint_spinner.bind(text=self._region_stack_changed)
        self.region_count_input = TextInput(
            text="", hint_text="Count", input_filter="int", multiline=False,
            size_hint_x=None, width=52,
        )
        self.region_count_input.bind(on_text_validate=self._set_selected_tank_count)
        set_region_count = Button(text="Set", size_hint_x=None, width=48)
        set_region_count.bind(on_release=self._set_selected_tank_count)
        region_count_row.add_widget(self.region_blueprint_spinner)
        region_count_row.add_widget(self.region_count_input)
        region_count_row.add_widget(set_region_count)
        controls.add_widget(region_count_row)

        controls.add_widget(Label(
            text="Move tanks", size_hint_y=None, height=30
        ))
        troop_actions = BoxLayout(size_hint_y=None, height=34, spacing=4)
        select_all = Button(text="Select all")
        select_all.bind(on_release=self._select_all_tanks)
        troop_actions.add_widget(select_all)
        controls.add_widget(troop_actions)
        troop_scroll = ScrollView(size_hint_y=None, height=126, do_scroll_x=False)
        self.troop_rows = BoxLayout(
            orientation="vertical", spacing=3, size_hint_y=None
        )
        self.troop_rows.bind(minimum_height=self.troop_rows.setter("height"))
        troop_scroll.add_widget(self.troop_rows)
        controls.add_widget(troop_scroll)

        controls.add_widget(Label(text="Move destination", size_hint_y=None, height=28))
        self.destination_spinner = Spinner(
            text="Destination region", values=(), size_hint_y=None, height=38
        )
        self.destination_spinner.bind(text=self._refresh_move_field_ranges)
        controls.add_widget(self.destination_spinner)
        move_selected = Button(
            text="Move selected tanks", size_hint_y=None, height=38
        )
        move_selected.bind(on_release=self._move_selected_tanks)
        controls.add_widget(move_selected)

        save = Button(text="Save project", size_hint_y=None, height=42)
        save.bind(on_release=self._save_project)
        controls.add_widget(save)
        back = Button(text="Project menu", size_hint_y=None, height=40)
        back.bind(on_release=lambda *_: self.app.show("home"))
        controls.add_widget(back)

        self.map_widget = MapEditorWidget(
            self.session, self.status, on_select=self._select_region, allow_drag=False
        )
        map_area = FloatLayout()
        map_area.add_widget(self.map_widget)
        edit_map = Button(
            text="Map editor", size_hint=(None, None), size=(140, 42),
            pos_hint={"right": 0.99, "top": 0.99},
        )
        edit_map.bind(on_release=lambda *_: self.app.open_map_editor(self.game))
        map_area.add_widget(edit_map)
        layout.add_widget(map_area)
        layout.add_widget(side_scroll)
        root.add_widget(layout)
        self.add_widget(root)
        self._refresh_team_controls()

    def _select_region(self, name: str):
        self.selected_region = name
        region = self.game.world.regions[name]
        self._syncing_owner = True
        self.owner_spinner.text = region.owner or "No owner"
        self._syncing_owner = False
        self.owner_spinner.disabled = False
        self.status.text = f"Selected {name} | {self.session.status}"
        self._refresh_region_controls()

    def _owner_changed(self, _spinner, value: str):
        if self._syncing_owner or self.selected_region is None:
            return
        owner = None if value == "No owner" else value
        try:
            self.game.world.set_owner(self.selected_region, owner)
            self.game.save()
        except (ValueError, OSError) as error:
            self.app.message(str(error))
            return
        self._refresh_map()
        self._refresh_region_controls()
        self.status.text = f"Owner updated | {self.session.status}"

    def _team_changed(self, _spinner, _value: str):
        if self._syncing_team:
            return
        if self.pending_blueprint is not None:
            expected_folder = (
                Path(self.game.root) / "blueprints" / self.blueprint_team_spinner.text
            )
            if self.pending_blueprint.parent != expected_folder:
                self.pending_blueprint = None
                self.blueprint_path_label.text = "No blueprint selected"
        self._refresh_team_controls()

    def _refresh_team_controls(self):
        team_names = tuple(self.game.teams)
        self.blueprint_team_spinner.values = team_names
        self.owner_spinner.values = ("No owner",) + team_names
        if not team_names:
            self._syncing_team = True
            self.blueprint_team_spinner.text = "No teams"
            self._syncing_team = False
            self.blueprint_team_spinner.disabled = True
            self.blueprint_spinner.values = ()
            self.blueprint_spinner.set_item_colors({})
            self.blueprint_spinner.text = "No blueprints"
            self.iron_label.text = "IRON: 0"
            return
        self.blueprint_team_spinner.disabled = False
        if self.blueprint_team_spinner.text not in team_names:
            self._syncing_team = True
            self.blueprint_team_spinner.text = team_names[0]
            self._syncing_team = False
        self._refresh_resource_bar()
        self._refresh_region_controls()

    def _refresh_region_controls(self):
        self.troop_rows.clear_widgets()
        self._move_inputs = []
        if self.selected_region is None:
            self.quantity_input.disabled = True
            self.produce_button.disabled = True
            self.iron_label.text = "IRON: 0"
            self.blueprint_spinner.values = ()
            self.blueprint_spinner.set_item_colors({})
            self.blueprint_spinner.text = "No blueprints"
            self.destination_spinner.values = ()
            self.destination_spinner.text = "Destination region"
            self.region_blueprint_spinner.values = ()
            self.region_blueprint_spinner.text = "Select tank stack"
            self.region_count_input.text = ""
            self.troop_rows.add_widget(
                Label(text="Select a region on the map", size_hint_y=None, height=32)
            )
            self._update_production_preview()
            return
        region = self.game.world.regions[self.selected_region]
        can_produce = region.is_capital() or region.factory
        owner = self.game.teams.get(region.owner)
        blueprint_names = tuple(owner.blueprints) if owner is not None else ()
        self.blueprint_spinner.set_item_colors({
            blueprint_name: owner.color for blueprint_name in blueprint_names
        } if owner is not None else {})
        self.blueprint_spinner.values = blueprint_names
        if blueprint_names:
            if self.blueprint_spinner.text not in blueprint_names:
                self.blueprint_spinner.text = blueprint_names[0]
        else:
            self.blueprint_spinner.text = "No blueprints"
        self.iron_label.text = (
            f"IRON: {owner.resources.get(IRON, 0):g}" if owner else "IRON: 0"
        )
        can_produce = can_produce and owner is not None and bool(blueprint_names)
        self.quantity_input.disabled = not can_produce
        self.produce_button.disabled = not can_produce
        self._update_production_preview()
        stack_labels = tuple(
            f"{stack.blueprint_name} ({stack.owner})" for stack in region.troops
        )
        self._region_stacks_by_label = {
            f"{stack.blueprint_name} ({stack.owner})": stack for stack in region.troops
        }
        self.region_blueprint_spinner.set_item_colors({
            label: self.game.teams[stack.owner].color
            for label, stack in self._region_stacks_by_label.items()
            if stack.owner in self.game.teams
        })
        self.region_blueprint_spinner.values = stack_labels
        if self.region_blueprint_spinner.text not in self._region_stacks_by_label:
            self.region_blueprint_spinner.text = (
                stack_labels[0] if stack_labels else "No tank stacks"
            )
        self._region_stack_changed(self.region_blueprint_spinner,
                                   self.region_blueprint_spinner.text)
        # Stacks deployed in this region stay at the top of the control list.
        for stack in region.troops:
            row = BoxLayout(size_hint_y=None, height=34, spacing=4)
            row.add_widget(Label(
                text=f"{stack.blueprint_name} ({stack.owner})", halign="left",
                size_hint_x=1,
            ))
            move_input = TextInput(
                text=str(stack.quantity), hint_text="Move", input_filter="int",
                multiline=False, size_hint_x=None, width=42,
            )
            self._move_inputs.append((stack, move_input))
            move_input.background_color = (1, 1, 1, 1)
            move_input.bind(
                on_text_validate=lambda field, target=stack:
                self._move_tanks(target, field.text)
            )
            move = Button(text="Move", size_hint_x=None, width=48)
            move.bind(
                on_release=lambda _button, target=stack, field=move_input:
                self._move_tanks(target, field.text)
            )
            row.add_widget(move_input)
            row.add_widget(move)
            self.troop_rows.add_widget(row)

        if not region.troops:
            self.troop_rows.add_widget(
                Label(text="No tanks in this region", size_hint_y=None, height=32)
            )
        destinations = tuple(name for name in self.game.world.regions
                             if name != self.selected_region)
        self.destination_spinner.values = destinations
        self.destination_spinner.text = destinations[0] if destinations else "No destination"
        self._refresh_move_field_ranges()

    def _update_production_preview(self, *_args):
        quantity_text = self.quantity_input.text.strip()
        try:
            quantity = int(quantity_text)
        except ValueError:
            quantity = 0

        team = None
        if self.selected_region is not None:
            region = self.game.world.regions[self.selected_region]
            team = self.game.teams.get(region.owner)
        blueprint = (
            team.blueprints.get(self.blueprint_spinner.text)
            if team is not None else None
        )
        total_cost = blueprint.cost * quantity if blueprint is not None else 0
        self.produce_button.text = f"Produce ({total_cost:g} IRON)"

    def _stack_movement_points(self, stack) -> int:
        team = self.game.teams.get(stack.owner)
        if team is None:
            return 0
        blueprint = team.blueprints.get(stack.blueprint_name)
        if blueprint is None:
            return 0
        # Older saved TankData objects predate the movement_points field.
        return int(getattr(blueprint, "movement_points", 2))

    def _route_movement_cost(self, stack, destination: str) -> float:
        if self.selected_region is None:
            return float("inf")
        world = self.game.world
        source = self.selected_region
        if source == destination:
            return 0
        movement_points = self._stack_movement_points(stack)
        mountain_penalty = movement_points != 1
        pending = [(0, source)]
        best_cost = {source: 0}
        while pending:
            cost, current = heapq.heappop(pending)
            if current == destination:
                return cost
            if cost != best_cost[current]:
                continue
            for neighbor in world.regions[current].neighbors:
                if neighbor not in world.regions:
                    continue
                step_cost = 1 + int(
                    mountain_penalty and world.regions[neighbor].mountain
                )
                new_cost = cost + step_cost
                if new_cost < best_cost.get(neighbor, float("inf")):
                    best_cost[neighbor] = new_cost
                    heapq.heappush(pending, (new_cost, neighbor))
        return float("inf")

    def _refresh_move_field_ranges(self, *_args):
        destination = self.destination_spinner.text
        for stack, field in self._move_inputs:
            in_range = (
                destination in self.game.world.regions
                and self._route_movement_cost(stack, destination)
                <= self._stack_movement_points(stack)
            )
            field.background_color = (
                (1, 0.58, 0.58, 1) if not in_range else (1, 1, 1, 1)
            )

    def _region_stack_changed(self, _spinner, value: str):
        stack = getattr(self, "_region_stacks_by_label", {}).get(value)
        self.region_count_input.text = str(stack.quantity) if stack else ""

    def _set_selected_tank_count(self, *_args):
        label = self.region_blueprint_spinner.text
        stack = getattr(self, "_region_stacks_by_label", {}).get(label)
        if stack is None:
            self.app.message("Select a tank stack in this region first.")
            return
        self._set_tank_count(stack, self.region_count_input.text)

    def _select_all_tanks(self, *_args):
        for stack, field in self._move_inputs:
            field.text = str(stack.quantity)

    def _move_selected_tanks(self, *_args):
        if self.selected_region is None:
            self.app.message("Select a source region on the map first.")
            return
        selected = []
        try:
            for stack, field in self._move_inputs:
                quantity = int(field.text)
                if quantity < 0 or quantity > stack.quantity:
                    raise ValueError(
                        f"Move quantity for {stack.blueprint_name} must be between 0 and {stack.quantity}."
                    )
                if quantity:
                    selected.append((stack, quantity))
            if not selected:
                raise ValueError("Enter a positive move count for at least one tank stack.")
            destination = self.destination_spinner.text
            if destination not in self.game.world.regions:
                raise ValueError("Choose a destination region.")
            if destination == self.selected_region:
                raise ValueError("Choose a different destination region.")
            for stack, quantity in selected:
                self.game.world.move_tank_stack(
                    self.selected_region, destination, stack, quantity
                )
            self.game.save()
        except (ValueError, OSError) as error:
            self.app.message(str(error))
            return
        self._refresh_region_controls()
        self.map_widget._redraw()
        self.status.text = f"Moved selected tanks to {destination} | {self.session.status}"

    def _set_tank_count(self, stack, count_text: str):
        if self.selected_region is None:
            return
        try:
            quantity = int(count_text)
            self.game.world.set_tank_count(self.selected_region, stack, quantity)
            self.game.save()
        except (ValueError, OSError) as error:
            self.app.message(str(error))
            return
        self._refresh_region_controls()
        self.map_widget._redraw()
        self.status.text = f"Tank count updated | {self.session.status}"

    def _refresh_resource_bar(self):
        self.resource_bar.clear_widgets()
        for team in self.game.teams.values():
            resources = "  |  ".join(
                f"{name}: {amount:g}" for name, amount in team.resources.items()
            ) or "No resources"
            self.resource_bar.add_widget(
                Label(text=f"{team.name}  {resources}", halign="left")
            )

    def _browse_blueprint(self, *_args):
        chooser = FileChooserListView(
            path=str(Path.home()), filters=["*.blueprint"], multiselect=False,
            dirselect=False
        )
        content = BoxLayout(orientation="vertical", spacing=6, padding=8)
        content.add_widget(chooser)
        actions = BoxLayout(size_hint_y=None, height=42, spacing=6)
        popup = Popup(title="Choose blueprint file", content=content, size_hint=(0.85, 0.85))
        use_file = Button(text="Use selected file")
        cancel = Button(text="Cancel")
        cancel.bind(on_release=popup.dismiss)

        def select_file(*_button_args):
            if not chooser.selection:
                self.app.message("Select a .blueprint file first.")
                return
            team_name = self.blueprint_team_spinner.text
            if team_name not in self.game.teams:
                self.app.message("Choose a team before browsing for a blueprint.")
                return
            source = Path(chooser.selection[0])
            if source.suffix.casefold() != ".blueprint" or not source.is_file():
                self.app.message("Choose an existing .blueprint file.")
                return
            team_folder = Path(self.game.root) / "blueprints" / team_name
            try:
                team_folder.resolve().relative_to(Path(self.game.root).resolve())
                team_folder.mkdir(parents=True, exist_ok=True)
                self.pending_blueprint = team_folder / source.name
                if source.resolve() != self.pending_blueprint.resolve():
                    shutil.copy2(source, self.pending_blueprint)
            except (OSError, ValueError) as error:
                self.app.message(f"Could not add blueprint to project: {error}")
                return
            self.blueprint_path_label.text = self.pending_blueprint.name
            popup.dismiss()

        use_file.bind(on_release=select_file)
        actions.add_widget(use_file)
        actions.add_widget(cancel)
        content.add_widget(actions)
        popup.open()

    def _add_blueprint(self, *_args):
        if self.blueprint_team_spinner.text not in self.game.teams:
            self.app.message("Choose a team first.")
            return
        if self.pending_blueprint is None:
            self.app.message("Choose a blueprint file first.")
            return
        try:
            self.game.add_blueprint_to_team(
                self.blueprint_team_spinner.text, str(self.pending_blueprint)
            )
            self.game.save()
        except (ValueError, OSError) as error:
            self.app.message(str(error))
            return
        self._refresh_team_controls()
        self.status.text = f"Blueprint added to {self.blueprint_team_spinner.text}"

    def _produce_tanks(self, *_args):
        if self.selected_region is None:
            self.app.message("Select a production region on the map first.")
            return
        region = self.game.world.regions[self.selected_region]
        if region.owner not in self.game.teams:
            self.app.message("Assign an owner to this region before producing tanks.")
            return
        if not (region.is_capital() or region.factory):
            self.app.message("Tanks can only be produced at capitals or factories.")
            return
        try:
            quantity = int(self.quantity_input.text)
            self.game.produce_tanks(
                region.owner,
                self.blueprint_spinner.text,
                self.selected_region,
                quantity,
            )
            self.game.save()
        except (ValueError, OSError) as error:
            self.app.message(str(error))
            return
        self._refresh_team_controls()
        self._refresh_region_controls()
        self.map_widget._redraw()
        self.status.text = f"Produced tanks in {self.selected_region} | {self.session.status}"

    def _move_tanks(self, stack, quantity_text: str):
        if self.selected_region is None:
            self.app.message("Select a source region on the map first.")
            return
        destination = self.destination_spinner.text
        try:
            quantity = int(quantity_text)
            self.game.world.move_tank_stack(
                self.selected_region, destination, stack, quantity
            )
            self.game.save()
        except (ValueError, OSError) as error:
            self.app.message(str(error))
            return
        self._refresh_region_controls()
        self.map_widget._redraw()
        self.status.text = f"Moved tank stack to {destination} | {self.session.status}"

    def _refresh_map(self):
        self.session.refresh()
        self.map_widget._upload_texture()
        self.map_widget._redraw()

    def _save_project(self, *_args):
        try:
            self.game.save()
        except OSError as error:
            self.app.message(f"Could not save project: {error}")
            return
        self.status.text = f"Saved | {self.session.status}"


class SMGManagerApp(App):
    title = "SMG Manager"

    def build(self):
        Window.fullscreen = "auto"
        self.screens = ScreenManager()
        self.screens.add_widget(HomeScreen(self, name="home"))
        self.screens.add_widget(NewProjectScreen(self, name="new_project"))
        self.screens.add_widget(ManageProjectsScreen(self, name="manage_projects"))
        return self.screens

    def show(self, screen_name: str):
        self.screens.current = screen_name

    def project_directories(self) -> list[Path]:
        if not PROJECTS_ROOT.is_dir():
            return []
        return sorted(
            folder
            for folder in PROJECTS_ROOT.iterdir()
            if folder.is_dir()
            and (any(folder.glob("*.pdn")) or any(folder.glob("*.json")))
        )

    def delete_project_directory(self, project_dir: Path):
        root = PROJECTS_ROOT.resolve()
        target = project_dir.resolve()
        if target.parent != root or not target.is_dir():
            self.message("Project folder is outside the projects directory.")
            return
        shutil.rmtree(target)

    def open_game(self, game: Game, create_map: bool = False):
        if "game" in self.screens.screen_names:
            self.screens.remove_widget(self.screens.get_screen("game"))
        if create_map:
            screen = MapEditorScreen(
                self, game, auto_create_regions=True, name="game"
            )
        else:
            screen = ProjectManagementScreen(self, game, name="game")
        self.screens.add_widget(screen)
        self.show("game")

    def open_map_editor(self, game: Game):
        if "game" in self.screens.screen_names:
            self.screens.remove_widget(self.screens.get_screen("game"))
        self.screens.add_widget(MapEditorScreen(self, game, name="game"))
        self.show("game")

    def message(self, message: str):
        popup = Popup(
            title="SMG Manager",
            content=Label(text=message),
            size_hint=(0.7, 0.3),
        )
        popup.open()


if __name__ == "__main__":
    SMGManagerApp().run()
