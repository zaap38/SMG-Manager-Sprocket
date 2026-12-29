

class TankData:

    def __init__(self) -> None:
        self.cost = 0
        self.name = ""
        self.blueprint_src = ""
        self.valid = False

    def load(self, filepath):
        self.blueprint_src = filepath
        self.name = filepath.replace('\\', '/').split('/')[-1]
        self.valid = self.rulecheck(filepath)

    def rulecheck(self, blueprint_src):
        return True