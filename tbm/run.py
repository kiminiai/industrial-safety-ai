"""Run only the isolated TBM app; shared backend renderer is imported read-only."""
import runpy
import sys
from pathlib import Path

here=Path(__file__).resolve().parent
sys.path.insert(0,str(here/'backend'))
sys.path.append(str(here.parent/'backend'))
runpy.run_module('tbm_reference_mvp.run_local',run_name='__main__')
