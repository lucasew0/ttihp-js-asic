"""
Puts the three flops and the two XORs of every output next to its pin (braavos_halfedge.v).

After the falling edge these outputs have half a clock to reach the outside, and global placement does not
know that: it would leave the flops near the engines. In front of the flops there is a whole clock, or half
a clock for logic that stands still or has just been clocked. Runs right after global placement; the repair
and the detailed placement that follow make the cells legal again. The cell's two multiplexers stay where they are:
with them at the pins too, more long wires end there and global routing no longer fits everything in.
"""
import click
from reader import click_odb


def driver(net):
    return net.getFirstOutput().getInst()


def name(cell):
    return cell.getMaster().getName()


def inputs(cell):
    return {t.getMTerm().getName(): t.getNet() for t in cell.getITerms() if t.isInputSignal() and t.getNet()}


def port(net):
    """The pin at the end of a net, behind any gates: the multiplexer of the flash's pins, and buffers"""
    for b in net.getBTerms():
        return b
    for i in net.getITerms():
        if i.isInputSignal() and "_df" not in i.getInst().getMaster().getName():
            for o in i.getInst().getITerms():
                if o.isOutputSignal() and o.getNet() and port(o.getNet()):
                    return port(o.getNet())
    return None


@click.command()
@click_odb
def pull(reader):
    core, far, moved = reader.block.getCoreArea(), 0, 0
    xors = [i for i in reader.block.getInsts() if i.getName().endswith("u_x") and "xor2" in i.getMaster().getName()]
    assert len(xors) == 22, f"{len(xors)} pin cells found: were the cells of braavos_halfedge renamed?"
    for xor in xors:
        nets = {t.getMTerm().getName(): t.getNet() for t in xor.getITerms()}
        at = port(nets["X"]).getBBox()
        flops = [driver(nets[n]) for n in "AB"]
        assert all("_df" in name(f) for f in flops), [name(f) for f in flops]
        # the gate in front of the falling edge's flop, and the third flop, whose level it takes; without them near, the
        # rising edge's flop drives a long wire
        gate = driver(inputs(flops[1])["D"])
        third = [f for f in map(driver, inputs(gate).values()) if "_df" in name(f) and f not in flops]
        assert len(third) == 1 and len(inputs(gate)) == 2, f"unexpected cells in front of {flops[1].getName()}"
        for cell in [xor] + flops + [gate] + third:
            x, y = cell.getLocation()
            to = (min(max(at.xMin(), core.xMin()), core.xMax() - cell.getMaster().getWidth()),
                  min(max(at.yMin(), core.yMin()), core.yMax() - cell.getMaster().getHeight()))
            far, moved = far + abs(to[0] - x) + abs(to[1] - y), moved + 1
            cell.setLocation(*to)
    print(f"{moved} cells pulled to their pins, by {far / moved / reader.block.getDbUnitsPerMicron():.0f} um on average")


if __name__ == "__main__":
    pull()
