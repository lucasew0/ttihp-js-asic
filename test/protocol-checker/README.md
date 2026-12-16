# SPI protocol checker

This directory contains the standalone SPI checker and its reference model, generated traces, mutation helpers, tests, and optional RTL trace harness.

The supplied code implements SPI only; it does not contain UART or I2C checkers. The RTL harness requires Icarus Verilog and an external `SPI_Master.v` source file.

Run the Python test suite from this directory with:

```powershell
python -m pytest tests/test_spi_checker.py -q
```

The optional RTL harness can be run from this directory with:

```powershell
python rtl_check/run_check.py --rtl path/to/SPI_Master.v
```
