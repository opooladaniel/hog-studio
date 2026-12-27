import multiprocessing

from hogstudio.cli import run

if __name__ == "__main__":
    multiprocessing.freeze_support()
    run()
