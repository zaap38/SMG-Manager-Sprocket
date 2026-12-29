from blueprint_manager import TankData


IRON = "IRON"
RP = "RESEARCH_PT"


class Team:

    def __init__(self) -> None:
        self.name = ""
        self.color: tuple[int, int , int] = (0, 0, 0)

        self.blueprints: dict[str, TankData] = {}  # available blueprints
        self.resources: dict[str, float] = {}  # resources

    def init(self, name: str, color: tuple[int, int, int]):
        self.name = name
        self.color = color
        self.resources[IRON] = 100.0
        self.blueprints["Dummy Tank"] = TankData.dummy()
        self.blueprints["Dummy Tank II"] = TankData.dummy("Dummy Tank II", 5.0)
