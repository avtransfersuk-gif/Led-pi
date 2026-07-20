#!/home/howard/ledpi-venv/bin/python

import signal
import time

from rgbmatrix import RGBMatrix, RGBMatrixOptions

running = True


def stop(_signum, _frame):
    global running
    running = False


signal.signal(signal.SIGTERM, stop)
signal.signal(signal.SIGINT, stop)

options = RGBMatrixOptions()
options.rows = 32
options.cols = 64
options.chain_length = 2
options.parallel = 1
options.hardware_mapping = "adafruit-hat"
options.gpio_slowdown = 8
options.brightness = 1

matrix = RGBMatrix(options=options)
matrix.Clear()

try:
    while running:
        # Continue actively refreshing a completely black display.
        matrix.Clear()
        time.sleep(1)
finally:
    matrix.Clear()
