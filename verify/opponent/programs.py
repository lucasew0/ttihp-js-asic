"""The receive programs of test/, as they are, each with the line it listens to."""

import ast
import os

from game import Game, Manchester, Nrzi, R, Uart
from braavos.bitasm import assemble

TEST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../test")


def text(file, name):
    """A program's text out of a test file, without importing the test."""
    for n in ast.parse(open(os.path.join(TEST, file)).read()).body:
        if isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) == name:
            return ast.literal_eval(n.value)
    raise KeyError(name)


def job(file, name, line, div, bits, cell_ns, grid, sscfg=0, **code):
    """`cell_ns`: how long the shortest level on the line lasts. `grid`: steps per clock in which edges move."""
    prog = assemble(text(file, name))
    config = {R.E_START: prog.start, R.E_WRAP: prog.wrap_target << 8 | prog.wrap, R.E_DIV_INT: div,
              R.E_SHIFT: R.shift_cfg(rx_bits=bits, autopush=True, autopull=False), R.E_CODE: R.code_cfg(**code), R.E_SSCFG: sscfg}
    return line, prog.words, config, round(cell_ns * 60e-3 * grid), grid


JOBS = {
    "uart": job("test.py", "UART_RX", Uart, 30, 8, 1000, 1),
    "ethernet": job("test_eth10.py", "ETH_RX", Manchester, 3, 16, 50, 8, R.SS_DPLL_HALF, rx="manchester", dpll=True),
    "usb": job("test_usb_ls.py", "USB_RX", Nrzi, 40, 8, 2000 / 3, 1, R.SS_DPLL_HALF, rx="nrzi", stuff_n=6, ones_only=True,
               rx_destuff=True, dpll=True),
}
