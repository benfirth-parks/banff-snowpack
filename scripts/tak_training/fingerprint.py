import json,hashlib,collections,sys
from pathlib import Path
from snowagent.lab.storage.paths import LabPaths
from snowagent.lab.competition.runner import select_cases
from snowagent.lab.training.evaluate import case_refs
r=case_refs(select_cases(LabPaths(Path(sys.argv[1])),'all'))
c=collections.Counter(str(getattr(x.manifest.site_code,'value',x.manifest.site_code)) for x in r)
print(dict(c),'ids',hashlib.sha256('\n'.join(sorted(x.case_id for x in r)).encode()).hexdigest()[:12],'contents',hashlib.sha256('\n'.join(sorted(x.case_id+x.case_hash for x in r if x.manifest.site_code=='TAK')).encode()).hexdigest()[:12])
