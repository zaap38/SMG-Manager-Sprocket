"""Kivy entry point and interactive region map editor."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from kivy.app import App
from kivy.core.text import Label as CoreLabel
from kivy.core.window import Window
from kivy.graphics import Color, Ellipse, Line, Rectangle
from kivy.graphics.texture import Texture
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.checkbox import CheckBox
from kivy.uix.filechooser import FileChooserListView
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.screenmanager import Screen, ScreenManager
from kivy.uix.scrollview import ScrollView
from kivy.uix.spinner import Spinner
from kivy.uix.textinput import TextInput
from kivy.uix.widget import Widget

from game import Game
from rendering import DEFAULT_REGION_COLOR


PROJECTS_ROOT = Path(__file__).resolve().parents[1] / "projects"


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

    def __init__(self, session, status_label: Label, on_select=None, **kwargs):
        super().__init__(**kwargs)
        self.session = session
        self.status_label = status_label
        self.on_select = on_select
        self.dragged_region: str | None = None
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

                label = CoreLabel(
                    text=name,
                    font_size=14,
                    bold=True,
                    color=(1, 1, 1, 1),
                )
                label.refresh()
                Color(1, 1, 1, 1)
                Rectangle(
                    texture=label.texture,
                    pos=(center_x + 13, center_y - label.texture.height / 2),
                    size=label.texture.size,
                )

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
        self.dragged_region = nearest
        if self.on_select is not None:
            self.on_select(nearest)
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

        mountain_row = BoxLayout(size_hint_y=None, height=38, spacing=8)
        mountain_row.add_widget(Label(text="Mountain region"))
        self.mountain_checkbox = CheckBox(size_hint_x=None, width=48)
        self.mountain_checkbox.bind(active=self._mountain_changed)
        mountain_row.add_widget(self.mountain_checkbox)
        side_panel.add_widget(mountain_row)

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
        back = Button(text="Project menu", size_hint_y=None, height=42)
        back.bind(on_release=lambda *_: self.app.show("home"))
        side_panel.add_widget(back)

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
        self._syncing_capital = True
        self.capital_team.text = region.capital or "No capital"
        self._syncing_capital = False
        self.capital_team.disabled = False
        self.status.text = f"Selected: {name} | {self.session.status}"

    def _mountain_changed(self, _checkbox, active: bool):
        if self.selected_region is not None:
            self.game.world.regions[self.selected_region].mountain = active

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
            self.app.message("Enter an integer from 0 to 255 for each RGB value.")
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


class SMGManagerApp(App):
    title = "SMG Manager"

    def build(self):
        Window.size = (1100, 900)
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
        self.screens.add_widget(
            MapEditorScreen(self, game, auto_create_regions=create_map, name="game")
        )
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
