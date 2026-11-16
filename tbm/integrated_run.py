"""Run the existing service gateway plus /tbm/ using configuration owned by the operator."""
import sys
from pathlib import Path
import uvicorn

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here / 'backend'))
sys.path.append(str(here.parent / 'backend'))

if __name__ == '__main__':
    import os
    port = int(os.environ.get('TBM_INTEGRATED_PORT', '8055'))
    if port not in (8040, 8055):
        raise ValueError('Use staging 8055 or the existing gateway port 8040')
    uvicorn.run('tbm_reference_mvp.integration:factory', factory=True,
                host='127.0.0.1', port=port, access_log=False, proxy_headers=False)
