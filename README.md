# SMG-Manager-Sprocket
Program to manage the SMG challenge.

## Run

Install the project dependencies and start the Kivy map editor from the project root:

```powershell
python -m pip install -r requirements.txt
python src/main.py
```

The Kivy app opens with **New project** and **Manage projects** menus. The new project screen accepts a name and a selected `.pdn` map, then creates `misc/projects/<name>/<name>.json` and copies the map into that folder. Implement `create_game_from_input()` in `src/main.py` to initialize and return a `Game` for the supplied inputs. The project list provides open and confirmed delete actions.

In the map editor, drag a region node to reposition it. The generated `test-europe-rendered.png` updates when a node moves to a different region fill.
