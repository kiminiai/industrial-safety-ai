"""Run TBM utilities with shared renderer imports available without changing it."""
import runpy
import sys
from pathlib import Path
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here/'backend'))
sys.path.append(str(here.parent/'backend'))
module=sys.argv.pop(1)
if not module.startswith('tbm_reference_mvp.'):
    raise SystemExit('TBM module required')
runpy.run_module(module,run_name='__main__')
