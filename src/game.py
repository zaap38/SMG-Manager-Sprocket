import os
from team import Team
from world import World


class Game:

    def __init__(self, project_path: str) -> None:

        if ".json" not in project_path:
            project_path += ".json"

        project_path = project_path.replace("\\", '/')
        self.root: str = "/".join(project_path.split('/')[:-1]) + "/"
        self.name: str = self.root.split('/')[-1].split('.')[0]

        self.teams: dict[str, Team] = {}
        self.world: World = World(self)

        self.turn_order: dict[int, str] = {}  # turn, team_name
        self.current_turn: int = 0
        self.current_round = 1

        if os.path.isfile(project_path):
            self.load(project_path)

    def add_team(self, name: str, color: tuple[int, int, int]) -> None:

        if name in self.teams:
            print("ERROR: team", name, "already exists!")
        else:
            new_team = Team()
            new_team.init(name, color)
            self.teams[name] = new_team
            print("Team", name, "added. Current team count is", str(len(self.teams)) + '.')

    def execute_command(self, command: str) -> None:
        pass

    def execute_order(self, order_raw: str) -> None:
        pass

    def save(self) -> None:
        pass

    def load(self, filepath) -> None:
        pass