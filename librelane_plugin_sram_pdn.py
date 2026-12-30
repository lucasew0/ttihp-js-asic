"""
LibreLane plugin: extend the tile's Metal4 power stripes over the IHP SRAM
macro (see odb_stripes.py for what the step does and why), and check them in
the IR drop report against the SRAM's real metal (IRDropReportRealMetal).

Based on Ken Pettit's librelane_plugin_prism_pdn.py from
https://github.com/kdp1965/ihp-um-janestreet-prism.

LibreLane loads this file automatically, as it imports any librelane_plugin_*
module from the directory it runs in (the repository root). The "meta" block
in src/config.json runs the first step right after OpenROAD.GeneratePDN and
the second one in place of OpenROAD.IRDropReport. The others have nothing to do with
the SRAM: PullPinBuffers runs right after OpenROAD.GlobalPlacement,
LiftAntennaWires right after OpenROAD.RepairAntennasPostDRT, and the two
HoldTwice steps in place of LibreLane's timing repairs.
"""
import os
import site
import subprocess
import sys
from decimal import Decimal

from librelane.config import Variable
from librelane.state import DesignFormat, State
from librelane.steps import Step, StepException
from librelane.steps.klayout import KLayoutStep
from librelane.steps.odb import OdbpyStep
from librelane.steps.openroad import DetailedRouting, IRDropReport, ResizerTimingPostCTS, ResizerTimingPostGRT

HERE = os.path.dirname(os.path.abspath(__file__))


@Step.factory.register()
class ExtendPowerStripes(OdbpyStep):
    id = "Project.ExtendPowerStripes"
    name = "Extend Power Stripes Over the IHP SRAM"

    config_vars = [
        Variable("EXTEND_STRIPES_LAYER", str, "The tile's vertical single-layer PDN layer, which is also the layer of the IHP SRAM's power columns.", default="Metal4"),
        Variable("EXTEND_STRIPES_CLEARANCE", Decimal, "Spacing kept between a drawn stripe and the tile's signal pins on the stripe layer.", units="µm", default=Decimal("0.24")),
        Variable("EXTEND_STRIPES_PIN_FACE_MARGIN", Decimal, "No rail via stack within this distance of a macro edge that carries pins (the stack would block the pins' escape); 0 leaves pdngen's stacks alone.", units="µm", default=Decimal("3")),
        Variable("EXTEND_STRIPES_SRAM_ARRAY_EVERY_OTHER", bool, "In each bit-cell array of an IHP SRAM, add a VPWR/VGND stripe pair on every other available pair position (the grid's pairs stay; the macro's standard-cell band is left as the grid gives it).", default=False),
    ]

    def get_script_path(self):
        return os.path.join(HERE, "odb_stripes.py")

    def get_command(self):
        cmd = super().get_command() + [
            "--layer", self.config["EXTEND_STRIPES_LAYER"],
            "--clearance", str(self.config["EXTEND_STRIPES_CLEARANCE"]),
            "--pin-face-margin", str(self.config["EXTEND_STRIPES_PIN_FACE_MARGIN"]),
        ]
        if self.config["EXTEND_STRIPES_SRAM_ARRAY_EVERY_OTHER"]:
            cmd += ["--sram-array-every-other"]
        return cmd


@Step.factory.register()
class PullPinBuffers(OdbpyStep):
    id = "Project.PullPinBuffers"
    name = "Put the Half-Clock Flops Next to Their Pins"

    def get_script_path(self):
        return os.path.join(HERE, "odb_pin_buffers.py")


class HoldTwice:
    """LibreLane's timing repair with a hold repair that keeps out of the slowest paths (hold_twice.tcl)."""

    def get_script_path(self):
        return os.path.join(HERE, "hold_twice.tcl")


@Step.factory.register()
class ResizerTimingPostCTSHoldTwice(HoldTwice, ResizerTimingPostCTS):
    id = "Project.ResizerTimingPostCTS"
    config_vars = ResizerTimingPostCTS.config_vars + [
        Variable("PL_HOLD_REST_MARGIN", Decimal, "The hold margin of the second pass, which may go anywhere.", units="ns", default=Decimal("0.1")),
    ]


@Step.factory.register()
class ResizerTimingPostGRTHoldTwice(HoldTwice, ResizerTimingPostGRT):
    id = "Project.ResizerTimingPostGRT"
    config_vars = ResizerTimingPostGRT.config_vars + [
        Variable("GRT_HOLD_REST_MARGIN", Decimal, "The hold margin of the second pass, which may go anywhere.", units="ns", default=Decimal("0.2")),
    ]


@Step.factory.register()
class LiftAntennaWires(DetailedRouting):
    """
    Cures what the diodes of OpenROAD.RepairAntennasPostDRT can't: a long Metal2
    wire on a gate whose diode sits beside it. The router reaches the diode on
    Metal3, too late for Metal2, however many diodes are added. The wire's long
    part moves to Metal4 (antenna_lift.tcl) and the net is routed again. Does
    nothing if the antenna check passes.
    """

    id = "Project.LiftAntennaWires"
    name = "Move Wires That Fail the Antenna Check to a Higher Layer"

    config_vars = DetailedRouting.config_vars + [
        Variable("ANTENNA_LIFT_ROUNDS", int, "Rounds of moving wires and routing again, at most.", default=4),
        Variable("DRT_ANTENNA_REPAIR_MARGIN", int, "The margin to over fix antenna violations.", units="%", default=10),
    ]

    def get_script_path(self):
        return os.path.join(HERE, "antenna_lift.tcl")


@Step.factory.register()
class IRDropReportRealMetal(IRDropReport):
    """
    OpenROAD.IRDropReport, checking the power stripes against the macro metal in
    the GDS instead of the LEF obstructions.

    The SRAM's LEF blocks Metal4 between its VDD! and VDDARRAY! pins, which the
    stripes have to cross. The GDS has no metal there, but OpenROAD reports
    those crossings as shorts (PSM-0043) and stops with PSM-0069. The LEF, GDS
    and layout that every other step uses are left alone.
    """

    id = "Project.IRDropReport"
    name = "IR Drop Report (Real Macro Metal)"

    config_vars = IRDropReport.config_vars + [
        Variable("IRDROP_CHECK_LAYER", str, "The layer of the power stripes.", default="Metal4"),
        Variable("IRDROP_CHECK_GDS_LAYER", str, "GDS layer/datatype of IRDROP_CHECK_LAYER.", default="50/0"),
    ]

    def write_check_lef(self, cell, lef_in, gds, lef_out):
        # Same interpreter choice as LibreLane's own KLayout scripts.
        launch = KLayoutStep.get_python_launch_info()
        result = subprocess.run(
            [*launch.args, os.path.join(HERE, "irdrop_lef.py")],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf8",
            env={
                **os.environ,
                "NIX_PYTHONPATH": ":".join(site.getsitepackages() + sys.path),
                "IRDROP_CELL": cell,
                "IRDROP_LEF_IN": str(lef_in),
                "IRDROP_GDS": str(gds),
                "IRDROP_LAYER": self.config["IRDROP_CHECK_LAYER"],
                "IRDROP_GDS_LAYER": self.config["IRDROP_CHECK_GDS_LAYER"],
                "IRDROP_LEF_OUT": lef_out,
            },
        )
        print(result.stdout)
        if result.returncode != 0 or not os.path.exists(lef_out):
            raise StepException(f"Could not write the check LEF of {cell}")

    def run(self, state_in, **kwargs):
        lefs = self.toolbox.filter_views(self.config, self.config["TECH_LEFS"])
        lefs += self.config["CELL_LEFS"]
        for cell, macro in (self.config["MACROS"] or {}).items():
            lef = os.path.join(self.step_dir, f"{cell}.check.lef")
            self.write_check_lef(cell, macro.lef[0], macro.gds[0], lef)
            lefs.append(lef)

        odb = os.path.join(self.step_dir, "check.odb")
        self.run_subprocess(
            [self.get_openroad_path(), "-exit", "-no_splash", os.path.join(HERE, "irdrop_db.tcl")],
            log_to=os.path.join(self.step_dir, "check_db.log"),
            env={
                **os.environ,
                "CHECK_LEFS": " ".join(str(lef) for lef in lefs),
                "CHECK_DEF": str(state_in[DesignFormat.DEF]),
                "CHECK_ODB": odb,
            },
        )
        check_state = State(state_in, overrides={DesignFormat.ODB: odb}, metrics=state_in.metrics)
        return super().run(check_state, **kwargs)
