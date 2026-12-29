from __future__ import annotations
from typing import TYPE_CHECKING
from blueprint_manager import TankStack
from team import Team
from rendering import MapRenderSession

if TYPE_CHECKING:
    from game import Game

DIMW = (10, 10)

class Region:

    def __init__(self) -> None:
        self.id: int = -1
        self.name: str = ""
        self.pos: tuple[float, float] = (-1, -1)

        self.capital = ""
        self.factory = False
        self.mountain = False
        self.relic = False

        self.neighbors: list[str] = []
        self.owner: str = ""
        self.troops: list[TankStack] = []

    def is_capital(self) -> bool:
        return self.capital != ""

    def __id__(self) -> int:
        return self.id

    def belongs_to(self, team_obj) -> bool:
        if type(team_obj) == Team:
            team_obj = team_obj.name
        return self.owner == team_obj


class World:

    def __init__(self, parent: Game) -> None:
        self.regions: dict[str, Region] = {}  # name_str: Region
        self.borders: list[tuple[str, str]] = []  # [(name_str, name_str), ...]

        self.parent: Game = parent  # ptr to parent game object

    def add_region(self, name: str, pos: tuple[float, float]=(-1, -1), capital: str="") -> None:
        if name not in self.regions:
            region = Region()
            region.id = len(self.regions)
            region.name = name
            region.pos = pos
            region.capital = capital
            region.owner = capital
            self.regions[name] = region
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

    def remove_border(self, r1: str, r2: str) -> None:
        border = next(
            (edge for edge in self.borders if set(edge) == {r1, r2}), None
        )
        if border is None:
            return
        self.borders.remove(border)
        if r2 in self.regions[r1].neighbors:
            self.regions[r1].neighbors.remove(r2)
        if r1 in self.regions[r2].neighbors:
            self.regions[r2].neighbors.remove(r1)

    def rename_region(self, old_name: str, new_name: str) -> None:
        new_name = new_name.strip()
        if old_name not in self.regions:
            raise ValueError(f"Unknown region: {old_name}")
        if not new_name:
            raise ValueError("Region name cannot be empty.")
        if new_name != old_name and new_name in self.regions:
            raise ValueError(f"Region '{new_name}' already exists.")
        if new_name == old_name:
            return

        region = self.regions.pop(old_name)
        region.name = new_name
        region.neighbors = [
            new_name if neighbor == old_name else neighbor
            for neighbor in region.neighbors
        ]
        self.regions[new_name] = region
        for other in self.regions.values():
            other.neighbors = [
                new_name if neighbor == old_name else neighbor
                for neighbor in other.neighbors
            ]
        self.borders = [
            (new_name if first == old_name else first,
             new_name if second == old_name else second)
            for first, second in self.borders
        ]

    def set_capital(self, region_name: str, team_name: str | None) -> None:
        if region_name not in self.regions:
            raise ValueError(f"Unknown region: {region_name}")
        if team_name is not None and team_name not in self.parent.teams:
            raise ValueError(f"Unknown team: {team_name}")
        region = self.regions[region_name]
        if team_name is not None:
            for other in self.regions.values():
                if other.name != region_name and other.capital == team_name:
                    other.capital = ""
        elif region.capital and region.owner == region.capital:
            region.owner = ""
        region.capital = team_name or ""
        if team_name is not None:
            region.owner = team_name

    def set_owner(self, region_name: str, team_name: str | None) -> None:
        if region_name not in self.regions:
            raise ValueError(f"Unknown region: {region_name}")
        if team_name is not None and team_name not in self.parent.teams:
            raise ValueError(f"Unknown team: {team_name}")
        self.regions[region_name].owner = team_name or ""

    def move_tank_stack(self, source: str, destination: str, stack: TankStack,
                        quantity: int | None = None) -> None:
        if source not in self.regions or destination not in self.regions:
            raise ValueError("Source and destination must be valid regions.")
        if source == destination:
            raise ValueError("Choose a different destination region.")
        if stack not in self.regions[source].troops:
            raise ValueError("That tank stack is no longer in the source region.")
        quantity = stack.quantity if quantity is None else quantity
        if quantity <= 0 or quantity > stack.quantity:
            raise ValueError(f"Move quantity must be between 1 and {stack.quantity}.")
        if quantity == stack.quantity:
            self.regions[source].troops.remove(stack)
            moving_stack = stack
        else:
            stack.quantity -= quantity
            moving_stack = TankStack(stack.owner, stack.blueprint_name, quantity)
        existing = next(
            (item for item in self.regions[destination].troops
             if item.owner == moving_stack.owner
             and item.blueprint_name == moving_stack.blueprint_name),
            None,
        )
        if existing is None:
            self.regions[destination].troops.append(moving_stack)
        else:
            existing.quantity += moving_stack.quantity

    def set_tank_count(self, region_name: str, stack: TankStack,
                       quantity: int) -> None:
        if region_name not in self.regions:
            raise ValueError(f"Unknown region: {region_name}")
        if quantity < 0:
            raise ValueError("Tank count cannot be negative.")
        troops = self.regions[region_name].troops
        if stack not in troops:
            raise ValueError("That tank stack is no longer in the region.")
        if quantity == 0:
            troops.remove(stack)
        else:
            stack.quantity = quantity

    def render(self, auto_create_regions: bool = False):
        return MapRenderSession(self, DIMW, auto_create_regions=auto_create_regions)
    
