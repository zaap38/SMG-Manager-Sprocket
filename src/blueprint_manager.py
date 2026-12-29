
from dataclasses import dataclass
from pathlib import Path

class TankData:

    def __init__(self) -> None:
        self.cost = 0
        self.name = ""
        self.blueprint_src = ""
        self.valid = False
        self.movement_points = 0

    def load(self, filepath):
        self.blueprint_src = str(filepath)
        self.name, self.cost = self.analyze(filepath)
        self.valid = self.rulecheck(filepath)

    @classmethod
    def dummy(cls, name: str = "Dummy Tank", cost: float = 10.0):
        """Create a built-in test tank that does not need a file on disk."""
        blueprint = cls()
        blueprint.name = name
        blueprint.cost = cost
        blueprint.valid = True
        blueprint.movement_points = 2
        return blueprint

    def analyze(self, filepath) -> tuple[str, float]:
        """Return temporary tank data until .blueprint JSON parsing is added."""
        return Path(filepath).stem, 10.0

    def rulecheck(self, blueprint_src):
        return Path(blueprint_src).is_file() and Path(blueprint_src).suffix.casefold() == ".blueprint"


@dataclass
class TankStack:
    owner: str
    blueprint_name: str
    quantity: int
