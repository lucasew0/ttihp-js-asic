"""
Puts the buffer behind each half-clock XOR next to that XOR (braavos_halfedge.v: u_x drives u_b).

Global placement does not know that this path has half a clock only. It often leaves the weak XOR at the
flops and the buffer at the pins, and the wire between them then costs up to 0.9 ns of about 5. With the
buffer beside the XOR the strong cell drives the wire. Runs right after global placement; the repair and
the detailed placement that follow make the cells legal again.
"""
import click
from reader import click_odb


@click.command()
@click_odb
def pull(reader):
    insts = {i.getName().replace("\\", ""): i for i in reader.block.getInsts()}
    pairs = [(i, insts[n[:-1] + "x"]) for n, i in insts.items() if ".u_half" in n and n.endswith(".u_b")]
    assert pairs, "no half-clock buffers found: were the cells of braavos_halfedge renamed?"
    far = 0
    for buf, xor in pairs:
        x, y = xor.getLocation()
        bx, by = buf.getLocation()
        far += abs(bx - x) + abs(by - y)
        buf.setLocation(x, y)
    print(f"{len(pairs)} buffers pulled in, by {far / len(pairs) / reader.block.getDbUnitsPerMicron():.0f} um on average")


if __name__ == "__main__":
    pull()
