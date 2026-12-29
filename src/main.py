from game import Game
import random as rd


if __name__ == "__main__":

    rd.seed(42)

    smg = Game("./misc/projects/smg-test/smg-test.json")

    for i in range(3):
        smg.add_team("t" + str(i + 1),
            (rd.randint(0, 255), rd.randint(0, 255), rd.randint(0, 255)))

    smg.world.add_region("paris", (3, 7), "t1")
    smg.world.add_region("berlin", (6, 7), "t2")
    smg.world.add_region("warsaw", (8, 6))
    smg.world.add_region("madrid", (2, 3))
    smg.world.add_region("rome", (4, 2), "t3")
    smg.world.add_region("kiev", (7, 4))

    smg.world.add_border("paris", "berlin")
    smg.world.add_border("paris", "madrid")
    smg.world.add_border("paris", "rome")
    smg.world.add_border("berlin", "rome")
    smg.world.add_border("berlin", "warsaw")
    smg.world.add_border("berlin", "kiev")
    smg.world.add_border("kiev", "warsaw")
    smg.world.add_border("madrid", "rome")
    smg.world.add_border("kiev", "rome")

    smg.world.render()

    