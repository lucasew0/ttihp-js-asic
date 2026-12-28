"""Planted faults in the glue around guards, twins, lookups: does the top-level proof notice?"""
import sys,os,shutil,tempfile; sys.path[:0] = ['.', '../sw']      # run in verify/: python prove/planted_top.py
from prove import top
M=[("guard level","src_vec_g[grd[gi][4:0]] == grd[gi][5]) |","src_vec_g[grd[gi][4:0]] != grd[gi][5]) |"),
("guard restarts a stopped engine","& ~grd_on[gi] & e_running[gi];","& ~grd_on[gi];"),
("guard of the copy","assign grd_m[ge] = {4{grd_on[me]}} & grd_l[me];","assign grd_m[ge] = {4{grd_on[ge]}} & grd_l[ge];"),
("held lanes on output pins","braavos_pick u_low (.sel(sel & all_held)","braavos_pick u_low (.sel(sel)"),
("keep taken from the original","rx_undo[A], tx_lvl","rx_undo[B], tx_lvl"),
("compare keeps going","tw_on[ti] & ~tw_bad[ti] &","tw_on[ti] &"),
("lookup answer to the wrong copy",".tx_put(f_put[me])",".tx_put(f_put[ge])"),
("sum of the copy",".rx_sum(sum_rx0[me] |",".rx_sum(sum_rx0[ge] |"),
("alarm wakes nobody","(|e_irq) | (|tw_bad) |","(|e_irq) |"),
("store of the copy","== {gs[1], e_as0[gs]}","== gs[1:0]")]
s=open('../src/project.v').read()
for n,a,b in M:
    assert s.count(a)==1,(n,s.count(a)); d=tempfile.mkdtemp(); shutil.copytree('../src',d+'/src'); open(d+'/src/project.v','w').write(s.replace(a,b))
    try: top.glue(d+'/src',0,0x7F); r='MISSED'
    except Exception as e: r='caught: '+str(e)[:70]
    print(n,'|',r,flush=True)
