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
from kivy.uix.filechooser import FileChooserListView
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.screenmanager import Screen, ScreenManager
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput
from kivy.uix.widget import Widget

from game import Game
from rendering import _flashy_color


PROJECTS_ROOT = Path(__file__).resolve().parents[1] / "misc" / "projects"


def create_game_from_input(name: str, pdn_map_path: Path) -> Game:
    """Project creation hook. Implement this to initialize and return a Game."""
    raise NotImplementedError(
        "Implement create_game_from_input(name, pdn_map_path) to initialize a project."
    )


def create_project_files(name: str, selected_map: Path) -> tuple[Path, Path]:
    """Create misc/projects/<name>/<name>.json and copy the selected PDN map."""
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
    except Exception:
        shutil.rmtree(project_dir)
        raise
    return project_file, map_copy


class MapEditorWidget(Widget):
    """Kivy canvas showing the PNG and draggable region graph nodes."""

    def __init__(self, session, status_label: Label, **kwargs):
        super().__init__(**kwargs)
        self.session = session
        self.status_label = status_label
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
            team.name: _flashy_color(team.color)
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
                color = owners.get(region.owner, _flashy_color((150, 150, 150)))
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
        self.app.open_game(game)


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


class GameScreen(Screen):
    def __init__(self, app, game: Game, **kwargs):
        super().__init__(**kwargs)
        self.app = app
        session = game.world.render()
        layout = BoxLayout(orientation="vertical", padding=8, spacing=6)
        status = Label(
            text=f"{session.status} | Drag nodes to align them with regions",
            size_hint_y=None,
            height=32,
        )
        layout.add_widget(status)
        layout.add_widget(MapEditorWidget(session, status))
        back = Button(text="Project menu", size_hint_y=None, height=42)
        back.bind(on_release=lambda *_: self.app.show("home"))
        layout.add_widget(back)
        self.add_widget(layout)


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

    def open_game(self, game: Game):
        if "game" in self.screens.screen_names:
            self.screens.remove_widget(self.screens.get_screen("game"))
        self.screens.add_widget(GameScreen(self, game, name="game"))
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
