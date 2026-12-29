# SMG-Manager-Sprocket
Program to manage Sprocket Megagame (SMG) challenges.

## Run

Install the project dependencies and start the Kivy map editor from the project root:

```powershell
python -m pip install -r requirements.txt
python src/main.py
```

The Kivy app opens with **New project** and **Manage projects** menus. The new project screen accepts a name and a selected `.pdn` map, then creates `misc/projects/<name>/<name>.json` and copies the map into that folder. New projects open the map creation screen with a node generated for each detected map fill. Select and rename nodes, add or remove graph edges, then save the project. The project list provides open and confirmed delete actions.

In the map editor, drag a region node to reposition it. The generated `test-europe-rendered.png` updates when a node moves to a different region fill.

`Game.save()` writes a snapshot to `history/turn_<round>-<player turn>.pkl` and records its relative path in the project's `pickle_url` JSON field. `Game.advance_turn()` advances the turn and saves a snapshot automatically. Loading a project JSON restores the referenced Game pickle.
