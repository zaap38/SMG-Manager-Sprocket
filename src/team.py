from blueprint_manager import TankData


IRON = "IRON"
RP = "RESEARCH_PT"


class Team:

    def __init__(self) -> None:
        self.name = ""

        self.blueprints: dict[str, TankData] = {}  # available blueprints
        self.resources: dict[str, float] = {}  # resources