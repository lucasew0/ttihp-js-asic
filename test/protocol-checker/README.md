# Pair 3 protocol checkers

This directory contains the standalone SPI and I2C wire-level checkers, their reference models, generated traces, tests, and supporting simulation harnesses.

The checker implementations decode transactions and report protocol-rule violations. A scoreboard is still needed to compare decoded values against an expected transaction. The supplied package here contains SPI and I2C; it does not include a UART checker.

Run the Python tests from this directory with:

```powershell
python -m pytest tests/test_spi_checker.py tests/test_i2c_checker.py -q
```

The SPI RTL harness needs Icarus Verilog and an external `SPI_Master.v` source file. The I2C CHRONOS ACK/NACK example is a Python simulation and can be run with:

```powershell
python rtl_check/run_chronos_ack_nack_check.py
```
