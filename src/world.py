from team import Team


class Region:

    def __init__(self) -> None:
        self.id: int = -1
        self.name: str = ""

        self.capital = ""
        self.factory = False
        self.mountain = False
        self.relic = False

        self.neighbors: list[str] = []
        self.owner: str = ""
        self.troops = []

    def is_capital(self) -> bool:
        return self.capital != ""

    def __id__(self) -> int:
        return self.id

    def belongs_to(self, team_obj) -> bool:
        if type(team_obj) == Team:
            team_obj = team_obj.name
        return self.owner == team_obj


class World:

    def __init__(self) -> None:
        self.regions: dict[str, Region] = {}  # name_str: Region
        self.borders: list[tuple[str, str]] = []  # [(name_str, name_str), ...]

    def add_region(self, name, capital="") -> None:
        if name not in self.regions:
            region = Region()
            region.id = len(self.regions)
            region.name = name
            region.capital = capital
            region.owner = capital
            print("Region", name, "added. Current world contains", 
                  len(self.regions), "regions.")
        else:
            print("ERROR: region name already exists!")

    def has_border(self, r1, r2=None):
        if r2 is None:
            r1, r2 = r1
        return (r1, r2) in self.borders or (r2, r1) in self.borders

    def add_border(self, r1: str, r2: str):
        if not self.has_border(r1, r2):
            self.borders.append((r1, r2))
            self.regions[r1].neighbors.append(r2)
            self.regions[r2].neighbors.append(r1)
    