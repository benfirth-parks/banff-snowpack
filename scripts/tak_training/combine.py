"""Training area root = Parker cases + Tak Falls cases (as-measured setup), in data/lab_jtak. No 2026-27 case is built."""
import json, shutil, collections
from pathlib import Path
from snowagent.lab.storage.paths import LabPaths
from snowagent.lab.competition.runner import select_cases
from snowagent.lab.benchmark.loader import read_manifest
dst=Path('data/lab_jtak'); assert not dst.exists()
shutil.copytree('data/lab_jasper', dst, ignore=shutil.ignore_patterns('outputs'))
src=LabPaths(Path('data/lab_tak_asis')); jas=LabPaths(Path('data/lab_jasper')); D=LabPaths(dst)
have={m.case_id for _,m in select_cases(jas,'all')}
for d,m in select_cases(src,'all'):
    assert m.case_id not in have and m.season<'2026'
    t=D.benchmark/Path(d).relative_to(src.benchmark)
    shutil.copytree(d,t)
c=collections.Counter((str(getattr(m.site_code,'value',m.site_code)),m.case_type.value) for _,m in select_cases(D,'all')); print(c)
