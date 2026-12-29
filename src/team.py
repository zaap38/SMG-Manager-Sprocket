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