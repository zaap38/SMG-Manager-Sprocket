import json
import os
import pickle
from pathlib import Path
from blueprint_manager import TankData, TankStack
from team import IRON, Team
from world import World


class Game:

    def __init__(self, project_path: str) -> None:
        project_file = Path(project_path)
        if project_file.suffix.casefold() != ".json":
            project_file = project_file.with_suffix(".json")

        self.root: str = project_file.parent.as_posix().rstrip("/") + "/"
        self.name: str = project_file.parent.name

        self.teams: dict[str, Team] = {}
        self.world: World = World(self)

        self.turn_order: dict[int, str] = {}  # turn, team_name
        self.current_turn: int = 0
        self.current_round = 1

        if project_file.is_file():
            self.load(project_file)

    def add_team(self, name: str, color: tuple[int, int, int]) -> None:

        if name in self.teams:
            print("ERROR: team", name, "already exists!")
        else:
            new_team = Team()
            new_team.init(name, color)
            self.teams[name] = new_team
            print("Team", name, "added. Current team count is", str(len(self.teams)) + '.')

    def add_blueprint_to_team(self, team_name: str, filepath: str) -> TankData:
        if team_name not in self.teams:
            raise ValueError(f"Unknown team: {team_name}")
        blueprint = TankData()
        blueprint.load(filepath)
        if not blueprint.valid:
            raise ValueError(f"Invalid blueprint: {filepath}")
        if blueprint.cost < 0:
            raise ValueError("Blueprint cost cannot be negative.")
        self.teams[team_name].blueprints[blueprint.name] = blueprint
        return blueprint

    def produce_tanks(self, team_name: str, blueprint_name: str,
                      region_name: str, quantity: int) -> TankStack:
        if team_name not in self.teams:
            raise ValueError(f"Unknown team: {team_name}")
        if region_name not in self.world.regions:
            raise ValueError(f"Unknown region: {region_name}")
        region = self.world.regions[region_name]
        if not (region.is_capital() or region.factory):
            raise ValueError("Tanks can only be produced at capitals or factories.")
        if quantity <= 0:
            raise ValueError("Tank quantity must be greater than zero.")
        team = self.teams[team_name]
        if blueprint_name not in team.blueprints:
            raise ValueError(f"Team '{team_name}' does not have blueprint '{blueprint_name}'.")
        blueprint = team.blueprints[blueprint_name]
        total_cost = blueprint.cost * quantity
        available_iron = team.resources.get(IRON, 0)
        if available_iron < total_cost:
            raise ValueError(
                f"Not enough iron for {quantity}x {blueprint.name}: "
                f"need {total_cost:g}, have {available_iron:g}."
            )
        team.resources[IRON] = available_iron - total_cost

        stack = next(
            (item for item in region.troops
             if item.owner == team_name and item.blueprint_name == blueprint_name),
            None,
        )
        if stack is None:
            stack = TankStack(team_name, blueprint_name, quantity)
            region.troops.append(stack)
        else:
            stack.quantity += quantity
        return stack

    def execute_command(self, command: str) -> None:
        """Handle a singular command."""
        pass

    def execute_order(self, order_raw: str) -> None:
        """Handle full order text from a player."""
        pass

    def advance_turn(self) -> None:
        """Advance to the next player turn and save a history snapshot."""
        turn_numbers = sorted(self.turn_order)
        if not turn_numbers:
            self.current_turn += 1
        elif self.current_turn in turn_numbers:
            current_index = turn_numbers.index(self.current_turn)
            if current_index == len(turn_numbers) - 1:
                self.current_round += 1
                self.current_turn = turn_numbers[0]
            else:
                self.current_turn = turn_numbers[current_index + 1]
        else:
            self.current_turn = turn_numbers[0]
        self.save()

    def save(self) -> None:
        project_root = Path(self.root)
        project_root.mkdir(parents=True, exist_ok=True)
        history_dir = project_root / "history"
        history_dir.mkdir(parents=True, exist_ok=True)

        turn_file = f"turn_{self.current_round}-{self.current_turn}.pkl"
        pickle_path = history_dir / turn_file
        temporary_pickle = pickle_path.with_suffix(pickle_path.suffix + ".tmp")
        with temporary_pickle.open("wb") as game_file:
            pickle.dump(self, game_file, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(temporary_pickle, pickle_path)

        project_file = project_root / f"{self.name}.json"
        project_data = {}
        if project_file.is_file():
            with project_file.open("r", encoding="utf-8") as json_file:
                project_data = json.load(json_file)
        project_data["name"] = self.name
        project_data["pickle_url"] = (Path("history") / turn_file).as_posix()
        project_data["economy_version"] = 1

        temporary_json = project_file.with_suffix(project_file.suffix + ".tmp")
        temporary_json.write_text(
            json.dumps(project_data, indent=2) + "\n", encoding="utf-8"
        )
        os.replace(temporary_json, project_file)

    def load(self, filepath: str | Path) -> None:
        project_file = Path(filepath)
        with project_file.open("r", encoding="utf-8") as json_file:
            project_data = json.load(json_file)
        legacy_economy = project_data.get("economy_version", 0) < 1

        pickle_url = project_data.get("pickle_url")
        if not pickle_url:
            # A newly created project has metadata but no saved game state yet.
            return

        pickle_path = Path(pickle_url)
        if not pickle_path.is_absolute():
            pickle_path = project_file.parent / pickle_path
        with pickle_path.open("rb") as game_file:
            saved_game = pickle.load(game_file)
        if not isinstance(saved_game, Game):
            raise TypeError(f"Pickle does not contain a Game object: {pickle_path}")

        self.__dict__.update(saved_game.__dict__)
        self.root = project_file.parent.as_posix().rstrip("/") + "/"
        self.name = project_data.get("name", project_file.stem)
        self.world.parent = self
        for team in self.teams.values():
            if "Dummy Tank" not in team.blueprints:
                team.blueprints["Dummy Tank"] = TankData.dummy()
            if "Dummy Tank II" not in team.blueprints:
                team.blueprints["Dummy Tank II"] = TankData.dummy(
                    "Dummy Tank II", 5.0
                )
            if legacy_economy and team.resources.get(IRON, 0) <= 0:
                team.resources[IRON] = 100.0
