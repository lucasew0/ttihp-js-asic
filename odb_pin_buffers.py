"""
Puts the cells of every output next to its pin (braavos_halfedge.v): three flops, the XORs and the two multiplexers.

After the falling edge these outputs have half a clock to reach the outside, and global placement does not
know that: it would leave the flops near the engines. In front of the flops there is a whole clock, or half
a clock for logic that stands still or has just been clocked. Runs right after global placement; the repair
and the detailed placement that follow make the cells legal again.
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
    """The pin at the end of a net, behind any buffers"""
    for b in net.getBTerms():
        return b
    for i in net.getITerms():
        if i.isInputSignal() and "_buf_" in i.getInst().getMaster().getName():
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
        cells = [xor] + flops + [reader.block.findInst(xor.getName()[:-1] + m) for m in "ml"]
        assert all(cells), "a multiplexer is missing: were the cells of braavos_halfedge renamed?"
        # the small gates between the flops, and the third flop: whatever feeds a cell of the group and has a flop's level at an input
        for cell in cells[1:4]:
            for net in inputs(cell).values():
                gate = net.getFirstOutput() and driver(net)
                if gate and "_xor2_" in name(gate) or gate and "_xnor2_" in name(gate):
                    before = [driver(n) for n in inputs(gate).values() if n.getFirstOutput()]
                    if any(b in flops for b in before):
                        cells += [gate] + [b for b in before if "_df" in name(b) and b not in flops and cell is flops[1]]
        for cell in {c.getName(): c for c in cells}.values():
            x, y = cell.getLocation()
            to = (min(max(at.xMin(), core.xMin()), core.xMax() - cell.getMaster().getWidth()),
                  min(max(at.yMin(), core.yMin()), core.yMax() - cell.getMaster().getHeight()))
            far, moved = far + abs(to[0] - x) + abs(to[1] - y), moved + 1
            cell.setLocation(*to)
    print(f"{moved} cells pulled to their pins, by {far / moved / reader.block.getDbUnitsPerMicron():.0f} um on average")


if __name__ == "__main__":
    pull()
