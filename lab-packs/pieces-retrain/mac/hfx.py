"""Run scripts/fit_hardness_fix.py on another genome than config/site_main_model.json.
  python hfx.py GENOME.json table OUT.parquet --workers 4 | python hfx.py GENOME.json fit TABLE --out F --exclude-season S"""
import importlib.util, json, sys
from pathlib import Path
spec = importlib.util.spec_from_file_location('fhf', 'scripts/fit_hardness_fix.py')
fhf = importlib.util.module_from_spec(spec); sys.modules['fhf'] = fhf; spec.loader.exec_module(fhf)
from snowagent.lab.schemas.genome import AgentGenome
from snowagent.lab.schemas import genome as _G
_G.default_spec.__defaults__ = (Path('config/lab-heldout.yaml').resolve(),)  # same gene list as the check (ids match)
d = json.loads(Path(sys.argv[1]).read_text()); d = d.get('genome', d)
d = d | {'genes': {k: v for k, v in d['genes'].items() if k != 'proc_sw_hardfix'}}
g = AgentGenome.model_validate(d)
fhf._genome = lambda: g
if __name__ == '__main__':  # macOS starts worker processes that re-import this file: run once, in the parent only
    print('genome', g.genome_hash[:10], flush=True)
    fhf.main(sys.argv[2:])
